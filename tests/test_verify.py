import shutil
import unicodedata

from pptx import Presentation

from autoslide.verify import check_translation, deck_paragraphs, normalize, verify_text


def _edit(path, old, new):
    prs = Presentation(path)
    for s in prs.slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.text == old:
                            r.text = new
    prs.save(path)


def _remove(path, text):
    prs = Presentation(path)
    for s in prs.slides:
        for sh in list(s.shapes):
            if sh.has_text_frame and sh.text_frame.text == text:
                sh._element.getparent().remove(sh._element)
    prs.save(path)


def test_verify_identical_ok(old_deck_path):
    assert verify_text(old_deck_path, old_deck_path, dropped=set(), allowed_suffixes=()).ok


def test_verify_detects_missing_and_extra(old_deck_path, tmp_path):
    out = tmp_path / "out.pptx"
    shutil.copy(old_deck_path, out)
    _edit(out, "Thank you", "Thanks!")
    res = verify_text(old_deck_path, out, dropped=set(), allowed_suffixes=())
    assert "Thank you" in res.missing and "Thanks!" in res.extra and not res.ok


def test_verify_allows_suffix_and_dropped(old_deck_path, tmp_path):
    out = tmp_path / "out.pptx"
    shutil.copy(old_deck_path, out)
    _edit(out, "Thank you", "Thank you (tiếp)")
    _remove(out, "CONF 2026 · 2")
    res = verify_text(old_deck_path, out, dropped={"CONF 2026 · 2"},
                      allowed_suffixes=(" (tiếp)",))
    assert res.ok, res


def test_verify_split_pieces(old_deck_path, tmp_path):
    out = tmp_path / "out.pptx"
    shutil.copy(old_deck_path, out)
    _edit(out, "Thank you", "Thank ")
    res = verify_text(old_deck_path, out, dropped=set(), allowed_suffixes=(),
                      split_pieces={"Thank you": ["Thank ", "you"]})
    assert not res.ok  # thiếu mảnh "you"
    prs = Presentation(out)
    prs.slides[6].shapes.add_textbox(0, 0, 100, 100).text_frame.text = "you"
    prs.save(out)
    res = verify_text(old_deck_path, out, dropped=set(), allowed_suffixes=(),
                      split_pieces={"Thank you": ["Thank ", "you"]})
    assert res.ok, res


def test_verify_normalizes_unicode_and_spaces():
    nfd = unicodedata.normalize("NFD", "Tổng quan  chung")
    assert normalize(nfd) == normalize("Tổng quan chung")
    assert normalize("a\vb\tc") == "a b c"


def test_deck_paragraphs_includes_tables_groups_notes(old_deck_path):
    paras = deck_paragraphs(old_deck_path)
    assert {"Group", "r1c1", "40%", "Notes 3"} <= paras


def test_check_translation_numbers():
    assert check_translation("12.5% of 1,234", "12,5% trong 1.234", []) == []
    assert len(check_translation("12.5% of 1,234", "trong 1.234", [])) == 1
    assert check_translation("Use XYZ now", "Dùng ngay", ["XYZ"])
    assert check_translation("Hello", "", [])


def test_verify_allowed_extra(old_deck_path, tmp_path):
    out = tmp_path / "out.pptx"
    shutil.copy(old_deck_path, out)
    prs = Presentation(out)
    prs.slides[0].shapes.add_textbox(0, 0, 100, 100).text_frame.text = "Ảnh: A, CC0, Wikimedia Commons"
    prs.save(out)
    assert not verify_text(old_deck_path, out, dropped=set(), allowed_suffixes=()).ok
    assert verify_text(old_deck_path, out, dropped=set(), allowed_suffixes=(),
                       allowed_extra={"Ảnh: A, CC0, Wikimedia Commons"}).ok
