from pptx import Presentation


def test_fixtures_open(template_path, old_deck_path):
    old = Presentation(old_deck_path)
    tpl = Presentation(template_path)
    assert len(old.slides) == 7
    assert len(tpl.slides) == 0
    assert len(tpl.slide_layouts) >= 5
    assert not any(sh.is_placeholder for sh in old.slides[1].shapes)
