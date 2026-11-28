"""Validasi mesin untuk draf golden: bukti harus kutipan persis, pertanyaan tidak boleh bocor atau merujuk teks."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("generate_golden", Path(__file__).resolve().parent.parent / "scripts" / "generate_golden.py")
gg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gg)

PAGE = "Tarif PPN yang berlaku sejak 1 April 2022 adalah 11 persen dari dasar pengenaan pajak untuk barang kena pajak."


def test_valid_question_passes_and_whitespace_case_are_ignored():
    assert gg.validate("Berapa tarif PPN sejak April 2022?", "adalah 11 persen dari dasar", PAGE) is None
    assert gg.validate("Berapa tarif PPN sejak April 2022?", "ADALAH  11\npersen dari dasar", PAGE) is None


def test_evidence_must_be_verbatim_and_right_length():
    assert "persis" in gg.validate("Berapa tarif PPN sejak April 2022?", "adalah sebelas persen dari dasar", PAGE)
    assert "3-12" in gg.validate("Berapa tarif PPN sejak April 2022?", "11 persen", PAGE)


def test_question_must_not_leak_evidence_or_point_at_the_page():
    assert "membocorkan" in gg.validate("Apakah tarifnya adalah 11 persen dari dasar pengenaan?", "adalah 11 persen dari dasar", PAGE)
    assert "merujuk" in gg.validate("Berapa tarif yang disebut pada halaman ini?", "adalah 11 persen dari dasar", PAGE)
    assert "pendek" in gg.validate("Berapa tarif?", "adalah 11 persen dari dasar", PAGE)


def test_parse_reply_extracts_json_from_chatter():
    assert gg.parse_reply('Tentu! {"question": "a", "evidence": "b"} semoga membantu') == {"question": "a", "evidence": "b"}
    assert gg.parse_reply('{"skip": true}') == {"skip": True}
    assert gg.parse_reply("bukan json") is None
    assert gg.parse_reply("{rusak") is None


def test_evidence_must_be_unique_in_the_document():
    doc = PAGE + " Halaman lain. " + PAGE
    assert "unik" in gg.validate("Berapa tarif PPN sejak April 2022?", "adalah 11 persen dari dasar", PAGE, doc)
    assert gg.validate("Berapa tarif PPN sejak April 2022?", "adalah 11 persen dari dasar", PAGE, PAGE) is None
