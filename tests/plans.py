"""Kế hoạch viết tay cho deck giả (template mặc định python-pptx)."""
from autoslide.model import BlockRole, Placement, SlidePlan

# layout của template mặc định: 0 Title Slide, 1 Title and Content, 2 Section Header,
# 5 Title Only, 8 Picture with Caption (title 0, picture 1, body 2)
SECTION_LAYOUT = 2


def _plan(layout, roles, placements, **kw):
    return SlidePlan(
        layout_index=layout,
        roles=[BlockRole(block_id=b, role=r) for b, r in roles],
        placements=[Placement(block_id=b, placeholder_idx=i) for b, i in placements],
        **kw)


def fixture_plans():
    return [
        _plan(0, [("s1b1", "title"), ("s1b2", "subtitle")], [("s1b1", 0), ("s1b2", 1)]),
        _plan(1, [("s2b1", "section_label"), ("s2b2", "title"), ("s2b3", "body"),
                  ("s2b4", "citation"), ("s2b5", "footer")],
              [("s2b2", 0), ("s2b3", 1), ("s2b4", -1)]),
        _plan(1, [("s3b1", "section_label"), ("s3b2", "title"), ("s3b3", "body")],
              [("s3b2", 0), ("s3b3", 1)]),
        _plan(1, [("s4b1", "section_label"), ("s4b2", "title"), ("s4b3", "other")],
              [("s4b2", 0), ("s4b3", -1)]),
        _plan(8, [("s5b1", "title"), ("s5b2", "body"), ("s5b3", "other")],
              [("s5b1", 0), ("s5b2", 2), ("s5b3", 1)]),
        _plan(5, [("s6b1", "title"), ("s6b2", "other")], [("s6b1", 0), ("s6b2", -1)]),
        _plan(5, [("s7b1", "title")], [("s7b1", 0)]),
    ]
