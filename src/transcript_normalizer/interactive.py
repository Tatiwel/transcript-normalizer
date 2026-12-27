"""The interactive menu (D-051, D-053).

`transcript-normalizer` with no arguments, on a terminal, opens this menu.
Every action runs a subcommand through `cli.main`, the same entry point a script
uses, so nothing here is reachable only through the menu, and the menu never
does a subcommand's work in its own way. The questions go through `prompts`:
arrow keys with questionary, numbered text without it.

The one exception is what the menu remembers (D-061), in the user's
config.toml: where runs/ and packs/ go and the sign-in (Settings, D-071, D-078),
and the pack offered first (Packs, D-065). A script reaches the same with
TRANSCRIPT_NORMALIZER_HOME, --cookies-from-browser or --cookies, and --pack.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import helptext, prompts
from .caption_guard import EXIT_CAPTION_EXISTS
from .catalog import list_runs
from .helptext import ACTIONS as ITEMS, QUIT
from .prompts import Option, detail, mark, say, stage
from .runs import (
    CAPTION_FILE,
    DATA_DIR_ENV,
    NORMALIZED_FILE,
    PENDING_FILE,
    base_dir,
    configured_dir,
    data_dir,
    default_pack,
    installed_packs,
    is_frozen,
    needs_review_dir,
    read_config,
    runs_root,
    write_config,
)

#: How much of normalized.txt "Show a run's outputs" prints.
PREVIEW_LINES = 20

TYPICAL_FLOW = "Typical flow: 1 fetch → 2 normalize → 3 review"


def run_command(argv: list[str]) -> int:
    """A subcommand, exactly as typed on the command line."""
    from .cli import main

    try:
        return main(argv)
    except SystemExit as stop:  # argparse rejects its arguments this way
        return stop.code if isinstance(stop.code, int) else 2


def error(text: str) -> None:
    say(mark(f"error: {text}", "bad"))


def separator() -> None:
    """A blank line and a dim rule, so one action's output ends visibly."""
    print()
    prompts.rule()


def menu_options() -> list[Option]:
    return [
        Option(a.label, a.description, value=a.key, key=a.key, help=a.help, command=a.command)
        for a in ITEMS
    ] + [Option(QUIT.label, "", value=QUIT.key, key=QUIT.key, help="leave the menu")]


def first_screen() -> None:
    say(mark(f"transcript-normalizer {helptext.version()}", "title"))
    say(mark(helptext.build_line(), "hint"))
    # D-052, D-061: say where the files go, unless it is simply here.
    base = base_dir()
    detail("Working in" if base == Path.cwd() else "Your files", base, "path", indent="")
    from .runs import portable_dir

    if portable_dir() is not None and not os.environ.get(DATA_DIR_ENV):
        say(mark(f"portable mode: everything stays in {portable_dir()}", "hint"))
    say(TYPICAL_FLOW)
    say(pack_line_of_first_screen())
    for line in included_update_lines():
        say(mark(line, "need"))
    # D-105: the keys are said once, beside the question, not also here.
    start_merge_check()


#: D-088: what the first screen says when no pack is installed.
NO_PACK_YET = "No pack installed yet: you will be asked what the video is about."


def included_updates() -> list[tuple[str, str, str]]:
    """D-097: installed packs, as installed (not edited here), whose copy
    included in this program is newer: (name, installed version, included
    version). Read from disk only, so the first screen never waits."""
    from . import registry
    from .runs import included_packs

    record = registry.installed()
    found = []
    for name, path in included_packs().items():
        have = str((record.get(name) or {}).get("version") or "")
        if not have or registry.edited(name):
            continue
        mine = registry.pack_info(path)[0]
        if registry.newer(mine, have):
            found.append((name, have, mine))
    return found


def included_update_lines() -> list[str]:
    return [f"{name} {mine} is included in this version (installed: {have}). Packs → Update packs installs it."
            for name, have, mine in included_updates()]


def pack_line_of_first_screen() -> str:
    """The pack offered first (D-065), or that there is none to offer (D-088)."""
    first = next(iter(packs_in_order()), None)
    return f"Pack offered first: {first}" if first else NO_PACK_YET


#: D-069, amended: the look for merges the menu started, if any.
_merge_check = None
#: The tests turn it off, so what the look finds is there when the menu is drawn.
MERGE_CHECK_IN_BACKGROUND = True


def start_merge_check() -> None:
    """In the background: the first screen never waits for the packs repository."""
    global _merge_check
    from .merge import OfferCheck

    _merge_check = OfferCheck().start(background=MERGE_CHECK_IN_BACKGROUND)


def merge_offers() -> list:
    """What the background look found, or nothing while it is still looking."""
    return (_merge_check.ready() or []) if _merge_check is not None else []


def merge_notice(offer) -> str:
    return f"{offer.line()} Packs → Merge an update merges it."


def announce_merges() -> None:
    """Once, the first time the menu is drawn after the look has finished."""
    if _merge_check is None or _merge_check.announced or _merge_check.ready() is None:
        return
    _merge_check.announced = True
    for offer in merge_offers():
        say(mark(merge_notice(offer), "need"))


# ------------------------------------------------------------------ runs


def choose_run(question: str) -> Path | None:
    """A list of runs (id, date, title); the run directory picked, or None."""
    runs = list_runs()
    if not runs:
        error(f"no runs under {runs_root()}; fetch a video first (1)")
        return None
    width = max(len(r.id) for r in runs)
    picked = prompts.select(
        question,
        [Option(r.id.ljust(width), f"{r.date or '-':10s}  {r.title}", value=r.id) for r in runs],
        hint="the video's id, its publication date and its title",
    )
    return None if picked is None else runs_root() / picked


def caption_of(run: Path) -> Path | None:
    caption = run / CAPTION_FILE
    if not caption.exists():
        error(f"{run.name} has no {CAPTION_FILE} to normalize")
        return None
    return caption


def newest_run() -> Path | None:
    """The run whose caption was written last: the one a fetch just made."""
    captions = sorted(runs_root().glob(f"*/{CAPTION_FILE}"), key=lambda p: p.stat().st_mtime)
    return captions[-1].parent if captions else None


def pending_count(run: Path) -> int:
    """How many forms needs-review/pending.txt still lists (D-023)."""
    from .cli import NEVER_ASKED, SKIPPED

    pending = needs_review_dir(run) / PENDING_FILE
    if not pending.exists():
        return 0
    return sum(
        1
        for line in pending.read_text(encoding="utf-8").splitlines()
        if line.startswith("  ") and not line.startswith("    ") and line.endswith((NEVER_ASKED, SKIPPED))
    )


# ------------------------------------------------------------------ actions


#: D-062: what the file dialog of "A file on this computer" offers.
MEDIA_SUFFIXES = (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".mp4", ".mkv", ".webm", ".mov")


def fetch() -> None:
    """D-062: a link or a file; for a link, the platform's caption (which
    track) or local transcription; then the offer to normalize."""
    stage("Fetch")
    while True:
        where = prompts.select("Where is it?", [
            Option("A link (YouTube and others)", value="link"),
            Option("A file on this computer", value="file"),
        ])
        if where is None:
            return
        if (fetch_link() if where == "link" else fetch_file()) != BACK:
            return


def fetch_link() -> str | None:
    """Paste a link, read the video, choose caption or transcription."""
    from .ingest.console import Output
    from .ingest.fetch import (
        FULL_CAN_TRANSCRIBE, CookiesUnreadable, FetchError, SignInRequired, UnsupportedSite, duration_text,
        fetch_dir, is_lite_build, missing_extra, no_captions, read_metadata, tracks,
    )

    source = prompts.text("The video's link", hint="YouTube, Vimeo, TikTok, Instagram and others")
    if not source:
        return BACK
    if "://" not in source or missing_extra("yt_dlp"):
        # Not a link (a path typed here still works), or nothing to read links
        # with: fetch says which, in its own words.
        return after_fetch(run_command(["fetch", source]))
    while True:
        try:
            meta = read_metadata(source, Output())
            break
        except (SignInRequired, CookiesUnreadable) as failure:
            way = sign_in_way_out(failure)
            if way != SIGNED_IN:
                return way
        except UnsupportedSite as failure:  # D-079: said plainly, not as an error
            say(mark(str(failure), "need"))
            return None
        except FetchError as failure:
            error(f"could not read the video: {failure}")
            return None
    for label, value, kind in (
        ("title", meta.title, "value"), ("channel", meta.channel, "value"),
        ("published", meta.published, "value"),
        ("duration", duration_text(meta.duration), "number"),
    ):
        detail(label, value, kind)
    listed, translations = tracks(meta)
    if not listed and not translations:
        # D-078: most sites but YouTube have no captions: straight to transcribing.
        if is_lite_build():
            say(mark(f"{no_captions(meta.site)} {FULL_CAN_TRANSCRIBE}", "need"))
            return None
        say(mark(no_captions(meta.site), "need"))
        if transcription_unavailable():
            say(mark(f"  {transcription_unavailable()}", "hint"))
            return None
        if not prompts.confirm(
            "Transcribe the audio on this computer instead?",
            default=True,
            hint="downloads the audio and runs speech recognition; this can take minutes",
        ):
            return None
        return after_fetch(transcribe_link(source), fetch_dir(meta.id))
    while True:
        how = prompts.select(
            "Use the platform's caption, or transcribe the audio on this computer?",
            [
                Option("The platform's caption", "quick; the text the platform shows", value="caption"),
                Option("Transcribe the audio on this computer", "downloads the audio; can take minutes",
                       value="speech", disabled=transcription_unavailable(short=True)),
            ],
            default="caption",
        )
        if how is None:
            return BACK
        if how == "speech":
            return after_fetch(transcribe_link(source), fetch_dir(meta.id))
        track = choose_track(meta, listed, translations)
        if track is None:
            continue
        code = signed_in_fetch(["fetch", source, "--track", track, "--caption-only", "--no-video-info"])
        if code == 1 and not transcription_unavailable() and prompts.confirm(
            "Transcribe the audio on this computer instead?",
            default=True,
            hint="downloads the audio and runs speech recognition; this can take minutes",
        ):
            code = transcribe_link(source)
        return after_fetch(code, fetch_dir(meta.id))


def transcription_unavailable(short: bool = False) -> str:
    """Why this installation cannot transcribe audio; "" when it can."""
    from .ingest.fetch import LITE_BUILD, is_lite_build, missing_extra

    if is_lite_build():
        return "full build only" if short else LITE_BUILD
    if missing_extra("faster_whisper"):
        return "needs the ingest extra" if short else (
            "Local transcription needs the ingest extra: pip install 'transcript-normalizer[ingest]'"
        )
    return ""


def transcribe_link(source: str) -> int | str | None:
    # The title, channel and duration are on screen already.
    return signed_in_fetch(["fetch", source, "--whisper", "--no-video-info"])


#: What sign_in_way_out returns when a sign-in was chosen: try again.
SIGNED_IN = "signed in"


def sign_in_way_out(failure=None) -> str | None:
    """D-071: YouTube's check (or a sign-in that could not be read) in plain
    words, and the ways out. SIGNED_IN when a sign-in was saved, to try again;
    otherwise what fetch_link returns: None (later), BACK, or a file's fetch."""
    from .ingest.fetch import SignInRequired

    if failure is not None:  # fetch, run as a command, has said it already
        say(mark(str(failure), "need" if isinstance(failure, SignInRequired) else "bad"))
    while True:
        way = prompts.select("What now?", [
            Option("Sign in with your browser's login",
                   "yt-dlp reads it for the download; nothing is copied", value="sign-in"),
            Option("Try again later", "the check usually passes after a while", value="later"),
            Option("Use a file from this computer", "audio, video or a caption you already have", value="file"),
        ])
        if way is None:
            return BACK
        if way == "later":
            return None
        if way == "file":
            return fetch_file()
        if choose_cookies():
            return SIGNED_IN


def signed_in_fetch(argv: list[str]) -> int | str | None:
    """`fetch` with argv; when YouTube asks for a sign-in, the ways out, and
    the same command again once one is chosen (D-071)."""
    from .ingest.fetch import EXIT_SIGN_IN

    code = run_command(argv)
    while code in (EXIT_SIGN_IN, EXIT_CAPTION_EXISTS):
        if code == EXIT_CAPTION_EXISTS:  # D-091: fetch has said what is there
            way = replace_or_keep()
            if way != REPLACE:
                return way
            argv = [*argv, "--replace-caption"]
        else:
            way = sign_in_way_out()
            if way != SIGNED_IN:
                return way
        code = run_command(argv)
    return code


#: What replace_or_keep returns when the text there is to be replaced.
REPLACE = "replace"


def replace_or_keep() -> int | str | None:
    """D-091: a text from another source is in the run folder. REPLACE, or 0
    to go on with the one there, or BACK."""
    way = prompts.select("The run folder already has a text. What now?", [
        Option("Keep the one there", "nothing is downloaded; it is the one normalized next", value="keep"),
        Option("Replace it", "the current text and what was made from it are kept in a replaced-… folder",
               value=REPLACE),
    ], default="keep")
    if way is None:
        return BACK
    return REPLACE if way == REPLACE else 0


#: The track-list option that opens the automatic translations.
TRANSLATIONS = "\0translations"
#: D-063: YouTube answers HTTP 429 to a translated track more often.
RATE_LIMITED = "(translations are rate-limited more often)"


def default_track(meta, listed) -> str | None:
    """D-045: the original language's track, the channel's own first (D-081);
    without one, what fetch without --lang would take (D-080)."""
    from .ingest.fetch import choose_language, in_original_language, video_language

    for track in listed:
        if in_original_language(meta, track):
            return track.code
    code, _ = choose_language(meta, video_language(meta)[0])
    return code or (listed[0].code if listed else None)


def choose_track(meta, listed, translations) -> str | None:
    """D-062: the caption track, by name; the default is today's choice.
    A video with one track has nothing to choose: it is named, not asked."""
    if len(listed) == 1 and not translations:
        detail("caption", listed[0].name)
        return listed[0].code
    options = [Option(t.name, value=t.code) for t in listed]
    if translations:
        options.append(Option("Other languages (automatic translations)…",
                              f"{len(translations)} language(s) {RATE_LIMITED}", value=TRANSLATIONS))
    while True:
        picked = prompts.select(
            "Which caption?",
            options,
            hint="in the original language, the channel's own caption, then the original audio's, "
            "are the closest to what was said",
            default=default_track(meta, listed),
        )
        if picked != TRANSLATIONS:
            return picked
        picked = prompts.select(
            "Which language?",
            [Option(t.name, RATE_LIMITED, value=t.code) for t in translations],
            hint="a machine translation of the original audio's caption",
        )
        if picked is not None:
            return picked


def fetch_file() -> str | None:
    """A file: a caption goes straight to normalizing, audio or video to
    local transcription."""
    from .cli import caption_run

    path = pick_file(Path.home())
    if path is NO_PICKER:
        say(mark("  no file dialog here; type the path instead", "hint"))
        answer = prompts.text(
            "Path to the file",
            hint="audio or video (transcribed here), or a .srt, .vtt or legenda.txt caption",
            kind="path",
        )
        path = Path(answer.strip().strip("'\"")).expanduser() if answer else None
    if path is None:
        return BACK
    if not path.is_file():
        error(f"no file at {path}")
        return None
    if path.suffix.lower() in CAPTION_SUFFIXES:  # already a text: nothing to transcribe
        normalize_run(caption_run(path), path, chained=True)
        return None
    return after_fetch(signed_in_fetch(["fetch", str(path)]), runs_root() / path.stem)


def after_fetch(code: int | str | None, run: Path | None = None) -> str | None:
    """The step after a fetch: normalize, if the user wants. A code that is
    not a number is where the sign-in's ways out led (D-071): passed on.
    `run` is the folder fetch wrote into, when the menu knows it: a fetch that
    used the text already there (D-091) wrote nothing, so the newest is not it."""
    if not isinstance(code, int):
        return code
    if code != 0:
        error("fetch did not finish")
        return
    run = run if run is not None and (run / CAPTION_FILE).exists() else newest_run()
    if run and prompts.confirm("Next: normalize this run now?", default=True):
        normalize_run(run, chained=True)


#: The answer to "What is this video about?" that no installed pack covers.
NO_PACK = "\0none"
#: D-088: the answer that makes a pack from a field template.
FROM_TEMPLATE = "\0template"
#: D-088: an answer that installs a pack first; the pack's name follows.
INSTALL = "\0install:"


def pack_line(path: Path) -> str:
    """`pt-BR · 0.3.4 · 150 terms`: what the pack chooser shows beside a name."""
    import yaml

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return "(unreadable)"
    parts = [str(data.get("language") or "?"), str(data.get("version") or "?")]
    parts.append(f"{len(data.get('terms') or ())} terms")
    return " · ".join(parts)


def available_line(a) -> str:
    """D-088: a pack there to install: `pt-BR · 0.4.0 · 352 terms  (included, not installed)`."""
    from .registry import included_packs

    included = included_packs().get(a.name)
    what = pack_line(included) if included is not None and a.entry is None else \
        " · ".join(filter(None, [a.language, a.version, a.description]))
    return f"{what}  {a.mark}"


#: D-061: config.toml's key for the pack offered first.
FIRST_PACK = "pack"


def packs_in_order() -> dict[str, Path]:
    """Every installed pack, the one chosen in Settings first."""
    packs = installed_packs()
    first = read_config().get(FIRST_PACK)
    if first in packs:
        packs = {first: packs[first], **{n: p for n, p in packs.items() if n != first}}
    return packs


#: D-088: how long "What is this video about?" waits for the packs repository
#: when its index is not cached, and how long it then stops trying.
ABOUT_WAIT_SECONDS = 3
ABOUT_RETRY_SECONDS = 10 * 60
#: index url -> when it was last not reached.
_index_missed: dict[str, float] = {}


def about_index() -> dict | None:
    """The packs repository's index for "What is this video about?": the
    day's cached one, else what it answers within a few seconds; None when it
    was not reached (and, for a while, without asking again)."""
    import time

    from . import registry
    from .packfiles import index_cached_within

    url = registry.index_url()
    if time.time() - _index_missed.get(url, float("-inf")) < ABOUT_RETRY_SECONDS:
        return None
    index = index_cached_within(ABOUT_WAIT_SECONDS, url)
    if index is None:
        _index_missed[url] = time.time()
    return index


def install_for_menu(a) -> Path | None:
    """D-088: `pack install`, which says in one line what it installed; the
    installed pack, or None when it was not."""
    if run_command(a.install_argv()) != 0:
        error(f"{a.name} was not installed")
        return None
    return installed_packs().get(a.name)


def choose_pack(question: str, allow_none: bool) -> Path | str | None:
    """D-054: the pack for this video, NO_PACK for another area, None for back.

    With `allow_none` (the question "What is this video about?", D-088): the
    installed packs, then the included ones not installed, then the
    repository's not installed (when it is reached), then a pack of your own
    from a template (FROM_TEMPLATE), then none. Picking one that is not
    installed installs it. Without `allow_none` only the installed packs, and
    with one installed, that pack, without asking.
    """
    from . import registry

    packs = packs_in_order()
    if not allow_none:
        if not packs:
            error("no pack installed; Packs (6) → Get a pack installs one")
            return None
        if len(packs) == 1:
            return next(iter(packs.values()))
    options = [Option(name, pack_line(path), value=path) for name, path in packs.items()]
    to_install = {}
    if allow_none:
        for a in registry.available(about_index()):
            if a.entry is not None and a.entry.too_new():
                continue  # D-087: not for this engine; Get a pack says why
            to_install[a.name] = a
            options.append(Option(a.name, available_line(a), value=INSTALL + a.name))
        options.append(Option("Create your own from a template…", "a new pack for your field; you add its terms",
                              value=FROM_TEMPLATE))
        options.append(Option("None / another area", "skip normalization: no pack covers it", value=NO_PACK))
    while True:
        picked = prompts.select(
            question,
            options,
            hint="the pack whose terms this video uses; a pack applied to another field only does harm",
        )
        if not (isinstance(picked, str) and picked.startswith(INSTALL)):
            return picked
        installed = install_for_menu(to_install[picked.removeprefix(INSTALL)])
        if installed is not None:
            return installed


#: The option of "Normalize which run?" that asks for a path instead.
A_FILE = "\0file"
#: What "Normalize a run" takes as a typed path.
CAPTION_SUFFIXES = (".txt", ".srt", ".vtt")


def typed_caption() -> Path | None:
    """A caption file the user types the path of, or None."""
    answer = prompts.text(
        "Path to a caption file",
        hint="a legenda.txt (m:ss text lines), or a .srt or .vtt subtitle",
        kind="path",
    )
    if not answer:
        return None
    path = Path(answer.strip().strip("'\"")).expanduser()
    if not path.is_file():
        error(f"no file at {path}")
        return None
    if path.suffix.lower() not in CAPTION_SUFFIXES:
        error(f"{path.name}: expected {', '.join(CAPTION_SUFFIXES)}")
        return None
    return path


#: What normalize_run returns when Back was chosen at its first question.
BACK = "back"


def normalize() -> None:
    """A run from the list, or a file typed by its path; Back from the pack
    question comes back to this list (D-061)."""
    from .cli import caption_run

    stage("Normalize")
    file_option = Option("A file…", "type the path to a .txt, .srt or .vtt", value=A_FILE, key="f")
    while True:
        runs = list_runs()
        if runs:
            width = max(len(r.id) for r in runs)
            picked = prompts.select(
                "Normalize which run?",
                [Option(r.id.ljust(width), f"{r.date or '-':10s}  {r.title}", value=r.id) for r in runs]
                + [file_option],
                hint="the video's id, its publication date and its title; f for a file",
            )
        else:
            picked = A_FILE
        if picked is None:
            return
        if picked != A_FILE:
            run, caption = runs_root() / picked, None
        else:
            caption = typed_caption()
            if not caption:
                if runs:
                    continue
                return
            run = caption_run(caption)
        if normalize_run(run, caption) != BACK:
            return


def normalize_run(
    run: Path, caption: Path | None = None, chained: bool = False, pack: Path | None = None,
    followups: bool = True,
) -> str | None:
    """Normalize, offer the review, then a term you noticed (D-066), then the folder.

    `chained` when another step led here, which then labels this one. BACK
    when the pack question was answered with Back, before anything was written.
    `pack` skips the pack question: the run is normalized again with it.
    `followups=False` (normalizing again after a term was added) leaves out
    "Add a term you noticed?" and "Open the folder?": they were asked (D-077).
    """
    from .cli import is_subtitle, is_unfit

    if chained:
        stage("Normalize", run.name)
    caption = caption or caption_of(run)
    if not caption:
        return None
    pack = pack or choose_pack("What is this video about?", allow_none=True)
    if pack is None:
        return BACK
    if pack == NO_PACK:
        say(mark("No pack for this area, so nothing was normalized.", "need"))
        say(mark("  Packs (6) gets a pack from the repository, or creates one for your field.", "hint"))
        return None
    if pack == FROM_TEMPLATE:  # D-088: a new pack has no terms, so nothing to normalize yet
        if create_pack():
            say(mark("  Add its terms (Packs → Edit a pack), then normalize this run again.", "hint"))
        return None
    say(mark(f"Normalizing {run.name}", "title"))
    argv = ["normalize", str(caption), "--summary", "--menu", "--pack", str(pack), *generic(pack)]
    code = run_command(argv)
    if code == EXIT_CAPTION_EXISTS:  # D-091: a .vtt or .srt whose lines differ from the run's text
        way = replace_or_keep()
        if way == REPLACE:
            code = run_command([*argv, "--replace-caption"])
        elif way == 0:
            caption = run / CAPTION_FILE
            code = run_command(["normalize", str(caption), *argv[2:]])
        else:
            return None
    if code != 0:
        error("normalize did not finish")
        return None
    if is_unfit(run):  # D-054: normalize said so, and applied nothing
        offer_noticed(run, pack)  # a missing term may be why
        return None
    if is_subtitle(caption):  # converted into the run's legenda.txt
        caption = run / CAPTION_FILE
    count = pending_count(run)
    if not count:
        say(mark("Nothing to confirm. Done.", "ok"))
    else:
        say(mark("Close guesses are in the text already, names found by sound are not; your answers correct it and teach the next ones.", "hint"))
        if prompts.confirm(f"Next: review the {count} uncertain one(s) now?", default=True):
            review_run(run, caption, pack, chained=True, followups=followups)
            return None
    if followups:
        offer_noticed(run, pack)
        offer_folder(run)
    return None


#: D-061: what "Review pending" says on a run with nothing to ask.
NOTHING_TO_REVIEW = "nothing to review for this run"


def review() -> None:
    """A run, then a pack; Back from the pack question comes back to the runs."""
    from .cli import is_unfit

    stage("Review")
    while True:
        run = choose_run("Review which run?")
        if not run:
            return
        # A refused pack (D-054) leaves nothing pending either; there is no
        # folder to offer, since nothing was done.
        if is_unfit(run) or not pending_count(run):
            say(mark(NOTHING_TO_REVIEW, "need"))
            return
        pack = choose_pack("Review against which pack?", allow_none=False)
        if pack:
            review_run(run, pack=pack)
            return


def review_run(
    run: Path, caption: Path | None = None, pack: Path | None = None, chained: bool = False,
    followups: bool = True,
) -> None:
    """The review; `chained` when normalize has just printed the counters.

    D-077: after the summary, in this order and once each: contribute (only
    when this review changed the learned layer), a term you noticed, the folder.
    """
    from .core.pack import load_learned
    from .runs import learned_file

    caption = caption or caption_of(run)
    if not caption:
        return
    if chained:
        stage("Review", run.name)
    say(mark(f"Reviewing {run.name}", "title"))
    layer = learned_file(pack or default_pack(), None)
    before = load_learned(layer)
    argv = ["normalize", str(caption), "--review", "--menu", "--quiet" if chained else "--summary"]
    code = run_command(argv + (["--pack", str(pack), *generic(pack)] if pack else []))
    if code not in (0, 130):  # 130: interrupted at the summary, nothing kept (D-072)
        error("review did not finish")
        return
    if load_learned(layer) != before:
        offer_contribution(pack)
    if followups:
        offer_noticed(run, pack or default_pack())
        offer_folder(run)


def offer_contribution(pack: Path | None) -> None:
    """D-056: after a review that changed the learned layer (D-077), if the
    layer has something the pack does not and that was not offered before (D-107)."""
    from .contribute import new_items

    pack = pack or default_pack()
    if not new_items(pack):
        return
    if prompts.confirm("Contribute what you taught the tool?", default=False):
        run_command(["pack", "propose", "--pack", pack.stem])


def open_folder(path: Path) -> bool:
    """The system's file manager on `path`; False when there is none to call."""
    try:
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - Windows only
            return True
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        if shutil.which(opener) is None:
            return False
        subprocess.Popen(
            [opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except OSError:
        return False


def offer_folder(run: Path) -> None:
    if not prompts.confirm("Open the folder?", default=False):
        return
    if open_folder(run):
        say("opened ", mark(run, "path"))
    else:
        say("the folder: ", mark(run, "path"))


def show() -> None:
    run = choose_run("Show which run?")
    if not run:
        return
    for path in sorted(p for p in run.rglob("*") if p.is_file()):
        say("  ", mark(path, "path"))
    normalized = run / NORMALIZED_FILE
    if not normalized.exists():
        say(mark("not normalized yet.", "need"))
        return
    lines = normalized.read_text(encoding="utf-8").splitlines()
    say(f"\n{NORMALIZED_FILE}, first {min(PREVIEW_LINES, len(lines))} of {len(lines)} lines:")
    print(helptext.wrap_block("\n".join(lines[:PREVIEW_LINES])))
    offer_noticed(run, None)


def listing() -> None:
    run_command(["list"])


def help_text() -> None:
    run_command(["help"])


# ------------------------------------------------------------------ a term you noticed (D-066)

#: How many of the run's lines are shown for the form typed.
NOTICED_LINES = 5


def generic(pack: Path) -> list[str]:
    """D-068: `--allow-generic` for a pack whose language has no module, said once."""
    import yaml

    from . import languages

    try:
        code = str((yaml.safe_load(Path(pack).read_text(encoding="utf-8")) or {}).get("language") or "")
        languages.for_code(code)
    except languages.LanguageNotFound:
        say(mark(f"  no language module for {code or '?'}: matching with the generic one "
                 "(no inflections, no unit rules)", "hint"))
        return ["--allow-generic"]
    except (OSError, yaml.YAMLError):
        pass
    return []


def lines_with(caption: Path, form: str) -> list[str]:
    """The caption's `m:ss text` lines where `form` occurs as whole words."""
    from .languages import generic as plain

    target = f" {plain.normalize(form)} "
    found = []
    for line in caption.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        if target.strip() and target in f" {plain.normalize(line.split(' ', 1)[-1])} ":
            found.append(line.strip())
    return found


def own_copy(name: str, path: Path, doing: str) -> bool:
    """D-066: an included or repository pack is read-only; offer the user's own copy."""
    from .packfiles import MINE, source_of

    source = source_of(name, path)
    if source == MINE:
        return True
    article = "an" if source[0] in "aeiou" else "a"
    say(mark(f"  {name} is {article} {source} pack, read-only.", "need"))
    if not prompts.confirm(f"Make your own copy of {name} to {doing}?", default=True):
        return False
    return run_command(["pack", "copy", name]) == 0


def allowed_classes(path: Path) -> list[str]:
    import yaml

    from .core.pack import pack_classes

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return list(pack_classes(data, path))


def choose_class(path: Path) -> str | None:
    return prompts.select("Which class?", [
        Option(c, value=c) for c in allowed_classes(path)
    ], hint="a label for whoever reads the output; `unidade` is never matched by similarity")


def offer_noticed(run: Path, pack: Path | None) -> bool:
    """After normalizing, a review, or showing a run: offer to add a term.
    True when the run was normalized again (without asking this again, D-077)."""
    if not prompts.confirm("Add a term you noticed?", default=False):
        return False
    return add_noticed(run, pack)


def add_noticed(run: Path, pack: Path | None) -> bool:
    """The wrong form, shown in the run's lines; what it should be; then the
    pack gets a variant (or alias) of an existing term, or a new term."""
    from .core.pack import Learned, load_pack

    stage("Add a term", run.name)
    caption = caption_of(run)
    if caption is None:
        return False
    if pack is None:
        pack = choose_pack("Add it to which pack?", allow_none=False)
        if pack is None:
            return False
    pack = Path(pack)
    name = pack.stem
    if not own_copy(name, pack, "add to it"):
        return False
    pack = installed_packs()[name]
    while True:
        form = prompts.text("The wrong form you saw", hint="as the caption has it, e.g. SEMIG", kind="type")
        if not form:
            return False
        found = lines_with(caption, form)
        if not found:
            error(f"{form!r} is not in {run.name}'s caption; type it as the caption has it")
            continue
        say(mark(f"  in {len(found)} line(s) of {run.name}" + (f", the first {NOTICED_LINES}:" if len(found) > NOTICED_LINES else ":"), "hint"))
        for line in found[:NOTICED_LINES]:
            say("    ", line)
        if prompts.confirm(f"Is {form!r} the form you saw?", default=True):
            break
    canonical = prompts.text("What it should be", hint="the term, as it should be written", kind="type")
    if not canonical:
        return False
    loaded = load_pack(pack, learned=Learned(), allow_generic=True)
    existing = loaded.term_named(canonical)
    if existing is not None:
        kind = prompts.select(f"{existing.term} is in the pack. How did the speaker say it?", [
            Option("A mishearing", f"a variant: {form} is corrected to {existing.term} from now on", value="variant"),
            Option("The term, said that way", f"an alias: {form} is recognized and kept as said", value="alias"),
        ])
        if kind is None:
            return False
        argv = ["pack", "add-term", name, existing.term, f"--{kind}", form]
        if kind == "variant":
            argv += ask_context(name, existing.term, form)
    else:
        klass = choose_class(pack)
        if klass is None:
            return False
        argv = ["pack", "add-term", name, canonical, "--class", klass]
        if loaded.normalize(form) != loaded.normalize(canonical):
            argv += ["--variant", form, *ask_context(name, canonical, form)]
    if run_command(argv) != 0:
        return False
    if prompts.confirm(f"Normalize {run.name} again with it?", default=True):
        # D-077: the folder is offered once, by whoever asked to add the term.
        normalize_run(run, pack=installed_packs()[name], chained=True, followups=False)
        return True
    return False


# ------------------------------------------------------------------ editing a pack (D-066)


def none_installed() -> bool:
    """D-088: says so when no pack is installed: a fresh data directory."""
    if installed_packs():
        return False
    say(mark("no pack installed yet; Get a pack installs one", "need"))
    return True


def choose_own_pack(question: str, doing: str) -> str | None:
    """A pack from the installed ones; a read-only one is copied first."""
    from .packfiles import source_of

    if none_installed():
        return None
    packs_ = installed_packs()
    picked = prompts.select(question, [
        Option(name, f"{source_of(name, path)} · {pack_line(path)}", value=name) for name, path in packs_.items()
    ])
    if picked is None or not own_copy(picked, packs_[picked], doing):
        return None
    return picked


def term_names(name: str) -> list[str]:
    import yaml

    data = yaml.safe_load(installed_packs()[name].read_text(encoding="utf-8")) or {}
    return [str(t["term"]) for t in data.get("terms") or []]


def choose_term(name: str, question: str) -> str | None:
    """Type part of a term (or of one of its forms); pick it from the matches."""
    from .packedit import forms_of, language_of, read

    _, data = read(installed_packs()[name])
    language = language_of(data)
    while True:
        typed = prompts.text("Which term? Type part of it", hint="a term, an alias or a variant", kind="type")
        if not typed:
            return None
        needle = language.normalize(typed)
        matches = [t for t in data.get("terms") or []
                   if any(needle in language.normalize(str(f)) for f in forms_of(t))]
        if not matches:
            error(f"no term of {name} has {typed!r} in it")
            continue
        picked = prompts.select(question, [Option(str(t["term"]), str(t.get("class") or ""), value=str(t["term"]))
                                          for t in matches[:TERM_CHOICES]],
                                hint=f"{len(matches)} match(es)" + (f"; the first {TERM_CHOICES}" if len(matches) > TERM_CHOICES else ""))
        if picked is not None:
            return picked


#: How many matches choose_term lists.
TERM_CHOICES = 20


def lines_typed(title: str, hint: str) -> list[str]:
    """One per line; an empty line ends."""
    out = []
    while True:
        line = prompts.text(title if not out else f"{title} (another, or empty to finish)", hint=hint, kind="type")
        if not line:
            return out
        out.append(line)


def ask_context(name: str, term: str, form: str) -> list[str]:
    """D-086: after a variant, whether it is also an ordinary word, and if so
    the pack terms that appear in a video when it means `term`. Enter skips."""
    from .packedit import language_of, read

    _, data = read(installed_packs()[name])
    language = language_of(data)
    common = getattr(language, "common_words", frozenset())
    others = [str(t["term"]) for t in data.get("terms") or []
              if str(t["term"]) != term and language.normalize(str(t["term"])) not in common]
    if not others:
        return []
    picked = prompts.multi_select(
        f"Is '{form}' also an ordinary word? If so, pick the pack terms that appear in a video "
        f"when it means {term}",
        [Option(t, value=t) for t in others],
        hint="Enter skips: it is corrected wherever it appears",
    )
    return ["--context", ",".join(picked)] if picked else []


def add_variants(name: str, term: str, variants: list[str], first: list[str]) -> None:
    """`first` (an add-term or edit-term command) with the variants that need
    no context, then one add-term per variant that has one (D-086)."""
    contexts = {v: ask_context(name, term, v) for v in variants}
    plain = [v for v in variants if not contexts[v]]
    if run_command([*first, *[a for v in plain for a in (first_flag(first), v)]]) != 0:
        return
    for variant, extra in contexts.items():
        if extra:
            run_command(["pack", "add-term", name, term, "--variant", variant, *extra])


def first_flag(command: list[str]) -> str:
    return "--add-variant" if command[1] == "edit-term" else "--variant"


def add_term(name: str) -> None:
    term = prompts.text("The term, as it should be written", hint="its canonical form, e.g. metformina", kind="type")
    if not term:
        return
    klass = choose_class(installed_packs()[name])
    if klass is None:
        return
    aliases = lines_typed("Other correct names", "one per line: a brand, a plural, the full form; empty line ends")
    variants = lines_typed("What the recognizer wrote instead", "one per line, as the caption has it; empty line ends")
    add_variants(name, term, variants, ["pack", "add-term", name, term, "--class", klass,
                                        *[a for alias in aliases for a in ("--alias", alias)]])


def edit_term(name: str) -> None:
    term = choose_term(name, "Edit which term?")
    if term is None:
        return
    run_command(["pack", "show", name, "--search", term])
    change = prompts.select(f"What would you like to change in {term}?", [
        Option("Add aliases", value="add-alias"), Option("Add variants", value="add-variant"),
        Option("Remove an alias", value="remove-alias"), Option("Remove a variant", value="remove-variant"),
        Option("Change its class", value="class"), Option("Rename it", value="rename"),
    ])
    if change is None:
        return
    if change == "class":
        klass = choose_class(installed_packs()[name])
        values = [("--class", klass)] if klass else []
    elif change == "rename":
        new = prompts.text("Its new name", hint="the canonical form", kind="type")
        values = [("--rename", new)] if new else []
    elif change == "add-variant":
        forms = lines_typed("The mishearing", "one per line; empty line ends")
        if forms:
            add_variants(name, term, forms, ["pack", "edit-term", name, term])
        return
    elif change.startswith("add"):
        forms = lines_typed("The form", "one per line; empty line ends")
        values = [(f"--{change}", f) for f in forms]
    else:
        form = prompts.text("Which one, exactly as listed?", kind="type")
        values = [(f"--{change}", form)] if form else []
    if values:
        run_command(["pack", "edit-term", name, term, *[a for pair in values for a in pair]])


def remove_term(name: str) -> None:
    term = choose_term(name, "Remove which term?")
    if term and prompts.confirm(f"Remove {term} from {name}?", default=False):
        run_command(["pack", "remove-term", name, term])


def show_terms(name: str) -> None:
    """Paged; Search… types part of a form."""
    from .packedit import PAGE_SIZE

    page, pages = 1, max(1, -(-len(term_names(name)) // PAGE_SIZE))
    while True:
        run_command(["pack", "show", name, "--page", str(page)])
        options = []
        if page < pages:
            options.append(Option("Next page", f"{page + 1} of {pages}", value="next"))
        if page > 1:
            options.append(Option("Previous page", value="previous"))
        options.append(Option("Search…", "type part of a term, an alias or a variant", value="search"))
        choice = prompts.select("Terms", options)
        if choice is None:
            return
        if choice == "search":
            typed = prompts.text("Search for", kind="type")
            if typed:
                run_command(["pack", "show", name, "--search", typed])
            continue
        page += 1 if choice == "next" else -1


EDIT_ACTIONS = {"add": add_term, "edit": edit_term, "remove": remove_term, "show": show_terms}


def edit_pack() -> None:
    name = choose_own_pack("Edit which pack?", "edit it")
    if name is None:
        return
    while True:
        choice = prompts.select(f"Edit {name}", [
            Option("Add a term", "its class, aliases and variants", value="add"),
            Option("Edit a term", "add or remove forms, change its class, rename", value="edit"),
            Option("Remove a term", "asks once", value="remove"),
            Option("Show terms", "page by page, or search", value="show"),
        ], hint="every change is checked and saved at once, with the next patch version")
        if choice is None:
            return
        EDIT_ACTIONS[choice](name)


def export_pack() -> None:
    if none_installed():
        return
    picked = prompts.select("Export which pack?", [
        Option(name, pack_line(path), value=name) for name, path in installed_packs().items()
    ], hint="written as <name>-<version>.yaml in the folder you choose")
    if picked is None:
        return
    folder = pick_folder(base_dir())
    if folder is NO_PICKER:
        say(mark("  no folder dialog here; type the path instead", "hint"))
        answer = prompts.text("The folder to export to", kind="path")
        folder = Path(answer.strip().strip("'\"")).expanduser() if answer else None
    if folder is not None:
        run_command(["pack", "export", picked, "--to", str(folder)])


def contribute_pack() -> None:
    if none_installed():
        return
    picked = prompts.select("Contribute which pack?", [
        Option(name, pack_line(path), value=name) for name, path in installed_packs().items()
    ], hint="shows what would be sent, and asks, before anything is written")
    if picked is not None:
        run_command(["pack", "propose", "--whole", picked])


# ------------------------------------------------------------------ settings (D-061)

#: config.toml's key for the folder runs/ and packs/ go in.
DATA_DIR = "data_dir"
#: What pick_folder returns where there is no dialog to show.
NO_PICKER = object()


def default_folder() -> Path:
    """Where the files go when Settings has not chosen a folder."""
    return data_dir() if is_frozen() else Path.cwd()


def folder_source() -> str:
    """Why base_dir() is what it is, in a few words."""
    if os.environ.get(DATA_DIR_ENV):
        return f"from {DATA_DIR_ENV}, which wins over Settings"
    from .runs import portable_dir

    if portable_dir() is not None:
        return "portable mode: the data folder beside the program"
    if configured_dir() is not None:
        return "chosen in Settings"
    return "the documents folder" if is_frozen() else "the current folder"


def system_dialog(ask):
    """`ask(filedialog, parent)` in the system's dialog: its answer, or NO_PICKER
    when there is no dialog here (no tkinter, or no display)."""
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError:
        return NO_PICKER
    try:
        root = tkinter.Tk()
    except tkinter.TclError:  # no display
        return NO_PICKER
    try:
        root.withdraw()
        root.attributes("-topmost", True)  # above the terminal, not behind it
        return ask(filedialog, root)
    finally:
        root.destroy()


def pick_folder(initial: Path):
    """The system's folder dialog: a Path, None when cancelled, or NO_PICKER."""
    chosen = system_dialog(lambda dialog, root: dialog.askdirectory(
        parent=root, initialdir=str(initial), mustexist=False, title="Where to save your files"
    ))
    return chosen if chosen is NO_PICKER else (Path(chosen) if chosen else None)


def pick_file(initial: Path):
    """D-062: the system's file dialog: a Path, None when cancelled, or NO_PICKER."""
    pattern = lambda suffixes: " ".join(f"*{s}" for s in suffixes)  # noqa: E731
    chosen = system_dialog(lambda dialog, root: dialog.askopenfilename(
        parent=root, initialdir=str(initial), title="The file to fetch",
        filetypes=[  # the first is the dialog's default (D-063)
            ("All supported (audio, video, captions)", pattern(MEDIA_SUFFIXES + CAPTION_SUFFIXES)),
            ("Audio or video", pattern(MEDIA_SUFFIXES)),
            ("Captions", pattern(CAPTION_SUFFIXES)),
            ("All files", "*"),
        ],
    ))
    return chosen if chosen is NO_PICKER else (Path(chosen) if chosen else None)


def picker_check() -> str:
    """The folder dialog's parts load (the release smoke test, D-061): no window."""
    import tkinter
    from tkinter import filedialog

    return f"tkinter {tkinter.Tcl().eval('info patchlevel')}, filedialog {filedialog.__name__}"


def typed_folder() -> Path | None:
    answer = prompts.text("The folder to save your files in", hint="it is created if it does not exist", kind="path")
    return Path(answer.strip().strip("'\"")).expanduser() if answer else None


def save_setting(key: str, value) -> None:
    settings = read_config()
    settings[key] = value
    write_config(settings)


def choose_folder() -> None:
    """Where to save your files: the dialog, or a typed path without one.
    A portable program keeps its files with it, so there is nothing to choose (D-070)."""
    from .runs import portable_dir

    portable = portable_dir()
    if portable is not None and not os.environ.get(DATA_DIR_ENV):
        say(mark(f"portable mode: everything stays in {portable}", "need"))
        say(mark("  the files live with the program; move the whole folder to move them", "hint"))
        return
    detail("now", base_dir(), "path")
    say(mark(f"  {folder_source()}", "hint"))
    options = [Option("Choose another folder…", "opens the folder dialog", value="pick")]
    if configured_dir() is not None:
        options.append(Option("Use the default again", str(default_folder()), value="default"))
    choice = prompts.select("Where to save your files", options)
    if choice is None:
        return
    if choice == "default":
        save_setting(DATA_DIR, None)
    else:
        folder = pick_folder(base_dir())
        if folder is NO_PICKER:
            say(mark("  no folder dialog here; type the path instead", "hint"))
            folder = typed_folder()
        if folder is None:
            return
        folder = folder.absolute()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as failure:
            error(f"cannot use {folder}: {failure.strerror or failure}")
            return
        save_setting(DATA_DIR, str(folder))
    say(mark("Saved. ", "ok"), "Your files go in ", mark(base_dir(), "path"))
    say(mark("  files saved before stay where they were", "hint"))
    if os.environ.get(DATA_DIR_ENV):
        say(mark(f"  {DATA_DIR_ENV} is set, and wins over this until it is unset", "need"))


def choose_first_pack() -> None:
    """The pack the menu offers first, when it asks what a video is about;
    with one installed, that one, without asking (D-088)."""
    packs = installed_packs()
    if len(packs) == 1:
        picked = next(iter(packs))
        save_setting(FIRST_PACK, picked)
        say(mark("Saved. ", "ok"), "Offered first: ", mark(picked, "path"), mark("  (the only pack installed)", "hint"))
        return
    picked = prompts.select(
        "Which pack should be offered first?",
        [Option(name, pack_line(path), value=name) for name, path in packs.items()],
        hint="the first answer to \"What is this video about?\"",
    )
    if picked is None:
        return
    save_setting(FIRST_PACK, picked)
    say(mark("Saved. ", "ok"), "Offered first: ", mark(picked, "path"))


def pick_cookies_file(initial: Path):
    """D-071: the system's file dialog for a cookies.txt: a Path, None, or NO_PICKER."""
    chosen = system_dialog(lambda dialog, root: dialog.askopenfilename(
        parent=root, initialdir=str(initial), title="Your exported cookies.txt",
        filetypes=[("cookies.txt", "*.txt"), ("All files", "*")],
    ))
    return chosen if chosen is NO_PICKER else (Path(chosen) if chosen else None)


#: D-078: what Settings, the list and the help call it; any site, not only YouTube.
SIGN_IN = "Sign-in (your browser's login)"
#: D-077: the sign-in list's rows that are not a browser.
CHROMIUM_ROW, HOW_ROW = "\0chromium", "\0how"


def sign_in_options(browsers: list[str]) -> list[Option]:
    """D-077: Firefox; one row for the Chromium-based browsers here; Safari
    (macOS); a cookies.txt file; none; how it works. Only what is installed."""
    from .ingest import cookies

    chromium = [b for b in browsers if b in cookies.CHROMIUM]
    warning = cookies.chromium_warning()
    options = []
    if "firefox" in browsers:
        options.append(Option("Firefox", "works best", value="firefox"))
    if chromium:
        found = ", ".join(cookies.NAMES[b] for b in chromium)
        options.append(Option("Chromium-based browser", f"{found}{f' · {warning}' if warning else ''}",
                              value=CHROMIUM_ROW))
    if "safari" in browsers:
        options.append(Option("Safari", value="safari"))
    options += [
        Option("A cookies.txt file…", "exported from your browser; see Help", value="file"),
        Option("None", "fetch without signing in", value="none"),
        Option("How does this work?", value=HOW_ROW),
    ]
    return options


def choose_sign_in() -> str | None:
    """D-077: a browser's name, "file", "none", or None for Back. The list is
    the same in Settings and when fetch meets YouTube's check."""
    from .ingest import cookies

    browsers = cookies.installed_browsers()
    chromium = [b for b in browsers if b in cookies.CHROMIUM]
    while True:
        picked = prompts.select(
            SIGN_IN,
            sign_in_options(browsers),
            hint="the browser you are signed in to YouTube with"
            + ("; none was found on this computer" if not browsers else ""),
        )
        if picked == HOW_ROW:
            for paragraph in cookies.HOW_IT_WORKS.split("\n"):
                say(mark(f"  {paragraph}", "hint"))
            continue
        if picked != CHROMIUM_ROW:
            return picked
        if len(chromium) == 1:
            return chromium[0]
        warning = cookies.chromium_warning()
        one = prompts.select(
            "Which Chromium-based browser?",
            [Option(cookies.NAMES[b], warning, value=b) for b in chromium],
        )
        if one is not None:
            return one


def save_sign_in(value: str | None) -> None:
    """D-078: written under the new key; the old one goes, so it cannot win."""
    from .ingest import cookies

    settings = read_config()
    settings[cookies.CONFIG_KEY] = value
    settings[cookies.OLD_CONFIG_KEY] = None
    write_config(settings)


def choose_cookies() -> bool:
    """D-071: the sign-in (D-078: for every site): a browser, a cookies.txt file, or none.
    config.toml keeps the browser's name or the file's path, never a cookie.
    True when a sign-in was saved."""
    from .ingest import cookies

    current = cookies.configured()
    detail("now", current.label() if current else "none")
    if current is not None and not cookies.setting():
        say(mark("  the cookies.txt in the portable folder, used without asking", "hint"))
    picked = choose_sign_in()
    if picked is None:
        return False
    if picked == "none":
        save_sign_in(None)
        say(mark("Saved. ", "ok"), "Fetching without signing in")
        return False
    if picked == "file":
        path = pick_cookies_file(Path.home())
        if path is NO_PICKER:
            say(mark("  no file dialog here; type the path instead", "hint"))
            answer = prompts.text("Path to cookies.txt", hint="the file your browser extension exported", kind="path")
            path = Path(answer.strip().strip("'\"")).expanduser() if answer else None
        if path is None:
            return False
        if not path.is_file():
            error(f"no file at {path}")
            return False
        picked = str(path.absolute())
    save_sign_in(picked)
    say(mark("Saved. ", "ok"), "Sign-in: ", mark(cookies.from_setting(picked).label(), "path"))
    say(mark("  read by yt-dlp when it fetches; the cookies themselves are never copied", "hint"))
    return True


def settings_saved_where() -> str:
    """Where Settings writes config.toml, in config_file()'s order (D-089, D-070)."""
    from .runs import config_file, portable_dir

    if os.environ.get(DATA_DIR_ENV):
        return f"saved in {config_file()}, beside runs/ and packs/, for every run with {DATA_DIR_ENV} set there"
    if portable_dir() is not None:
        return f"saved in {config_file()}, in the portable folder, for every run of this copy"
    return "saved in your user settings, for every run of the menu"


def settings() -> None:
    """Where to save your files, and the sign-in (D-071, D-078); the pack
    offered first moved to Packs (D-065)."""
    stage("Settings")
    say(mark(f"  {settings_saved_where()}", "hint"))
    from .ingest.fetch import KEEP_AUDIO

    keeping = read_config().get(KEEP_AUDIO) == "yes"
    which = prompts.select("Which setting?", [
        Option("Where to save your files", "runs/ and packs/", value="folder"),
        Option(SIGN_IN, "for sites that ask you to sign in, or YouTube's bot check", value="cookies"),
        Option("Keep the audio after transcribing", f"now: {'on' if keeping else 'off'}", value="audio"),
    ])
    if which == "folder":
        choose_folder()
    elif which == "cookies":
        choose_cookies()
    elif which == "audio":
        choose_keep_audio(keeping)


def choose_keep_audio(keeping: bool) -> None:
    """D-078: after transcribing, keep the downloaded audio as <id>.<ext>, or delete it."""
    from .ingest.fetch import KEEP_AUDIO

    keep = prompts.confirm(
        "Keep the audio after transcribing?",
        default=keeping,
        hint="kept in the run's folder as <video id>.<ext>; otherwise deleted once the text is written",
    )
    if keep is None:
        return
    save_setting(KEEP_AUDIO, "yes" if keep else None)
    say(mark("Saved. ", "ok"), "The audio is ", mark("kept" if keep else "deleted", "path"), " after transcribing")


# ------------------------------------------------------------------ packs (D-065)


def installed_table() -> None:
    run_command(["pack", "list", "--installed"])


def get_pack() -> None:
    """D-088: the included packs not installed, then the repository's; the
    pick is `pack install <name>`. Offline, the included ones still."""
    from . import registry
    from .packfiles import index_within

    say(mark("  reading the packs repository…", "hint"))
    index = index_within(GET_WAIT_SECONDS)
    found = registry.available(index)
    if index is None:
        say(mark("the packs repository could not be reached; "
                 + ("only the packs included in the program are listed" if found else "try again when online"),
                 "need"))
    if not found:
        if index is not None:
            say(mark("every pack there is is installed already" if installed_packs()
                     else "the packs repository lists no packs yet", "need"))
        return
    if all(a.entry is not None and a.entry.too_new() for a in found):  # D-087: nothing this version can install
        for a in found:
            say(mark(a.entry.needs(), "need"))
        return
    picked = prompts.select("Which pack?", [
        Option(a.name, " · ".join(filter(None, [a.version, a.description])) + f"  {a.mark}", value=a.name,
               disabled=a.entry.needs() if a.entry is not None and a.entry.too_new() else "")
        for a in found
    ], hint="installed into your packs/ folder; from the repository, checked against the index's sha256")
    if picked is not None:
        run_command(next(a for a in found if a.name == picked).install_argv())


def create_pack() -> bool:
    """A field template, then a name and a language; `pack create`. True when created."""
    from .packfiles import templates

    known = templates()
    field = prompts.select("Which field?", [
        Option(t.field, t.description.get("en", ""), value=t.field) for t in known.values()
    ], hint="the template gives the pack its classes; the terms are yours to add")
    if field is None:
        return False
    name = prompts.text("The pack's name", hint="lowercase letters, digits and hyphens, e.g. medicina-ptbr", kind="type")
    if not name:
        return False
    lang = prompts.text("Its language", hint="a code such as pt-BR or en", kind="type")
    if not lang:
        return False
    if run_command(["pack", "create", "--template", field, "--name", name, "--lang", lang]) != 0:
        return False
    if prompts.confirm(f"Offer {name} first when the menu asks what a video is about?", default=True):
        save_setting(FIRST_PACK, name)
        say(mark("Saved. ", "ok"), "Offered first: ", mark(name, "path"))
    return True


def pick_pack_file(initial: Path):
    """The system's file dialog, on .yaml files: a Path, None, or NO_PICKER."""
    chosen = system_dialog(lambda dialog, root: dialog.askopenfilename(
        parent=root, initialdir=str(initial), title="The pack file to import",
        filetypes=[("Pack files", "*.yaml"), ("All files", "*")],
    ))
    return chosen if chosen is NO_PICKER else (Path(chosen) if chosen else None)


def import_pack() -> None:
    path = pick_pack_file(Path.home())
    if path is NO_PICKER:
        say(mark("  no file dialog here; type the path instead", "hint"))
        answer = prompts.text("The pack file to import", hint="a .yaml pack", kind="path")
        path = Path(answer.strip().strip("'\"")).expanduser() if answer else None
    if path is not None:
        run_command(["pack", "import", str(path)])


def remove_pack() -> None:
    """Asks twice and shows the path."""
    from .packfiles import source_of

    if none_installed():
        return
    packs = installed_packs()
    picked = prompts.select("Remove which pack?", [
        Option(name, source_of(name, path), value=name) for name, path in packs.items()
    ], hint="an included pack stays in the program, to install again")
    if picked is None:
        return
    path = packs[picked]
    detail("file", path, "path")
    if not prompts.confirm(f"Remove {picked}?", default=False):
        return
    if not prompts.confirm("Really remove it? The file is deleted.", default=False):
        return
    run_command(["pack", "remove", picked])


def update_packs() -> None:
    """D-097: `pack update`: the installed packs not edited here, to their newest
    version, included in the program (no connection) or from the repository."""
    run_command(["pack", "update"])


def merge_update() -> None:
    """D-069: merge an upstream update into a copy, asking about each conflict."""
    found = {o.name: o for o in merge_offers()}
    if not found:
        return
    picked = next(iter(found)) if len(found) == 1 else prompts.select("Merge which pack?", [
        Option(o.name, f"{o.upstream.version} into your copy", value=o.name) for o in found.values()
    ])
    if picked is not None and run_command(["pack", "merge", picked]) == 0:
        _merge_check.merged(picked)


def packs_answered() -> dict[str, Path]:
    """The packs with an answer to take back (D-108): the installed ones, and
    the default, which `normalize` uses without installing it."""
    from .answers import answers

    packs = {default_pack().stem: default_pack(), **installed_packs()}
    return {name: path for name, path in packs.items() if answers(path)}


def undo_answer() -> None:
    """D-108: what the reviews were told, and any of it taken back."""
    from .answers import answers, forget, report

    found = packs_answered()
    if not found:
        return
    name = next(iter(found)) if len(found) == 1 else prompts.select("The answers for which pack?", [
        Option(name, pack_line(path), value=name) for name, path in found.items()
    ])
    if name is None:
        return
    given = answers(found[name])
    picked = prompts.multi_select(
        "Which answers do you take back?",
        [Option(a.said, a.where, value=i) for i, a in enumerate(given)],
        hint="newest first; Enter with none chosen changes nothing",
    )
    if picked:
        chosen = [given[i] for i in picked]
        forget(found[name], chosen)
        report(chosen)


#: How long "Get a pack" waits for the repository's index.
GET_WAIT_SECONDS = 10

PACK_ACTIONS = {
    "installed": installed_table, "get": get_pack, "create": create_pack, "edit": edit_pack,
    "import": import_pack, "export": export_pack, "remove": remove_pack,
    "contribute": contribute_pack, "first": choose_first_pack, "merge": merge_update,
    "update": update_packs, "answers": undo_answer,
}


def registry_installed() -> bool:
    """Whether any pack was installed with `pack install` (and so can be updated)."""
    from .registry import installed

    return bool(installed())


def packs() -> None:
    stage("Packs")
    for offer in merge_offers():
        say(mark(offer.line(), "need"))
    for line in included_update_lines():
        say(mark(line, "need"))
    while True:
        first = next(iter(packs_in_order()), "")
        offered = merge_offers()
        # D-088: offered only with a pack installed to offer
        first_option = [Option("The pack offered first", first, value="first")] if first else []
        merge_option = [Option(
            "Merge an update", ", ".join(f"{o.name} {o.upstream.version}" for o in offered), value="merge",
        )] if offered else []
        # D-097: for the packs installed as they are; a copy of yours is merged instead.
        waiting = included_updates()
        update_option = [Option(
            "Update packs",
            ", ".join(f"{name} {have} → {mine} (included)" for name, have, mine in waiting)
            or "installed packs not edited here, to their newest version",
            value="update",
        )] if registry_installed() else []
        undo_option = [Option(
            "Undo an answer", "take back something you told a review", value="answers",
        )] if packs_answered() else []
        choice = prompts.select("What would you like to do with packs?", merge_option + [
            Option("Installed packs", "name, version, language, terms, size, source", value="installed"),
            Option("Get a pack", "included in the program, or from the packs repository", value="get"),
            Option("Create a pack", "from a field template, with no terms", value="create"),
            Option("Edit a pack", "add, edit, remove and show terms", value="edit"),
            Option("Import a pack file", "a .yaml pack, checked, copied into packs/", value="import"),
            Option("Export a pack file", "as <name>-<version>.yaml, into a folder", value="export"),
            Option("Remove a pack", "an installed one, from packs/", value="remove"),
            Option("Contribute a pack", "propose it to the packs repository", value="contribute"),
        ] + first_option + update_option + undo_option)
        if choice is None:
            return
        PACK_ACTIONS[choice]()
        print()


ACTIONS = {
    "1": fetch, "2": normalize, "3": review, "4": show, "5": listing, "6": packs, "7": settings,
    "8": help_text,
}


def run() -> int:
    """The menu loop: until Quit, Esc or empty input at the menu, or Ctrl+C."""
    first_screen()
    first = True
    try:
        while True:
            if not first:
                separator()
            first = False
            announce_merges()
            choice = prompts.select(
                "What would you like to do?",
                menu_options(),
                hint="pick an action; empty input or Esc here quits",
                back=False,
            )
            if choice is None or choice == QUIT.key:
                return 0
            try:
                ACTIONS[choice]()
            except Exception as failure:  # shown in the menu, never as a traceback
                error(f"{type(failure).__name__}: {failure}")
    except KeyboardInterrupt:
        print()
        return 0
