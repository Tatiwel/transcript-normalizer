"""D-108: `pack forget`, taking back something a review was told.

An answer is remembered so it is never asked twice, and a wrong one was
remembered just as well: the only way back was to edit the YAML by hand. This
lists what was answered, in the pack's learned layer (every video) and in each
run's local-decisions.yaml (that video only), and removes what is chosen, as if
it had never been asked. The text of a run changes when it is normalized again.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from .contribute import resolve
from .core.pack import load_learned, save_learned, text_key
from .review import LOCAL_FILE, forget_local, read_local
from .runs import installed_packs, learned_file, runs_root


@dataclass(frozen=True)
class Answer:
    term: str
    form: str
    said: str  # `emitida is not EBITDA`
    decided: str = ""  # ISO date; a local one has none
    run: Path | None = None  # None: every video

    @property
    def where(self) -> str:
        scope = f"only in {self.run.name}" if self.run else "every video"
        return f"{scope}, {self.decided}" if self.decided else scope


def answers(pack_path: Path) -> list[Answer]:
    """The learned layer's answers, newest first, then each run's own."""
    learned = load_learned(learned_file(pack_path))
    out = [
        Answer(term, c.variant, f"{c.variant} → {term}", c.decided)
        for term, found in learned.confirmed.items() for c in found
    ]
    out += [
        Answer(term, a.alias, f"{a.alias} is {term}, said that way", a.decided)
        for term, found in learned.aliases.items() for a in found
    ]
    out += [Answer(r.term, r.text, f"{r.text} is not {r.term}", r.decided) for r in learned.rejected]
    out.sort(key=lambda a: a.decided, reverse=True)
    for path in sorted(runs_root().glob(f"*/{LOCAL_FILE}")):
        out += [Answer(term, form, f"{form} → {term}", run=path.parent) for term, form in read_local(path.parent)]
    return out


def forget(pack_path: Path, chosen: list[Answer]) -> None:
    layer = learned_file(pack_path)
    before = learned = load_learned(layer)
    for answer in chosen:
        if answer.run is not None:
            forget_local(answer.run, answer.term, answer.form)
        else:
            learned = learned.forget(answer.form, answer.term)
    if learned != before:
        save_learned(learned, layer)


def report(chosen: list[Answer]) -> None:
    for answer in chosen:
        print(f"forgotten: {answer.said}  ({answer.where})")
    print("normalize the run again: its text is written without the answer, and the review asks again.")


def run_forget(args: argparse.Namespace) -> int:
    pack_path = resolve(args.pack)
    if pack_path is None:
        print(f"no pack called {args.pack}; installed: {', '.join(installed_packs())}", file=sys.stderr)
        return 1
    found = answers(pack_path)
    if args.run_id:
        found = [a for a in found if a.run is not None and a.run.name == args.run_id]
    if args.every_video:
        found = [a for a in found if a.run is None]
    if args.form is None:
        if not found:
            print("no answers to take back")
        for answer in found:
            print(f"  {answer.said}  ({answer.where})")
        return 0
    chosen = [
        a for a in found
        if text_key(a.form) == text_key(args.form) and (args.term is None or text_key(a.term) == text_key(args.term))
    ]
    if not chosen:
        print(f"no answer about {args.form!r}; `pack forget` alone lists them", file=sys.stderr)
        return 1
    if len(chosen) > 1:
        print(f"{len(chosen)} answers about {args.form!r}; say which with --term, --run or --every-video:", file=sys.stderr)
        for answer in chosen:
            print(f"  {answer.said}  ({answer.where})", file=sys.stderr)
        return 1
    forget(pack_path, chosen)
    report(chosen)
    return 0


def add_arguments(commands) -> None:
    forgetting = commands.add_parser(
        "forget",
        help="take back something you answered in a review; with no form, list the answers",
        description="Remove one answer, as if it had never been asked: from the learned layer (every "
        "video) or from a run's own decisions (that video only). With no form, list them all.",
    )
    forgetting.add_argument("form", nargs="?", help="the form you answered about, e.g. emitida")
    forgetting.add_argument("--term", help="the term, when the form was answered for more than one")
    scope = forgetting.add_mutually_exclusive_group()
    scope.add_argument("--run", dest="run_id", metavar="ID", help="only what was decided for this run")
    scope.add_argument("--every-video", action="store_true", help="only what was decided for every video")
    forgetting.add_argument("--pack", metavar="NAME", help="the pack. default: the default pack")
    forgetting.set_defaults(run=run_forget)
