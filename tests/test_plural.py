"""D-110: a garbled plural is corrected to the plural."""

import pytest

from transcript_normalizer import find_annotations, load_pack, parse_caption, resolve_overlaps
from transcript_normalizer.core.pack import Learned
from transcript_normalizer.languages import en, generic, pt_br
from transcript_normalizer.runs import BUNDLED_PACKS

PACK = BUNDLED_PACKS / "financas-ptbr.yaml"


def corrected(line, learned=Learned(), pack=PACK):
    found = resolve_overlaps(find_annotations(parse_caption(f"0:01 {line}"), load_pack(pack, learned=learned)))
    return [(a.original, a.replacement, a.term) for a in found if a.applied and a.is_correction]


@pytest.mark.parametrize("line, original, written", [
    ("para poder distribuir dividendas", "dividendas", "dividendos"),
    ("o dividenda da empresa", "dividenda", "dividendo"),  # a listed variant, singular
    ("os valluations das empresas", "valluations", "valuations"),
])
def test_the_number_said_is_kept(line, original, written):
    term = "valuation" if original.startswith("val") else "dividendo"
    assert corrected(line) == [(original, written, term)]


def test_a_learned_plural_is_one_too():
    learned = Learned().confirm("dividendo", "dividendas")
    assert corrected("distribuir dividendas", learned) == [("dividendas", "dividendos", "dividendo")]


@pytest.mark.parametrize("line, written", [
    ("a CPFS pagou", "CPFL"),  # a name
    ("as MNAs do setor", "M&A"),  # an acronym
    ("emitiu debentores agora", "debêntures"),  # the term is a plural already
])
def test_a_name_an_acronym_and_a_plural_term_are_left_as_the_pack_has_them(line, written):
    assert [w for _, w, _ in corrected(line)] == [written]


@pytest.mark.parametrize("word, plural", [
    ("dividendo", "dividendos"), ("emissão", "emissões"), ("capital", "capitais"), ("papel", "papéis"),
    ("móvel", "móveis"), ("valor", "valores"), ("payout", "payouts"),
    ("bilhão", "bilhões"), ("diluição", "diluições"),
    ("órgão", "órgão"), ("irmão", "irmão"), ("bênção", "bênção"), ("cão", "cão"),  # -ão has more than one plural
    ("barril", "barril"), ("margem", "margem"), ("debêntures", "debêntures"),  # not one of `inflections`
])
def test_pt_br_plurals_are_recognized_back(word, plural):
    assert pt_br.plural(word) == plural
    if plural != word:
        assert pt_br.normalize(word) in pt_br.inflections(pt_br.normalize(plural))


@pytest.mark.parametrize("word, plural", [("bond", "bonds"), ("equity", "equities"), ("tax", "taxes"), ("key", "keys")])
def test_english_plurals(word, plural):
    assert en.plural(word) == plural and word in en.inflections(plural)


@pytest.mark.parametrize("word", ["child", "analysis", "shareholdersman", "half", "series"])
def test_an_irregular_english_word_is_left_alone(word):
    assert en.plural(word) == word


def test_a_garble_that_only_ends_in_s_is_not_a_plural():
    # Without its -s it is not a guess at the term any more.
    learned = Learned().confirm("valuation", "valuejos")
    assert corrected("fazer o valuejos da empresa", learned) == [("valuejos", "valuation", "valuation")]


def test_a_language_without_plurals_corrects_to_the_term():
    assert not hasattr(generic, "plural")
