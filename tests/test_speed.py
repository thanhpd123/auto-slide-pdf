"""Gọi AI song song và lưu kết quả kế hoạch để lần chạy sau không phải gọi lại."""
import json
import random
import threading
import time

from autoslide.ai.fake import FakeLLM
from autoslide.analyze import PlanChoice, plan_slide
from autoslide.cache import PlanCache
from autoslide.extract import extract_deck
from autoslide.pipeline import Options, restyle
from autoslide.template import read_layouts


def test_plan_cache_hit_skips_llm(template_path, old_deck_path, tmp_path):
    slides, layouts = extract_deck(old_deck_path), read_layouts(template_path)
    cache = PlanCache(tmp_path / "c")
    first, fb = plan_slide(FakeLLM([PlanChoice(option=2, image_query="lung")]), slides[1], layouts, cache=cache)
    assert fb is False
    again_llm = FakeLLM([])
    again, fb2 = plan_slide(again_llm, slides[1], layouts, cache=cache)
    assert again == first and fb2 is False and again_llm.calls == []


def test_cache_stores_no_slide_text(template_path, old_deck_path, tmp_path):
    slides, layouts = extract_deck(old_deck_path), read_layouts(template_path)
    cache = PlanCache(tmp_path / "c")
    plan_slide(FakeLLM([PlanChoice(option=1)]), slides[1], layouts, cache=cache)
    blob = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "c").rglob("*.json"))
    assert blob and "Why this matters" not in blob and "First point" not in blob


def test_cache_key_depends_on_text_and_model(template_path, old_deck_path, tmp_path):
    slides, layouts = extract_deck(old_deck_path), read_layouts(template_path)
    cache = PlanCache(tmp_path / "c")
    plan_slide(FakeLLM([PlanChoice(option=1)]), slides[1], layouts, cache=cache)
    slides[1].blocks[1].paragraphs[0].runs[0].text = "Changed title"
    llm = FakeLLM([PlanChoice(option=1)])
    plan_slide(llm, slides[1], layouts, cache=cache)
    assert len(llm.calls) == 1
    other = FakeLLM([PlanChoice(option=1)])
    other.name = "other-model"
    plan_slide(other, slides[1], layouts, cache=cache)
    assert len(other.calls) == 1


def test_fallback_result_is_not_cached(template_path, old_deck_path, tmp_path):
    slides, layouts = extract_deck(old_deck_path), read_layouts(template_path)
    cache = PlanCache(tmp_path / "c")
    plan_slide(FakeLLM([]), slides[1], layouts, cache=cache)
    llm = FakeLLM([PlanChoice(option=1)])
    plan_slide(llm, slides[1], layouts, cache=cache)
    assert len(llm.calls) == 1


class SlowChooser:
    """AI giả an toàn khi chạy song song: chờ ngẫu nhiên rồi chọn phương án 1."""
    name = "slow"
    supports_images = False

    def __init__(self):
        self.lock = threading.Lock()
        self.active = self.peak = 0

    def complete_json(self, system, user, schema, images=()):
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(random.uniform(0.05, 0.15))
        with self.lock:
            self.active -= 1
        if schema is PlanChoice:
            return PlanChoice(option=1)
        raise RuntimeError("unexpected schema")


def test_pipeline_runs_in_parallel_and_keeps_order(template_path, old_deck_path, tmp_path):
    llm = SlowChooser()
    res = restyle(old_deck_path, template_path, tmp_path / "out", llm,
                  Options(add_images=False, previews=False, workers=3, cache_dir=None))
    assert llm.peak >= 2
    assert [no for no, _ in res.report.layouts] == [1, 2, 3, 4, 5, 6, 7]
    assert res.report.fallback_slides == []
    assert res.report.text_check.ok
