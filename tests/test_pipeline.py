import os
import subprocess
import sys
from pathlib import Path

import pytest

from autoslide.ai.fake import FakeLLM
from autoslide.pipeline import InputError, Options, Report, check_inputs, detect_lang, restyle
from autoslide.extract import extract_deck
from autoslide.model import Paragraph, Run, SourceSlide, Block


def test_pipeline_end_to_end_fake_llm(template_path, old_deck_path, tmp_path):
    msgs = []
    res = restyle(old_deck_path, template_path, tmp_path / "out", FakeLLM([]), progress=msgs.append)
    assert res.pptx.exists()
    assert res.report.text_check is not None and res.report.text_check.ok, res.report.text_check
    assert res.report.fallback_slides == [1, 2, 3, 4, 5, 6, 7]
    assert 3 in [no for no, _ in res.report.split]
    assert "CONF 2026 · 2" in res.report.dropped
    assert any("7/7" in m for m in msgs)
    assert (tmp_path / "out" / "report.txt").exists()


def test_pipeline_translate_failure_keeps_original_and_writes_bilingual(template_path, old_deck_path, tmp_path):
    res = restyle(old_deck_path, template_path, tmp_path / "out", FakeLLM([]),
                  Options(target_lang="vi", add_images=False))
    assert res.report.text_check is not None and res.report.text_check.ok
    assert res.bilingual is not None and res.bilingual.exists()
    assert any("giữ nguyên chữ gốc" in m for _, m in res.report.flagged)


def test_pipeline_no_images_option(template_path, old_deck_path, tmp_path):
    res = restyle(old_deck_path, template_path, tmp_path / "out", FakeLLM([]), Options(add_images=False))
    assert res.credits is None


def test_report_vietnamese_mentions_split_and_flagged():
    r = Report(split=[(3, 2)], layouts=[(1, "Title Slide")], flagged=[(6, "Hình vẽ tay")],
               dropped=["CONF · 2"], fallback_slides=[1], text_check=None)
    text = r.to_vietnamese()
    assert "Slide 3" in text and "2 slide" in text and "Hình vẽ tay" in text and "CONF · 2" in text


def test_detect_lang():
    def slide(t):
        return SourceSlide(no=1, blocks=[Block(id="s1b1", kind="text", paragraphs=[Paragraph([Run(t)])],
                                               left=0, top=0, width=1, height=1)], notes=[], width=1, height=1)
    assert detect_lang([slide("Tổng quan về bệnh và điều trị")]) == "vi"
    assert detect_lang([slide("Overview of the disease")]) == "other"


def test_check_inputs_bad_file(tmp_path, template_path):
    bad = tmp_path / "bad.pptx"
    bad.write_text("not a pptx")
    with pytest.raises(InputError, match="Không đọc được file"):
        check_inputs(bad, template_path)


def test_cli_bad_file_vietnamese_error(tmp_path, template_path):
    bad = tmp_path / "bad.pptx"
    bad.write_text("not a pptx")
    env = dict(os.environ, GEMINI_API_KEY="x", PYTHONIOENCODING="utf-8")
    p = subprocess.run([sys.executable, "-m", "autoslide", "restyle", "--source", str(bad),
                        "--template", str(template_path), "--out", str(tmp_path / "o"), "--ai", "gemini"],
                       capture_output=True, text=True, encoding="utf-8", env=env)
    assert p.returncode == 1
    assert "Không đọc được file" in p.stderr
    assert "Traceback" not in p.stderr


class EchoTranslator:
    """Giả lập AI: lập kế hoạch thì lỗi (dùng dự phòng), dịch thì thêm 'VI ' vào trước."""
    name = "echo"
    supports_images = False

    def complete_json(self, system, user, schema, images=()):
        import json
        from autoslide.ai.base import LLMError
        from autoslide.translate import TranslationBatch
        if schema is not TranslationBatch:
            raise LLMError("no plan")
        payload = json.loads(user.split("BLOCKS:\n", 1)[1].split("\n\n", 1)[0])
        return TranslationBatch(blocks=[{"block_id": b["block_id"],
                                         "paragraphs": ["VI " + t for t in b["paragraphs"]]} for b in payload])


def test_pipeline_translate_mode_verifies_output(template_path, old_deck_path, tmp_path):
    res = restyle(old_deck_path, template_path, tmp_path / "out", EchoTranslator(),
                  Options(target_lang="vi", add_images=False))
    assert res.report.text_check is not None
    assert res.report.text_check.ok, res.report.text_check


def test_expected_paragraphs_swaps_translations(old_deck_path):
    from autoslide.model import Paragraph as Pa, Run as Ru
    from autoslide.verify import expected_paragraphs
    slides = extract_deck(old_deck_path)
    exp = expected_paragraphs(old_deck_path, slides, {"s2b2": [Pa([Ru("VI Why this matters")])]},
                              {1: [Pa([Ru("VI Notes 1")])]})
    assert "VI Why this matters" in exp and "Why this matters" not in exp
    assert "VI Notes 1" in exp and "Notes 1" not in exp
    assert "Thank you" in exp
