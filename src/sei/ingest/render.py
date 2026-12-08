"""Page and region images for the vision-capable steps (parser-agreement guard, skeptic pass; plan S5)."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from sei.llm.client import LLMImage
from sei.models import BBox


def render_region(pdf: Path, page: int, out: Path, bbox: BBox | None = None, dpi: int = 150, pad: float = 6.0
                  ) -> LLMImage:
    """PNG of one page (1-indexed) or of a region of it, written to `out`. Raises ValueError for a bad page."""
    with pymupdf.open(pdf) as doc:
        if not 1 <= page <= doc.page_count:
            raise ValueError(f"page {page} outside 1..{doc.page_count}")
        p = doc[page - 1]
        clip = None
        if bbox is not None and bbox.page == page:
            clip = pymupdf.Rect(bbox.x0 - pad, bbox.y0 - pad, bbox.x1 + pad, bbox.y1 + pad) & p.rect
        out.parent.mkdir(parents=True, exist_ok=True)
        p.get_pixmap(dpi=dpi, clip=clip).save(out)
    return LLMImage.from_file(out)
