"""Nội dung prompt gửi cho AI."""
from __future__ import annotations

import json

from .model import LayoutInfo

PLAN_SYSTEM = """You map one slide of an existing presentation onto the layouts of a new template.
You never write or rewrite slide text: you only refer to the existing blocks by their block_id.

Return ONLY JSON matching the given schema:
- roles: one entry per block. Roles: title, subtitle, section_label (a chapter label such as
  "01 · INTRODUCTION" repeated on many slides), body, caption, citation (reference line: authors,
  journal, year), stat (a big highlighted number), footer (conference name + slide number only),
  other (pictures, tables, charts, grouped drawings).
- layout_index: the best layout for this slide's content.
- placements: put every block except footer and section_label into a placeholder_idx of the
  chosen layout, in reading order. Several text blocks may share one body placeholder.
  Use -1 for "free content area" (tables, charts, grouped drawings, or citations with no
  small text placeholder). Never put a picture/table/chart/group into a title or body placeholder.
- split_after_block_id: if the slide has too much text for one slide, the block after which to
  start a second slide; otherwise null.
- image_query: only for slides with little text and no table/chart/drawing that would benefit
  from an illustration, a short English Wikimedia Commons search query; otherwise null.
"""


def plan_user(payload: dict, layouts: list[LayoutInfo], errors: list[str] | None = None) -> str:
    lay = [{"layout_index": l.index, "name": l.name,
            "placeholders": [{"placeholder_idx": p.idx, "kind": p.kind,
                              "box_pct": [round(p.left / 9144e2, 1), round(p.top / 9144e2, 1),
                                          round(p.width / 9144e2, 1), round(p.height / 9144e2, 1)],
                              "font_pt": p.font_pt} for p in l.placeholders]}
           for l in layouts if l.placeholders]
    msg = "SLIDE:\n" + json.dumps(payload, ensure_ascii=False) + \
          "\n\nTEMPLATE LAYOUTS (box in inches: left, top, width, height):\n" + \
          json.dumps(lay, ensure_ascii=False)
    if errors:
        msg += "\n\nYOUR PREVIOUS ANSWER WAS REJECTED. Fix these problems:\n- " + "\n- ".join(errors)
    return msg


TRANSLATE_SYSTEM = """You translate presentation text for a medical audience.
Translate faithfully, paragraph by paragraph: do not summarise, do not add or drop ideas.
Keep EXACTLY as written (do not translate): numbers, units, percentages, p-values, confidence
intervals, drug names, people's and authors' names, reference/citation lines, abbreviations,
and every term in the KEEP list.
Return ONLY JSON matching the schema, with one entry per input block_id and exactly the same
number of paragraphs as the input block."""


def translate_user(payload: list[dict], target_lang: str, keep_terms: list[str],
                   errors: dict[str, list[str]] | None = None) -> str:
    msg = (f"TARGET LANGUAGE: {target_lang}\nKEEP: {json.dumps(keep_terms, ensure_ascii=False)}\n"
           f"BLOCKS:\n{json.dumps(payload, ensure_ascii=False)}")
    if errors:
        msg += "\n\nYOUR PREVIOUS ANSWER HAD PROBLEMS:\n" + json.dumps(errors, ensure_ascii=False)
    return msg


IMAGE_CHECK_SYSTEM = """You check whether a photo or illustration fits a slide of a medical talk.
Answer relevant=true only if the image clearly shows what the slide title and search query are
about and is appropriate for a professional audience. Return ONLY JSON matching the schema."""
