"""Domain packs (D-001, D-002, D-003) and the learned layer beside them (D-013)."""

from __future__ import annotations

import hashlib
import os
import tempfile
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from types import ModuleType

import yaml

from .. import engine, languages
from ..runs import learned_file


#: Schema version written into a new learned file.
LEARNED_VERSION = 1

SOURCE_PACK = "pack"
SOURCE_LEARNED = "learned"

#: D-021: the eight classes of the first pack. A label for consumers; matching
#: never reads it (D-028 reads `unidade`; the phonetic source reads the
#: pack's `phonetic_classes`, D-068, which for a pack like this defaults to
#: D-050's `companhia` and `pessoa`).
#: D-064: a pack now declares its own `classes:`; a pack written before that,
#: with no `classes:` line, keeps these eight.
CLASSES = (
    "companhia",  # has a ticker and a balance sheet
    "indicador",  # a number per company or asset
    "conceito",  # an idea, method or strategy
    "unidade",
    "pessoa",
    "organizacao",  # not a listed company: regulator, fund manager, channel, series
    "ferramenta",
    "sigla",  # a sector or regulatory abbreviation
)

#: D-064: the classes every pack may use, whatever it declares.
COMMON_CLASSES = ("pessoa", "organizacao", "sigla", "unidade")

#: D-050: the classes the phonetic source reads, for a pack with no
#: `classes:` line (D-064's legacy packs, measured with these two).
LEGACY_PHONETIC_CLASSES = ("companhia", "pessoa")
#: D-068: the default for a pack that declares its classes and not its
#: `phonetic_classes:`; `companhia` is added when the pack declares it.
DEFAULT_PHONETIC_CLASSES = ("pessoa", "organizacao")


def nfc(s: str) -> str:
    """Display form: NFC, nothing else. The original is never lost."""
    return unicodedata.normalize("NFC", s)


def same_text(a: str, b: str) -> bool:
    """Whether two learned entries are the same text. Language-free on purpose:
    the learned layer has no language, so this is case and spacing only; the
    pack's language normalizes the entries when they are loaded (D-033)."""
    return text_key(a) == text_key(b)


def text_key(text: str) -> str:
    """What two learned entries that are the same text have in common."""
    return " ".join(nfc(text).casefold().split())


@dataclass(frozen=True)
class Candidate:
    """One string the matcher may compare a span of text against."""

    display: str
    folded: str
    term: str
    origin: str  # "term" | "alias" | "variant"
    source: str = SOURCE_PACK  # "pack" | "learned"
    #: D-086: pack terms that must appear in the run for this form to match,
    #: and terms whose nearness makes an occurrence a question. Empty: as before.
    context: tuple[str, ...] = ()
    unless_near: tuple[str, ...] = ()
    #: D-090: the term matches only exactly; `folded` is then the language's
    #: `fold`, without number words. `case_sensitive`: this form only with its
    #: own case and accents.
    exact: bool = False
    case_sensitive: bool = False


@dataclass(frozen=True)
class Term:
    term: str
    klass: str | None = None
    aliases: tuple[str, ...] = ()
    variants: tuple[str, ...] = ()
    collocations: tuple[str, ...] = ()
    learned_variants: tuple[str, ...] = ()  # the subset of `variants` that came from D-013
    learned_aliases: tuple[str, ...] = ()  # the subset of `aliases` that came from D-020
    exact: bool = False  # D-090: `match: exact`
    case_sensitive: tuple[str, ...] = ()  # D-090: forms matched with their own case and accents


@dataclass(frozen=True)
class UnitRule:
    pattern: str
    correction: str


# --------------------------------------------------------------------------- learned layer


@dataclass(frozen=True)
class Confirmation:
    variant: str
    decided: str  # ISO date
    #: D-086: a variant learned with a context: corrected only where these terms appear.
    context: tuple[str, ...] = ()


@dataclass(frozen=True)
class LearnedAlias:
    """D-020: the user said this is the term, spoken the way the speaker said it."""

    alias: str
    decided: str  # ISO date


@dataclass(frozen=True)
class Rejection:
    text: str
    term: str
    decided: str  # ISO date


@dataclass(frozen=True)
class Learned:
    """D-013: the personal, unreviewed layer. Never merged back into the pack file."""

    confirmed: dict[str, tuple[Confirmation, ...]] = field(default_factory=dict)
    rejected: tuple[Rejection, ...] = ()
    version: int = LEARNED_VERSION
    aliases: dict[str, tuple[LearnedAlias, ...]] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return not self.confirmed and not self.rejected and not self.aliases

    def confirm(
        self, term: str, variant: str, decided: str | None = None, context: tuple[str, ...] = ()
    ) -> "Learned":
        """A variant: substituted from now on. Replaces an alias entry for the same text.
        D-086: with a `context`, only in a run where those terms appear."""
        decided = decided or date.today().isoformat()
        existing = self.confirmed.get(term, ())
        if any(same_text(c.variant, variant) for c in existing):
            return self
        merged = dict(self.confirmed)
        merged[term] = existing + (Confirmation(nfc(variant), decided, tuple(context)),)
        return replace(self, confirmed=merged, aliases=_without(self.aliases, term, variant))

    def alias(self, term: str, text: str, decided: str | None = None) -> "Learned":
        """An alias (D-020): recognized from now on, never substituted.

        Replaces a confirmed variant for the same text, since a text is one or
        the other for a given term.
        """
        decided = decided or date.today().isoformat()
        existing = self.aliases.get(term, ())
        if any(same_text(a.alias, text) for a in existing):
            return self
        merged = dict(self.aliases)
        merged[term] = existing + (LearnedAlias(nfc(text), decided),)
        confirmed = {
            t: tuple(c for c in cs if not (t == term and same_text(c.variant, text)))
            for t, cs in self.confirmed.items()
        }
        confirmed = {t: cs for t, cs in confirmed.items() if cs}
        return replace(self, aliases=merged, confirmed=confirmed)

    def reject(self, text: str, term: str, decided: str | None = None) -> "Learned":
        decided = decided or date.today().isoformat()
        if any(same_text(r.text, text) and r.term == term for r in self.rejected):
            return self
        return replace(self, rejected=self.rejected + (Rejection(nfc(text), term, decided),))

    def forget(self, text: str, term: str) -> "Learned":
        """D-108: whatever was answered about `text` for `term`, as if never asked."""
        confirmed = {
            t: tuple(c for c in cs if not (t == term and same_text(c.variant, text)))
            for t, cs in self.confirmed.items()
        }
        return replace(
            self,
            confirmed={t: cs for t, cs in confirmed.items() if cs},
            aliases=_without(self.aliases, term, text),
            rejected=tuple(r for r in self.rejected if not (r.term == term and same_text(r.text, text))),
        )

    def to_yaml(self) -> str:
        data = {
            "version": self.version,
            "confirmed": {
                term: [
                    {"variant": c.variant, "date": c.decided, **({"context": list(c.context)} if c.context else {})}
                    for c in confirmations
                ]
                for term, confirmations in self.confirmed.items()
            },
            "aliases": {
                term: [{"alias": a.alias, "date": a.decided} for a in entries]
                for term, entries in self.aliases.items()
            },
            "rejected": [
                {"text": r.text, "term": r.term, "date": r.decided} for r in self.rejected
            ],
        }
        return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def _without(
    aliases: dict[str, tuple[LearnedAlias, ...]], term: str, text: str
) -> dict[str, tuple[LearnedAlias, ...]]:
    kept = {
        t: tuple(a for a in entries if not (t == term and same_text(a.alias, text)))
        for t, entries in aliases.items()
    }
    return {t: entries for t, entries in kept.items() if entries}


def load_learned(path: str | Path) -> Learned:
    path = Path(path)
    if not path.exists():
        return Learned()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    confirmed: dict[str, tuple[Confirmation, ...]] = {}
    for term, entries in (data.get("confirmed") or {}).items():
        items = []
        for entry in entries or ():
            if isinstance(entry, dict):
                items.append(Confirmation(
                    nfc(str(entry["variant"])), str(entry.get("date", "")),
                    tuple(nfc(str(t)) for t in entry.get("context") or ()),
                ))
            else:  # a bare string is accepted; it just has no date
                items.append(Confirmation(nfc(str(entry)), ""))
        confirmed[nfc(str(term))] = tuple(items)

    aliases: dict[str, tuple[LearnedAlias, ...]] = {}
    for term, entries in (data.get("aliases") or {}).items():
        items = []
        for entry in entries or ():
            if isinstance(entry, dict):
                items.append(LearnedAlias(nfc(str(entry["alias"])), str(entry.get("date", ""))))
            else:
                items.append(LearnedAlias(nfc(str(entry)), ""))
        aliases[nfc(str(term))] = tuple(items)

    rejected = tuple(
        Rejection(
            nfc(str(entry["text"])), nfc(str(entry["term"])), str(entry.get("date", ""))
        )
        for entry in (data.get("rejected") or ())
    )
    return Learned(
        confirmed=confirmed,
        rejected=rejected,
        version=int(data.get("version", LEARNED_VERSION)),
        aliases=aliases,
    )


def save_learned(learned: Learned, path: str | Path) -> Path:
    """Write the learned layer atomically (D-037): a temporary file beside it,
    then a rename, so an interrupted write never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(learned.to_yaml())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return path


# --------------------------------------------------------------------------- pack


@dataclass(frozen=True)
class Pack:
    terms: tuple[Term, ...]
    unit_rules: tuple[UnitRule, ...]
    version: str
    candidates: tuple[Candidate, ...] = ()
    rejected: frozenset[tuple[str, str]] = frozenset()  # (folded text, term)
    language: ModuleType = field(default=None)  # D-033: the pack's language module
    language_code: str = ""
    classes: tuple[str, ...] = ()  # D-064: what its terms may be labelled
    phonetic_classes: tuple[str, ...] = ()  # D-068: names the phonetic source reads

    def normalize(self, text: str) -> str:
        """Text as this pack's language compares it (D-033)."""
        return self.language.normalize(text)
    learned: Learned = field(default_factory=Learned)
    #: D-100: learned entries kept for a term the pack no longer has: (term, count).
    orphaned_learned: tuple[tuple[str, int], ...] = ()

    def term_named(self, name: str) -> Term | None:
        """The pack term called `name`, by its own name or one of its aliases."""
        target = self.normalize(name)
        for t in self.terms:
            if self.normalize(t.term) == target or target in {self.normalize(a) for a in t.aliases}:
                return t
        return None

    def is_rejected(self, folded_text: str, term: str) -> bool:
        """D-013, D-027: a pair the user turned down is never proposed again.

        Containment, by whole words: rejecting `divide -> dividendo` also rules
        out `divide a -> dividendo`, but not `dividida -> dividendo`, and it
        says nothing about another term.
        """
        span = f" {_words(folded_text)} "
        return any(t == term and f" {text} " in span for text, t in self.rejected)


def _words(folded: str) -> str:
    """Folded text with its words separated by exactly one space."""
    return " ".join(folded.split())


def _strings(raw: dict, key: str) -> tuple[str, ...]:
    return tuple(nfc(str(s)) for s in raw.get(key) or ())


def form_conditions(raw: dict, key: str, norm, path: Path) -> dict[str, tuple[str, ...]]:
    """D-086: a term's `context:` or `unless_near:`, a mapping from one of its
    forms (its canonical name or a variant) to pack terms; by folded form."""
    mapping = raw.get(key) or {}
    name = nfc(str(raw.get("term")))
    if not isinstance(mapping, dict):
        raise ValueError(
            f"{path}: term {name!r}: `{key}:` maps a form to a list of terms, e.g. `{key}: {{Ox: [CAPEX]}}`"
        )
    own = {norm(name)} | {norm(v) for v in _strings(raw, "variants")}
    out = {}
    for form, terms in mapping.items():
        folded = norm(nfc(str(form)))
        if folded not in own:
            raise ValueError(
                f"{path}: term {name!r}: `{key}:` names {str(form)!r}, which is not its name or one of its variants"
            )
        if isinstance(terms, str):
            terms = [terms]
        out[folded] = tuple(nfc(str(t)) for t in terms or ())
    return out


#: D-090: the one value `match:` takes.
MATCH_EXACT = "exact"


def exact_fold(language):
    """D-090: what a term that matches only exactly is compared in: the
    language's `fold` (case, accents, no number words), else `normalize`."""
    return getattr(language, "fold", language.normalize)


def _spaced(s: str) -> str:
    return " ".join(nfc(s).split())


def term_match(raw: dict, path: Path) -> tuple[bool, tuple[str, ...]]:
    """D-090: a term's `match:` and `case_sensitive:`, checked.

    `match: exact` is the only value. `case_sensitive:` goes only with it, and
    lists forms of this term (its name, an alias or a variant) written exactly
    as the pack writes them.
    """
    name = nfc(str(raw.get("term")))
    where = f"{path}: term {name!r}"
    match = raw.get("match")
    if match is not None and match != MATCH_EXACT:
        raise ValueError(f"{where}: `match:` can only be `{MATCH_EXACT}` (got {match!r})")
    exact = match == MATCH_EXACT
    cased = raw.get("case_sensitive")
    if cased is None:
        return exact, ()
    if not exact:
        raise ValueError(f"{where}: `case_sensitive:` needs `match: {MATCH_EXACT}` on the same term")
    if not (isinstance(cased, list) and all(isinstance(f, str) and f.strip() for f in cased)):
        raise ValueError(f"{where}: `case_sensitive:` must be a list of the term's forms, e.g. `case_sensitive: [{name}]`")
    own = {_spaced(f) for f in (name, *_strings(raw, "aliases"), *_strings(raw, "variants"))}
    for form in cased:
        if _spaced(form) not in own:
            raise ValueError(
                f"{where}: `case_sensitive:` names {form!r}, which is not its name, one of its aliases "
                "or one of its variants, written as the pack writes it"
            )
    return exact, tuple(dict.fromkeys(_spaced(f) for f in cased))


def check_conditions(path: Path, terms_raw, language) -> None:
    """D-086: every `context` and `unless_near` entry is the canonical name of a
    term of this pack, and not an ordinary word of the language."""
    names = {nfc(str(raw["term"])) for raw in terms_raw}
    common = getattr(language, "common_words", frozenset())
    for raw in terms_raw:
        for key in ("context", "unless_near"):
            for form, entries in (raw.get(key) or {}).items():
                for entry in [entries] if isinstance(entries, str) else entries or ():
                    entry = nfc(str(entry))
                    where = f"{path}: term {nfc(str(raw['term']))!r}, {key} of {str(form)!r}: {entry!r}"
                    if entry not in names:
                        raise ValueError(f"{where} is not a term of this pack (use its canonical name)")
                    if language.normalize(entry) in common:
                        raise ValueError(f"{where}: context must be a specific term, not an ordinary word")


def pack_classes(data: dict, path: Path) -> tuple[str, ...]:
    """D-064: the classes a pack's terms may use: the common ones, then the
    pack's own `classes:`; D-021's eight for a pack with no `classes:` line."""
    declared = data.get("classes")
    if declared is None:
        own: tuple[str, ...] = CLASSES
    elif isinstance(declared, list) and all(isinstance(c, str) and c.strip() for c in declared):
        own = tuple(nfc(c.strip()) for c in declared)
    else:
        raise ValueError(f"{path}: `classes:` must be a list of names, e.g. `classes: [doenca, farmaco]`")
    return tuple(dict.fromkeys(COMMON_CLASSES + own))


def pack_phonetic_classes(data: dict, path: Path, classes: tuple[str, ...]) -> tuple[str, ...]:
    """D-068: the pack's `phonetic_classes:`, each one of its classes; without
    the line, D-050's two for a legacy pack, else pessoa and organizacao, and
    companhia when the pack declares it."""
    declared = data.get("phonetic_classes")
    if declared is None:
        if data.get("classes") is None:
            return LEGACY_PHONETIC_CLASSES
        own = data.get("classes") or ()
        return DEFAULT_PHONETIC_CLASSES + (("companhia",) if "companhia" in own else ())
    if not (isinstance(declared, list) and all(isinstance(c, str) and c.strip() for c in declared)):
        raise ValueError(f"{path}: `phonetic_classes:` must be a list of class names")
    found = tuple(nfc(c.strip()) for c in declared)
    unknown = [c for c in found if c not in classes]
    if unknown:
        raise ValueError(
            f"{path}: `phonetic_classes:` names {', '.join(unknown)}, not among this pack's classes "
            f"({', '.join(classes)})"
        )
    return found


class EngineTooOld(ValueError):
    """D-087: the pack says `min_engine:` and this engine is older than that."""


def check_engine(path: Path, data: dict) -> None:
    """A pack that needs a newer engine is refused, never half-understood (D-087)."""
    required = data.get("min_engine")
    if engine.too_old_for(required):
        have = engine.version()
        version = data.get("version")
        this = f" (this is {have})" if have else ""
        raise EngineTooOld(
            f"{path}: this pack{f' ({version})' if version is not None else ''} needs "
            f"transcript-normalizer {str(required).strip()} or later{this}; it uses what an older "
            "version would ignore. Install a newer transcript-normalizer, or use an older version of the pack."
        )


def load_pack(
    path: str | Path,
    learned: Learned | None = None,
    learned_from: str | Path | None = None,
    allow_generic: bool = False,
) -> Pack:
    """Read a domain pack from YAML, merging the learned layer of D-013.

    `fixtures/fixture0001/pack.yaml` is the schema. The learned layer is read
    from `packs/<pack-name>.learned.yaml` (D-017); `learned_from` names a
    different file and `learned` supplies the layer directly. Its confirmed
    variants become corrections and its aliases become alias annotations (D-020).
    """
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    check_engine(path, data)
    code = str(data["language"]) if data.get("language") else None
    try:
        language = languages.for_code(code, allow_generic=allow_generic)
    except languages.LanguageNotFound as error:
        raise languages.LanguageNotFound(f"{path}: {error}") from None
    norm = language.normalize
    classes = pack_classes(data, path)
    phonetic_classes = pack_phonetic_classes(data, path, classes)
    if learned is None:
        learned = load_learned(learned_file(path, learned_from))

    terms: list[Term] = []
    candidates: list[Candidate] = []
    check_conditions(path, data.get("terms") or (), language)
    for raw in data.get("terms") or ():
        name = nfc(str(raw["term"]))
        pack_variants = _strings(raw, "variants")
        pack_aliases = _strings(raw, "aliases")
        exact, cased = term_match(raw, path)
        fold = exact_fold(language) if exact else norm
        known = {fold(v) for v in pack_variants} | {fold(a) for a in pack_aliases}
        learned_variants = tuple(
            c.variant
            for c in learned.confirmed.get(name, ())
            if fold(c.variant) not in known
        )
        learned_aliases = tuple(
            a.alias
            for a in learned.aliases.get(name, ())
            if fold(a.alias) not in known
        )
        klass = nfc(str(raw["class"])) if raw.get("class") else None
        if klass is not None and klass not in classes:
            raise ValueError(
                f"{path}: term {name!r} has class {klass!r}, which is not one of "
                f"this pack's classes ({', '.join(classes)}); add it to `classes:`"
            )
        term = Term(
            term=name,
            klass=klass,
            aliases=pack_aliases + learned_aliases,
            variants=pack_variants + learned_variants,
            collocations=_strings(raw, "collocations"),
            learned_variants=learned_variants,
            learned_aliases=learned_aliases,
            exact=exact,
            case_sensitive=cased,
        )
        terms.append(term)
        context = form_conditions(raw, "context", fold, path)
        unless_near = form_conditions(raw, "unless_near", fold, path)
        for c in learned.confirmed.get(name, ()):  # D-086: learned with a context
            if c.context and c.variant in learned_variants:
                context.setdefault(fold(c.variant), c.context)
        # Order matters: it is the order the matcher scans candidates in.
        for display, origin, source in (
            [(term.term, "term", SOURCE_PACK)]
            + [(a, "alias", SOURCE_PACK) for a in pack_aliases]
            + [(v, "variant", SOURCE_PACK) for v in pack_variants]
            + [(v, "variant", SOURCE_LEARNED) for v in learned_variants]
            + [(a, "alias", SOURCE_LEARNED) for a in learned_aliases]
        ):
            folded = fold(display)
            conditioned = origin in ("term", "variant") and folded in context
            candidates.append(Candidate(
                display, folded, term.term, origin, source,
                context=context[folded] if conditioned else (),
                unless_near=unless_near.get(folded, ()) if conditioned else (),
                exact=exact,
                case_sensitive=source == SOURCE_PACK and _spaced(display) in cased,
            ))

    unit_rules = tuple(
        UnitRule(pattern=str(r.get("pattern", "")), correction=str(r.get("replacement", "")))
        for r in data.get("unit_rules") or ()
    )

    version = data.get("version")
    if version is None:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
        version = f"sha256:{digest}"

    present = {t.term for t in terms}
    orphaned_learned = tuple(sorted(
        (name, len(learned.confirmed.get(name, ())) + len(learned.aliases.get(name, ())))
        for name in set(learned.confirmed) | set(learned.aliases)
        if nfc(name) not in present
        and learned.confirmed.get(name, ()) + learned.aliases.get(name, ())
    ))

    return Pack(
        terms=tuple(terms),
        unit_rules=unit_rules,
        version=str(version),
        candidates=tuple(candidates),
        rejected=frozenset((_words(norm(r.text)), r.term) for r in learned.rejected),
        learned=learned,
        language=language,
        language_code=code or language.CODE,
        classes=classes,
        phonetic_classes=phonetic_classes,
        orphaned_learned=orphaned_learned,
    )
