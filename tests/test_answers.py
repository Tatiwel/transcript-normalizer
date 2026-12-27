"""D-108: an answer given in a review can be taken back."""

import shutil

import pytest

from transcript_normalizer import answers, review
from transcript_normalizer.cli import main
from transcript_normalizer.core.pack import Learned, load_learned, save_learned
from transcript_normalizer.runs import BUNDLED_PACKS

from .test_interactive import menu

PACK = BUNDLED_PACKS / "financas-ptbr.yaml"
CAPTION = "0:01 Klabin payout dividendo\n0:32 o payout sobre esse emitida\n"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "packs").mkdir()
    shutil.copy(PACK, tmp_path / "packs" / "financas-ptbr.yaml")
    layer = (
        Learned()
        .confirm("Klabin", "Clabinha", decided="2026-12-01")
        .alias("Klabin", "Klabinão", decided="2026-12-02")
        .reject("emitida", "EBITDA", decided="2026-12-27")
    )
    save_learned(layer, tmp_path / "packs" / "financas-ptbr.learned.yaml")
    run = tmp_path / "runs" / "aula"
    run.mkdir(parents=True)
    (run / "legenda.txt").write_text(CAPTION, encoding="utf-8")
    review.write_local(run, [("preço teto", "preço tit"), ("dividendo", "dividendas")])
    return tmp_path


def learned(home):
    return load_learned(home / "packs" / "financas-ptbr.learned.yaml")


def test_without_a_form_it_lists_every_answer(home, capsys):
    assert main(["pack", "forget"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "  emitida is not EBITDA  (every video, 2026-12-27)",
        "  Klabinão is Klabin, said that way  (every video, 2026-12-02)",
        "  Clabinha → Klabin  (every video, 2026-12-01)",
        "  preço tit → preço teto  (only in aula)",
        "  dividendas → dividendo  (only in aula)",
    ]


@pytest.mark.parametrize("form, left", [
    ("EMITIDA", ({"Klabin"}, {"Klabin"}, 0)), ("clabinha", (set(), {"Klabin"}, 1)), ("Klabinão", ({"Klabin"}, set(), 1)),
])
def test_an_answer_is_taken_back_and_the_others_stay(home, form, left):
    assert main(["pack", "forget", form]) == 0
    now = learned(home)
    assert (set(now.confirmed), set(now.aliases), len(now.rejected)) == left


def test_a_no_taken_back_is_asked_again(home):
    run = home / "runs" / "aula"
    normalize = ["normalize", str(run / "legenda.txt"), "--quiet"]
    assert main(normalize) == 0
    assert "esse emitida" in (run / "normalized.txt").read_text(encoding="utf-8")
    assert main(["pack", "forget", "emitida"]) == 0
    assert main(normalize) == 0
    assert "esse EBITDA" in (run / "normalized.txt").read_text(encoding="utf-8")
    assert "emitida" in (run / "needs-review" / "pending.txt").read_text(encoding="utf-8")


def test_a_local_answer_is_taken_back_from_its_run(home):
    run = home / "runs" / "aula"
    assert main(["pack", "forget", "dividendas", "--run", "aula"]) == 0
    assert review.read_local(run) == [("preço teto", "preço tit")]
    assert main(["pack", "forget", "preço tit"]) == 0
    assert not review.local_path(run).exists()


def test_a_form_with_two_answers_needs_which(home, capsys):
    save_learned(learned(home).reject("emitida", "OPEX"), home / "packs" / "financas-ptbr.learned.yaml")
    assert main(["pack", "forget", "emitida"]) == 1
    assert "say which with --term, --run or --every-video" in capsys.readouterr().err
    assert len(learned(home).rejected) == 2
    assert main(["pack", "forget", "emitida", "--term", "ebitda"]) == 0
    assert [r.term for r in learned(home).rejected] == ["OPEX"]


def test_one_answer_for_every_video_and_one_for_a_run(home, capsys):
    run = home / "runs" / "aula"
    review.write_local(run, [("Klabin", "clabinha")])
    assert main(["pack", "forget", "clabinha", "--term", "Klabin"]) == 1
    assert main(["pack", "forget", "clabinha", "--every-video"]) == 0
    assert not learned(home).confirmed and ("Klabin", "clabinha") in review.read_local(run)


def test_the_menu_finds_the_answers_for_the_default_pack_not_installed(home):
    from transcript_normalizer import interactive

    (home / "packs" / "financas-ptbr.yaml").unlink()
    assert list(interactive.packs_answered()) == ["financas-ptbr"]


def test_an_unknown_form_or_pack_changes_nothing(home, capsys):
    before = learned(home)
    assert main(["pack", "forget", "nada"]) == 1
    assert main(["pack", "forget", "emitida", "--pack", "biomed-ptbr"]) == 1
    assert learned(home) == before


def test_the_menu_takes_back_what_is_chosen(home, monkeypatch, capsys):
    from transcript_normalizer import interactive

    monkeypatch.setattr(interactive, "merge_offers", list)
    seen = []
    monkeypatch.setattr(interactive.prompts, "multi_select", lambda title, options, **_: seen.extend(options) or [0, 3])
    interactive.undo_answer()
    assert [o.label for o in seen][0] == "emitida is not EBITDA"
    assert not learned(home).rejected and review.read_local(home / "runs" / "aula") == [("dividendo", "dividendas")]
    assert "forgotten: emitida is not EBITDA" in capsys.readouterr().out


def test_the_packs_menu_offers_it_only_with_an_answer(home, monkeypatch, capsys):
    _, out, _ = menu(home, monkeypatch, capsys, ["6", "b", "q"])
    assert "Undo an answer" in out
    (home / "packs" / "financas-ptbr.learned.yaml").unlink()
    shutil.rmtree(home / "runs")
    _, out, _ = menu(home, monkeypatch, capsys, ["6", "b", "q"])
    assert "Undo an answer" not in out
    assert answers.answers(PACK) == []
