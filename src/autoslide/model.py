"""Kiểu dữ liệu dùng chung giữa các bước."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel


LINE_BREAK = "\v"  # xuống dòng mềm trong đoạn (a:br)


@dataclass
class Run:
    text: str
    bold: bool | None = None
    italic: bool | None = None
    underline: bool | None = None
    baseline: int | None = None


@dataclass
class Paragraph:
    runs: list[Run]
    level: int = 0

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


BlockKind = Literal["text", "picture", "table", "group", "chart", "other"]


@dataclass
class Block:
    id: str
    kind: BlockKind
    paragraphs: list[Paragraph]
    left: int
    top: int
    width: int
    height: int
    font_pt: float | None = None
    shape_xml: bytes | None = None
    image_blob: bytes | None = None
    image_ext: str | None = None


@dataclass
class SourceSlide:
    no: int
    blocks: list[Block]
    notes: list[Paragraph]
    width: int
    height: int


PlaceholderKind = Literal["title", "body", "picture", "table", "chart", "other"]


@dataclass
class PlaceholderInfo:
    idx: int
    kind: PlaceholderKind
    left: int
    top: int
    width: int
    height: int
    font_pt: float
    font_name: str | None = None      # font chữ của ô (để đo đúng bề rộng chữ)
    line_spacing: float = 1.0          # hệ số giãn dòng (lnSpc spcPct)
    para_space_pt: float | None = None  # khoảng cách trước + sau đoạn (spcBef + spcAft), pt
    v_inset: int = 91440               # lề trên + dưới của khung chữ (mặc định 0.05" × 2)


@dataclass
class LayoutInfo:
    index: int
    name: str
    placeholders: list[PlaceholderInfo] = field(default_factory=list)


Role = Literal[
    "title", "subtitle", "section_label", "body", "caption",
    "citation", "stat", "footer", "other",
]


class BlockRole(BaseModel):
    block_id: str
    role: Role


class Placement(BaseModel):
    block_id: str
    placeholder_idx: int  # -1 = vùng nội dung tự do


class SlidePlan(BaseModel):
    roles: list[BlockRole]
    layout_index: int
    placements: list[Placement]
    split_after_block_id: str | None = None
    image_query: str | None = None
