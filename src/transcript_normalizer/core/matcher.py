"""Matching a domain pack against a transcript (D-001, D-003, D-005, D-006, D-007).

It started as a port of `experiments/exp2_units_and_threshold.py`, matching over
the whole joined text instead of line by line (D-007); the decisions since then,
not exp2, define its behaviour.

Nothing here knows a language (D-033). Normalization, inflection, unit rules and
sentence punctuation all come from the pack's language module.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass, replace
from itertools import accumulate

from rapidfuzz import fuzz

from .pack import SOURCE_LEARNED, Candidate, Pack, exact_fold, nfc
from .rules import find_unit_hits
from .standoff import (
    BAND_HIGH,
    BAND_ASK,
    BAND_LOW,
    BAND_MEDIUM,
    KIND_ALIAS,
    RULE_UNIT,
    Annotation,
    term_rule,
)
from .text import Transcript

# D-011's two thresholds live here and nowhere else. Apply at or above 80 (which
# is also D-005's fuzzy threshold); between 70 and 80, mark but do not apply.
# D-029 raised the mark threshold from D-011's initial 60.
APPLY_THRESHOLD = 80
MARK_THRESHOLD = 70
#: D-047: a fuzzy match reached from a curated variant, not the canonical term,
#: is applied only at this score or above; below it, it is a low mark.
VARIANT_APPLY_THRESHOLD = 85

#: D-005: fuzzy similarity needs 6+ characters on both sides and similar lengths.
MIN_FUZZY_LEN = 6
MAX_LEN_DIFF = 2

#: D-083: a fuzzy window holding an ordinary word of the language that is not a
#: word of the term is rejected. Tests about other things turn it off.
COMMON_WORD_GUARD = True

#: D-086: how near an `unless_near` term makes an occurrence of a conditioned
#: form a question: by caption timestamp, or by tokens when there are none.
NEAR_SECONDS = 90
NEAR_TOKENS = 200

#: Word n-grams the matcher considers.
NGRAM_SIZES = (1, 2, 3)

_TOKEN = re.compile(r"[\wÀ-ÿ$%,.]+")
_WORDY = re.compile(r"\w")
_EDGE = ".,"



@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int
    #: Strong punctuation stands between this token and the next (D-024).
    closes_sentence: bool = False


def tokenize(text: str, boundaries: frozenset[str] | str) -> list[Token]:
    """Word tokens with their offsets in `text`, as exp2 split them.

    `boundaries` is the language's sentence punctuation (D-024): each token
    followed by one is marked, and no n-gram runs across the mark. A `.` inside
    a token (`6.7`) is a decimal point, not an end of sentence.
    """
    tokens: list[Token] = []
    for m in _TOKEN.finditer(text):
        raw, start, end = m.group(0), m.start(), m.end()
        if not _WORDY.search(raw):
            continue
        while raw and raw[0] in _EDGE:
            raw, start = raw[1:], start + 1
        while raw and raw[-1] in _EDGE:
            raw, end = raw[:-1], end - 1
        if raw:
            tokens.append(Token(raw, start, end))

    # D-024: look at what separates each token from the next. A `.` stripped
    # off a token's edge above lands here, which is exactly the sentence end.
    marked = []
    for i, token in enumerate(tokens):
        following = tokens[i + 1].start if i + 1 < len(tokens) else len(text)
        gap = text[token.end : following]
        marked.append(replace(token, closes_sentence=any(c in boundaries for c in gap)))
    return marked


def band_for(rule: str, score: float, from_variant: bool = False) -> str:
    """D-011: which confidence band a proposal falls in.

    D-047: fuzzy from a curated variant needs `VARIANT_APPLY_THRESHOLD`.
    """
    if rule == term_rule("phonetic"):
        return BAND_ASK  # D-060, amending D-050: asked, never applied, never high
    if rule != term_rule("fuzzy"):
        return BAND_HIGH  # a unit rule, a listed variant or an alias
    apply_at = VARIANT_APPLY_THRESHOLD if from_variant else APPLY_THRESHOLD
    return BAND_MEDIUM if score >= apply_at else BAND_LOW


#: D-028: the class whose terms never enter fuzzy matching.
UNIT_CLASS = "unidade"

#: D-050: the phonetic source. Names only, never high band, never over a span
#: the exact and fuzzy sources already resolved. Which classes are names is
#: the pack's `phonetic_classes` (D-068).
PHONETIC_THRESHOLD = 85
PHONETIC_NGRAM_SIZES = (1, 2)
#: A skeleton shorter than this matches too many words: at 4, `Cemig GT`
#: (`smjt`) reached `como gestão` and `mesmo jeito` (D-050, amended).
MIN_SKELETON_LEN = 5


def fuzzy_allowed(candidate: Candidate, unit_terms: frozenset[str] = frozenset()) -> bool:
    """D-025: fuzzy runs against the canonical term and curated pack variants only.

    Aliases are legitimate spellings, not misrecognitions, and learned variants
    are unreviewed; both match by exact normalized equality. Otherwise the alias
    `bilhões` reaches `milhões`, and every confirmation widens fuzzy reach.

    D-028: nothing of a `unidade` term is fuzzy, not even its canonical name.
    `milhão` and `bilhão` are both real words one letter apart, and no threshold
    separates them; units are matched by the rules of D-006 and exactly.

    D-090: nor of a term that says `match: exact`.
    """
    return (
        candidate.origin != "alias"
        and candidate.source != SOURCE_LEARNED
        and candidate.term not in unit_terms
        and not candidate.exact
    )


def _score(span: str, candidate: str, fuzzy: bool = True) -> int:
    """D-005: fuzzy only for long, similarly sized strings; otherwise exact equality."""
    if (
        fuzzy
        and len(span) >= MIN_FUZZY_LEN
        and len(candidate) >= MIN_FUZZY_LEN
        and abs(len(span) - len(candidate)) <= MAX_LEN_DIFF
    ):
        return fuzz.ratio(span, candidate)
    return 100 if span == candidate else 0


def find_annotations(
    transcript: Transcript, pack: Pack, threshold: int = MARK_THRESHOLD
) -> list[Annotation]:
    """Every stand-off annotation the pack proposes for the transcript.

    The search runs down to D-011's mark threshold, so low-band proposals are
    returned too; `Annotation.applied` says which ones count. Overlapping
    proposals are all returned; `resolve_overlaps` picks between them.
    """
    text = transcript.text
    annotations: list[Annotation] = []
    language = pack.language
    norm = language.normalize
    rules = language.unit_rules()

    # D-006: the unit layer runs before the dictionary. Its output belongs to the
    # pack term that names the unit, when the pack has one (`bi` -> `bilhão`),
    # and that term's rule-owned words are not matched on their own below.
    owned: set[tuple[str, str]] = set()
    for rule in rules:
        unit = pack.term_named(rule.term)
        if unit is not None:
            owned |= {(unit.term, norm(word)) for word in rule.owns}

    for hit in find_unit_hits(text, rules):
        unit = pack.term_named(hit.term)
        term = unit.term if unit is not None else hit.term
        if pack.is_rejected(norm(hit.original), term):
            continue
        annotations.append(
            Annotation(
                start=hit.start,
                end=hit.end,
                original=hit.original,
                replacement=hit.replacement,
                term=term,
                rule=RULE_UNIT,
                band=BAND_HIGH,
                score=100,
                pack_version=pack.version,
            )
        )

    origins = {}
    for c in pack.candidates:
        origins.setdefault((c.term, c.folded), c.origin)
    # D-031a: a word whose base form (per the language) is a single-word term or
    # alias is that term spelled out. An explicit entry of any term wins, and
    # among bases the earliest candidate of the pack does.
    explicit = {c.folded for c in pack.candidates}
    base_owner: dict[str, tuple[int, str]] = {}
    for index, c in enumerate(pack.candidates):
        # D-090: a term that matches only exactly has no inflections.
        if c.origin in ("term", "alias") and " " not in c.folded and not c.exact:
            base_owner.setdefault(c.folded, (index, c.term))

    def inflection_base(word: str) -> tuple[str, str] | None:
        """(term, base form) for a normalized word that inflects a term, if any."""
        if word in explicit:
            return None
        owners = [(base_owner[b], b) for b in language.inflections(word) if b in base_owner]
        if not owners:
            return None
        (_, term), base = min(owners)
        return term, base

    def inflection_of(word: str) -> str | None:
        """The term a normalized word is an inflection of, if any."""
        found = inflection_base(word)
        return found[0] if found else None

    candidates = [
        c
        for c in pack.candidates
        if not (c.origin == "variant" and (c.term, c.folded) in owned)
    ]

    unit_terms = frozenset(t.term for t in pack.terms if t.klass == UNIT_CLASS)
    scored = [(c, fuzzy_allowed(c, unit_terms)) for c in candidates]

    # Which candidates a window can reach at all. `_score` gives 0 to everything
    # else: a candidate that is not exactly the window and that fuzzy may not
    # compare (D-025, D-028) or that fails D-005's length rules. So a window is
    # scored against its exact equals (a dict) and the fuzzy candidates within
    # MAX_LEN_DIFF of its length (buckets), and the best of those is the best of
    # all whenever it reaches the threshold, which is all that is used below.
    # D-090: a term that matches only exactly is not among them; its forms are
    # found per window, below, in the language's `fold`.
    exact_equals: dict[str, list[tuple[Candidate, bool]]] = {}
    fuzzy_by_length: dict[int, list[tuple[Candidate, bool]]] = {}
    for c, fuzzy in scored:
        if c.exact:
            continue
        exact_equals.setdefault(c.folded, []).append((c, fuzzy))
        if fuzzy and len(c.folded) >= MIN_FUZZY_LEN:
            fuzzy_by_length.setdefault(len(c.folded), []).append((c, fuzzy))

    def reachable(span: str) -> list[tuple[Candidate, bool]]:
        if threshold <= 0:
            return scored  # a zero score would count; compare with everything
        found = list(exact_equals.get(span, ()))
        if len(span) >= MIN_FUZZY_LEN:
            for size in range(len(span) - MAX_LEN_DIFF, len(span) + MAX_LEN_DIFF + 1):
                found += fuzzy_by_length.get(size, ())
        return found

    # D-031 (b): folded text -> the terms it is an exact form of.
    exact_forms: dict[str, set[str]] = {}
    for c in candidates:
        if not c.exact:
            exact_forms.setdefault(" ".join(c.folded.split()), set()).add(c.term)

    # D-040: the same, for the term's own names only (canonical and aliases).
    name_forms: dict[str, set[str]] = {}
    for c in candidates:
        if c.origin in ("term", "alias") and not c.exact:
            name_forms.setdefault(" ".join(c.folded.split()), set()).add(c.term)

    # D-090: (first token, length) -> the forms of terms that match only
    # exactly found there, filled once the windows are known.
    exact_hits: dict[tuple[int, int], list[Candidate]] = {}
    exact_only = frozenset(c.term for c in candidates if c.exact)

    def exact_terms(run: str, at: tuple[int, int]) -> set[str]:
        """The terms a run of words is exactly a form of, inflections included."""
        found = set(exact_forms.get(run, ()))
        if " " not in run:
            owner = inflection_of(run)
            if owner is not None:
                found.add(owner)
        found |= {c.term for c in exact_hits.get(at, ())}
        return found


    # D-083: a fuzzy window with an ordinary word the term does not have is not
    # a garble of the term (`impressora que` is not `impressora 3D`).
    common_words = getattr(language, "common_words", frozenset())

    def common_word_outside(folded_span: str, term: str, candidate: str) -> bool:
        own = set(norm(term).split()) | set(candidate.split())
        return any(w in common_words and w not in own for w in folded_span.split())

    # D-110: a term's plural, for a garbled plural to be corrected to. Only a
    # word the language can pluralize and would recognize again (D-031a), and
    # never a name or an acronym, which a pack writes with a capital.
    plurals: dict[str, str] = {}
    pluralize = getattr(language, "plural", None)
    for t in pack.terms if pluralize else ():
        if t.term.islower() and " " not in t.term and not t.exact:
            plural = pluralize(t.term)
            if norm(t.term) in language.inflections(norm(plural)):
                plurals[t.term] = plural

    def in_its_number(folded_span: str, term: str) -> str:
        """The term, or its plural when the garble is one: nearer to the plural,
        and its own singular is still a garble of the term."""
        plural = plurals.get(term)
        if plural is None or _score(folded_span, norm(plural)) <= _score(folded_span, norm(term)):
            return term
        singulars = (_score(base, norm(term)) for base in language.inflections(folded_span))
        return plural if max(singulars, default=0) >= APPLY_THRESHOLD else term

    # D-086: (term, folded form) -> (context, unless_near), for the forms that
    # declare a context; and, per annotation index, (first token, condition).
    conditions = {(c.term, c.folded): (c.context, c.unless_near) for c in candidates if c.context}
    conditioned: dict[int, tuple[int, tuple | None]] = {}

    tokens = tokenize(text, language.sentence_boundaries)

    def windows():
        for n in NGRAM_SIZES:
            for i in range(len(tokens) - n + 1):
                window = tokens[i : i + n]
                if any(t.closes_sentence for t in window[:-1]):
                    continue  # D-024: `Warn Buffet. Tem` is two sentences, not one term
                yield i, window, norm(" ".join(t.text for t in window))

    # Folded once; the three passes below each walk them.
    every_window = list(windows())

    # D-090: a form of a term that matches only exactly is found where the
    # window equals it in the language's `fold` (case and accents, no number
    # words), and a case-sensitive form only where the words are its own.
    if exact_only:
        fold = exact_fold(language)
        by_fold: dict[str, list[Candidate]] = {}
        for c in candidates:
            if c.exact:
                by_fold.setdefault(" ".join(c.folded.split()), []).append(c)
        cased = {
            c: nfc(" ".join(t.text for t in tokenize(c.display, language.sentence_boundaries)))
            for c in candidates
            if c.case_sensitive
        }
        for i, window, _ in every_window:
            raw = " ".join(t.text for t in window)
            found = [
                c for c in by_fold.get(" ".join(fold(raw).split()), ())
                if c not in cased or cased[c] == nfc(raw)
            ]
            if found:
                exact_hits[(i, len(window))] = found

    # D-034: every stretch of text that is exactly a form of some term, found
    # before any fuzzy guess, as the terms each token takes part in. Whether that
    # stretch produces an annotation does not matter: `market cap` spelled out
    # produces none, and still rules `market` out as a guess at market share.
    exact_at: list[set[str]] = [set() for _ in tokens]
    for i, window, folded_span in every_window:
        terms = exact_terms(" ".join(folded_span.split()), (i, len(window)))
        if terms:
            for k in range(i, i + len(window)):
                exact_at[k] |= terms

    # D-040: every stretch of text that is exactly a term or an alias, as
    # (first token, past the last, terms). A shorter correction of another term
    # overlapping it is not a correction: `Dividend` in `Dividend Yield`.
    exact_names: list[tuple[int, int, set[str]]] = []
    for i, window, folded_span in every_window:
        run = " ".join(folded_span.split())
        names = set(name_forms.get(run, ()))
        if " " not in run and (owner := inflection_of(run)) is not None:
            names.add(owner)
        names |= {c.term for c in exact_hits.get((i, len(window)), ()) if c.origin in ("term", "alias")}
        if names:
            exact_names.append((i, i + len(window), names))

    def covered_by_its_own_name(i: int, j: int, term: str) -> bool:
        """D-049: an exact name of this term spans the whole window, or more."""
        return any(s <= i and j <= e and term in names for s, e, names in exact_names)

    def inside_a_longer_name(i: int, j: int, term: str) -> bool:
        return any(
            s < j and i < e and e - s > j - i and names - {term}
            for s, e, names in exact_names
        )

    for i, window, folded_span in every_window:
        if len(folded_span) < 2:
            continue

        # D-031a: an inflected single word is its term spelled out: an alias.
        inflected = inflection_base(folded_span) if " " not in folded_span else None
        owner = inflected[0] if inflected else None
        if owner is not None:
            if not pack.is_rejected(folded_span, owner):
                conditioned[len(annotations)] = (i, conditions.get(inflected))
                original = text[window[0].start : window[-1].end]
                annotations.append(
                    Annotation(
                        start=window[0].start,
                        end=window[-1].end,
                        original=original,
                        replacement=original,
                        term=owner,
                        rule=term_rule("alias"),
                        band=BAND_HIGH,
                        score=100,
                        pack_version=pack.version,
                        kind=KIND_ALIAS,
                    )
                )
            continue

        hits = exact_hits.get((i, len(window)), [])

        def ranked(c, fuzzy):
            """D-047: a variant's fuzzy match under its threshold ranks as a mark."""
            if c.exact:  # D-090: found above, or not at all
                return (100, 100, c.term, c.folded) if c in hits else (0, 0, c.term, c.folded)
            score = _score(folded_span, c.folded, fuzzy)
            rank = score
            if (
                c.origin == "variant"
                and folded_span != c.folded
                and APPLY_THRESHOLD <= score < VARIANT_APPLY_THRESHOLD
            ):
                rank = APPLY_THRESHOLD - 1
            return rank, score, c.term, c.folded

        rank, score, term, candidate = max(
            (ranked(c, fuzzy) for c, fuzzy in [*reachable(folded_span), *((c, False) for c in hits)]),
            default=(0, 0, None, None),
        )
        if rank < threshold:
            continue
        if term in exact_only:
            if not any(c.term == term and c.folded == candidate for c in hits):
                continue
            matched = True
        else:
            matched = folded_span == candidate
        # D-013: a pair the user has turned down is never proposed again.
        if pack.is_rejected(folded_span, term):
            continue
        origin = origins[(term, candidate)]
        original = text[window[0].start : window[-1].end]

        # D-020: exactly another name of the term. Recognized, never substituted.
        # D-041: so is the term's own name, as `term:exact`.
        if origin in ("alias", "term") and matched:
            conditioned[len(annotations)] = (i, conditions.get((term, candidate)))
            annotations.append(
                Annotation(
                    start=window[0].start,
                    end=window[-1].end,
                    original=original,
                    replacement=original,
                    term=term,
                    rule=term_rule("alias" if origin == "alias" else "exact"),
                    band=BAND_HIGH,
                    score=int(score),
                    pack_version=pack.version,
                    kind=KIND_ALIAS,
                )
            )
            continue

        # The term (or one of its aliases) is already spelled out here: nothing to
        # correct. D-030: as whole words, so `deck` is not `dec` spelled out.
        # D-049: only when the name covers the whole window; a longer window
        # that merely contains it stays eligible, and the longer span wins in
        # overlap resolution (`dividend y` over the alias `dividend`).
        if covered_by_its_own_name(i, i + len(window), term):
            continue
        rule = term_rule(origin if matched else "fuzzy")
        # D-031 (b), as D-034 amends it: a fuzzy span that overlaps, either
        # way, an exact form of another term is not a guess at this one
        # (`dividendos e` is not dividend yield; `market` in `market cap` is
        # not market share).
        if rule == term_rule("fuzzy") and any(
            exact_at[k] - {term} for k in range(i, i + len(window))
        ):
            continue
        if (
            COMMON_WORD_GUARD
            and rule == term_rule("fuzzy")
            and common_word_outside(folded_span, term, candidate)
        ):
            continue
        # D-040: D-034 for exact corrections too, when the name is longer.
        if inside_a_longer_name(i, i + len(window), term):
            continue
        conditioned[len(annotations)] = (i, conditions.get((term, candidate)))
        annotations.append(
            Annotation(
                start=window[0].start,
                end=window[-1].end,
                original=original,
                replacement=in_its_number(folded_span, term),
                term=term,
                rule=rule,
                band=band_for(rule, score, from_variant=origin == "variant"),
                score=int(score),
                pack_version=pack.version,
            )
        )
    annotations += phonetic_proposals(text, tokens, pack, annotations)
    if not conditions:
        return annotations
    return in_context(annotations, conditioned, conditions, pack, transcript, tokens, every_window, exact_terms)


def in_context(annotations, conditioned, conditions, pack, transcript, tokens, every_window, exact_terms):
    """D-086: the forms that declare a `context` match only where it holds.

    A context term appears where the run holds one of its forms exactly (its
    name, an alias, a curated or learned variant, an inflection), never by
    fuzzy or phonetic similarity; its distinct occurrences are counted over the
    whole run, all context terms together. None: the form is not proposed.
    One: asked (ask band), not applied. Two or more: as it would be. Then an
    occurrence with an `unless_near` term within NEAR_SECONDS (NEAR_TOKENS
    without timestamps) is asked. A low mark stays a low mark.
    """
    spans: dict[str, list[tuple[int, int]]] = {}

    def occurrences(term: str) -> list[tuple[int, int]]:
        if term not in spans:
            found = sorted(
                ((i, i + len(window)) for i, window, folded in every_window
                 if term in exact_terms(" ".join(folded.split()), (i, len(window)))),
                key=lambda s: (s[0] - s[1], s[0]),  # longest first
            )
            kept: list[tuple[int, int]] = []
            for s, e in found:
                if not any(s < ke and ks < e for ks, ke in kept):
                    kept.append((s, e))
            spans[term] = sorted(kept)
        return spans[term]

    seconds = [_seconds(transcript.line_at(t.start).timestamp) for t in tokens]
    timed = all(s is not None for s in seconds)

    def near(i: int, terms: tuple[str, ...]) -> bool:
        for term in terms:
            for s, _ in occurrences(term):
                if (abs(seconds[s] - seconds[i]) <= NEAR_SECONDS) if timed else abs(s - i) <= NEAR_TOKENS:
                    return True
        return False

    # The phonetic source names a term, not a form: its canonical name's condition.
    by_name = {term: cond for (term, folded), cond in conditions.items()
               if pack.normalize(term) == folded}
    out = []
    for index, a in enumerate(annotations):
        i, cond = conditioned.get(index, (None, None))
        if index not in conditioned and a.rule == term_rule("phonetic"):
            cond = by_name.get(a.term)
            i = bisect_left([t.start for t in tokens], a.start)
        if cond is None:
            out.append(a)
            continue
        context, unless_near = cond
        count = sum(len(occurrences(t)) for t in context)
        if count == 0:
            continue
        asked = count == 1 or near(i, unless_near)
        if asked and a.band in (BAND_HIGH, BAND_MEDIUM):
            a = replace(a, band=BAND_ASK)
        out.append(a)
    return out


def _seconds(timestamp: str) -> int | None:
    """`m:ss` or `h:mm:ss` in seconds, or None."""
    parts = timestamp.split(":")
    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


def phonetic_proposals(
    text: str, tokens: list[Token], pack: Pack, found: list[Annotation]
) -> list[Annotation]:
    """D-050: the fourth source, a consonant-skeleton similarity for names.

    Runs only when the pack's language defines a skeleton, only against the
    canonical names and aliases of the pack's phonetic classes (D-068), and only on
    1-2 word windows that no applied annotation of the other sources covers.
    """
    skeleton = getattr(pack.language, "skeleton", None)
    if skeleton is None:
        return []
    klass = {t.term: t.klass for t in pack.terms}
    names = [
        (c.term, skeleton(c.folded))
        for c in pack.candidates
        if c.origin in ("term", "alias") and klass.get(c.term) in pack.phonetic_classes
        and not c.exact  # D-090
    ]
    names = [(term, code) for term, code in names if len(code) >= MIN_SKELETON_LEN]
    if not names:
        return []
    # Whether a window overlaps an applied annotation, without scanning them all:
    # by start, and the furthest end among those starting before the window ends.
    taken = sorted((a.start, a.end) for a in resolve_overlaps(found) if a.applied)
    taken_starts = [s for s, _ in taken]
    reach = list(accumulate((e for _, e in taken), max))

    def overlaps_taken(start: int, end: int) -> bool:
        before = bisect_left(taken_starts, end)  # these start before the window ends
        return before > 0 and reach[before - 1] > start

    norm = pack.language.normalize
    def best(original: str) -> tuple[float, str | None]:
        code = skeleton(original)
        if len(code) < MIN_SKELETON_LEN:
            return 0, None
        return max((fuzz.ratio(code, c), t) for t, c in names)

    single = [best(text[t.start : t.end]) for t in tokens]
    out: list[Annotation] = []
    for n in PHONETIC_NGRAM_SIZES:
        for i in range(len(tokens) - n + 1):
            window = tokens[i : i + n]
            if any(t.closes_sentence for t in window[:-1]):
                continue  # D-024, D-044
            start, end = window[0].start, window[-1].end
            if overlaps_taken(start, end):
                continue
            original = text[start:end]
            score, term = single[i] if n == 1 else best(original)
            # A word that adds nothing to the skeleton (`a`, `caiu` after an
            # `s`) must not ride along and be replaced with the name.
            if n > 1 and score <= max(single[k][0] for k in range(i, i + n)):
                continue
            if score < PHONETIC_THRESHOLD or pack.is_rejected(norm(original), term):
                continue
            rule = term_rule("phonetic")
            out.append(
                Annotation(
                    start=start,
                    end=end,
                    original=original,
                    replacement=term,
                    term=term,
                    rule=rule,
                    band=band_for(rule, score),
                    score=int(score),
                    pack_version=pack.version,
                )
            )
    return out


def resolve_overlaps(annotations: list[Annotation]) -> list[Annotation]:
    """Keep one annotation per stretch of text.

    Applied bands win over low marks, then the best score, then the longest span.
    """
    ordered = sorted(
        annotations,
        key=lambda a: (not a.applied, -a.score, -(a.end - a.start), a.start, a.rule),
    )
    kept: list[Annotation] = []
    for a in ordered:
        if any(a.start < k.end and k.start < a.end for k in kept):
            continue
        kept.append(a)
    return sorted(kept, key=lambda a: (a.start, a.end))
