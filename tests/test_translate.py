from pptx import Presentation

from plans import SECTION_LAYOUT, fixture_plans
from autoslide.ai.base import LLMError
from autoslide.ai.fake import FakeLLM
from autoslide.build import build_deck
from autoslide.extract import extract_deck
from autoslide.translate import TranslatedBlock, TranslationBatch, translate_deck, write_bilingual
from autoslide.verify import deck_paragraphs


def _echo_batch(slide, transform=lambda t: "VI " + t, notes=True):
    blocks = [TranslatedBlock(block_id=b.id, paragraphs=[transform(p.text) for p in b.paragraphs])
              for b in slide.blocks if b.kind == "text"]
    if notes and slide.notes:
        blocks.append(TranslatedBlock(block_id=f"s{slide.no}notes",
                                      paragraphs=[transform(p.text) for p in slide.notes]))
    return TranslationBatch(blocks=blocks)


def test_translate_happy_path(old_deck_path):
    slides = extract_deck(old_deck_path)[:2]
    llm = FakeLLM([_echo_batch(s) for s in slides])
    texts, notes, flagged = translate_deck(llm, slides, "vi", [])
    assert texts["s2b2"][0].text == "VI Why this matters"
    assert notes[1][0].text == "VI Notes 1"
    assert flagged == []
    assert texts["s2b3"][1].level == 1


def test_translate_wrong_paragraph_count_retries(old_deck_path):
    s = extract_deck(old_deck_path)[1]
    bad = _echo_batch(s)
    bad.blocks[2].paragraphs = bad.blocks[2].paragraphs[:1]
    llm = FakeLLM([bad, _echo_batch(s)])
    texts, _, flagged = translate_deck(llm, [s], "vi", [])
    assert len(llm.calls) == 2 and flagged == []
    assert len(texts["s2b3"]) == 3


def test_translate_missing_number_falls_back_to_original(old_deck_path):
    s = extract_deck(old_deck_path)[5]  # nhóm hình + tiêu đề, không có số trong chữ text
    s1 = extract_deck(old_deck_path)[1]
    strip_digits = lambda t: "VI " + "".join(c for c in t if not c.isdigit())
    llm = FakeLLM([_echo_batch(s1, strip_digits), _echo_batch(s1, strip_digits)])
    texts, _, flagged = translate_deck(llm, [s1], "vi", [])
    assert "s2b4" not in texts  # dòng trích dẫn có số → giữ nguyên
    assert any(no == 2 and "giữ nguyên chữ gốc" in msg for no, msg in flagged)
    assert texts["s2b2"][0].text == "VI Why this matters"


def test_translate_llm_error_keeps_original(old_deck_path):
    s = extract_deck(old_deck_path)[0]
    texts, _, flagged = translate_deck(FakeLLM([LLMError("x"), LLMError("y")]), [s], "vi", [])
    assert texts == {} and flagged


def test_translate_flags_tables_and_groups(old_deck_path):
    slides = extract_deck(old_deck_path)
    llm = FakeLLM([_echo_batch(s) for s in slides])
    _, _, flagged = translate_deck(llm, slides, "vi", [])
    msgs = {no for no, m in flagged if "chưa được dịch" in m}
    assert {4, 6} <= msgs


def test_bilingual_file_contains_both(old_deck_path, tmp_path):
    slides = extract_deck(old_deck_path)[:2]
    texts, notes, _ = translate_deck(FakeLLM([_echo_batch(s) for s in slides]), slides, "vi", [])
    html = write_bilingual(tmp_path / "b.html", slides, texts, notes).read_text(encoding="utf-8")
    assert "Why this matters" in html and "VI Why this matters" in html
    assert "bác sĩ cần đọc lại" in html


def test_build_with_translations_places_translated_text(template_path, old_deck_path, tmp_path):
    slides = extract_deck(old_deck_path)
    texts, notes, _ = translate_deck(FakeLLM([_echo_batch(s) for s in slides]), slides, "vi", [])
    out = tmp_path / "out.pptx"
    build_deck(template_path, slides, fixture_plans(), out, texts=texts, notes=notes,
               section_layout=SECTION_LAYOUT)
    paras = deck_paragraphs(out)
    assert "VI Why this matters" in paras and "Why this matters" not in paras
    assert "VI Notes 2" in paras


def test_translation_does_not_spread_first_run_format():
    from autoslide.model import Paragraph, Run
    from autoslide.translate import _to_paragraphs
    sup = Paragraph([Run("2", baseline=30000), Run(" footnote text")])
    bold = Paragraph([Run("Note:", bold=True), Run(" normal")])
    allb = Paragraph([Run("All", bold=True), Run(" bold", bold=True)])
    out = _to_paragraphs([sup, bold, allb], ["2 chú thích", "Lưu ý: thường", "Tất cả đậm"])
    assert out[0].runs[0].baseline is None
    assert out[1].runs[0].bold is None
    assert out[2].runs[0].bold is True
