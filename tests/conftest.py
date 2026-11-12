import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fixtures_builder import make_old_deck, make_template  # noqa: E402


@pytest.fixture
def template_path(tmp_path):
    return make_template(tmp_path / "template.pptx")


@pytest.fixture
def old_deck_path(tmp_path):
    return make_old_deck(tmp_path / "old.pptx")


@pytest.fixture
def old_deck_43_path(tmp_path):
    return make_old_deck(tmp_path / "old43.pptx", aspect="4:3")
