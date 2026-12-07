"""Figure regions and figure units (plan S1 step 4).

M1 has no vision model: a figure unit holds its caption plus any text printed inside the figure region,
is marked `vision_transcribed: false`, and carries low extraction confidence. Vision transcription of
figures (axes, units, significance markers) arrives with the LLM client in M2.
"""

from __future__ import annotations

from dataclasses import dataclass

from sei.ingest.units import make_unit
from sei.models import BBox, Locator, SourceUnit

BBoxT = tuple[float, float, float, float]
FIGURE_CONFIDENCE = 0.6  # below the 0.8 extraction threshold: downstream confidence is lowered
FIGURE_NO_REGION_CONFIDENCE = 0.3


@dataclass
class FigureRegion:
    bbox: BBoxT


def _area(b: BBoxT) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def overlap_fraction(inner: BBoxT, outer: BBoxT) -> float:
    """Share of `inner`'s area that lies inside `outer`."""
    ix = max(0.0, min(inner[2], outer[2]) - max(inner[0], outer[0]))
    iy = max(0.0, min(inner[3], outer[3]) - max(inner[1], outer[1]))
    a = _area(inner)
    return (ix * iy) / a if a > 0 else 0.0


def find_figure_regions(mupdf_page, table_bboxes: list[BBoxT]) -> list[FigureRegion]:
    """Embedded images and clusters of vector drawing, excluding tiny marks and table rulings."""
    rects: list[BBoxT] = []
    try:
        rects += [tuple(i["bbox"]) for i in mupdf_page.get_image_info()]
    except Exception:
        pass
    try:
        rects += [tuple(r) for r in mupdf_page.cluster_drawings()]
    except Exception:
        pass
    out: list[FigureRegion] = []
    for r in rects:
        w, h = r[2] - r[0], r[3] - r[1]
        if w < 40 or h < 30:
            continue
        if any(overlap_fraction(r, t) >= 0.5 for t in table_bboxes):
            continue
        out.append(FigureRegion(bbox=r))
    return out


def build_figure_unit(paper_id: str, file: str, page: int, printed_page: str | None, figure_id: str,
                      bbox: BBoxT, caption: str | None, printed_text: list[str], parent_id: str | None,
                      has_region: bool) -> SourceUnit:
    loc = Locator(paper_id=paper_id, kind="figure", file=file, page=page, printed_page=printed_page,
                  figure_id=figure_id, bboxes=[BBox(page=page, x0=bbox[0], y0=bbox[1], x1=bbox[2], y1=bbox[3])])
    parts = [caption] if caption else []
    if printed_text:
        parts.append("Printed text: " + " ".join(printed_text))
    return make_unit(
        loc, "figure", "\n".join(parts), parent_id=parent_id,
        confidence=FIGURE_CONFIDENCE if has_region else FIGURE_NO_REGION_CONFIDENCE,
        structured={"caption": caption, "printed_text": printed_text, "vision_transcribed": False,
                    "approximate": False, "region_found": has_region},
    )
