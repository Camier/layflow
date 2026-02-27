"""Bounding box and geometric utilities for evidence layout."""

from __future__ import annotations

from typing import Tuple

BBox = Tuple[float, float, float, float]


def bbox_valid(b: BBox) -> bool:
    """Check if bbox has valid, non-zero coordinates.

    BBox format: (x0, y0, x1, y1) in normalized [0, 1] coordinates.
    """
    if not b or len(b) != 4:
        return False
    x0, y0, x1, y1 = b
    if x1 <= x0 or y1 <= y0:
        return False
    if x0 < 0 or y0 < 0 or x1 > 1 or y1 > 1:
        # Allow slight tolerance
        if x0 < -0.01 or y0 < -0.01 or x1 > 1.01 or y1 > 1.01:
            return False
    return True


def caption_match_cost_for_figure(*, image_bbox: BBox, caption_bbox: BBox) -> float:
    """Cost function for figure-caption pairing (prefers captions below).

    Lower cost = better match.
    """
    return _caption_match_cost(
        element_bbox=image_bbox,
        caption_bbox=caption_bbox,
        prefer_below=True,
    )


def caption_match_cost_for_table(*, table_bbox: BBox, caption_bbox: BBox) -> float:
    """Cost function for table-caption pairing (prefers captions above).

    Lower cost = better match.
    """
    return _caption_match_cost(
        element_bbox=table_bbox,
        caption_bbox=caption_bbox,
        prefer_below=False,
    )


def _caption_match_cost(
    *,
    element_bbox: BBox,
    caption_bbox: BBox,
    prefer_below: bool = True,
) -> float:
    """Compute cost for matching a caption to an element.

    Args:
        element_bbox: (x0, y0, x1, y1) of the figure/table
        caption_bbox: (x0, y0, x1, y1) of the caption
        prefer_below: If True, prefer captions below (figures); else above (tables)

    Returns:
        Cost value (lower = better match)
    """
    ex0, ey0, ex1, ey1 = element_bbox
    cx0, cy0, cx1, cy1 = caption_bbox

    # Element geometry
    ey1 = ey1  # bottom of element
    ey0 = ey0  # top of element

    # Caption geometry
    cy0 = cy0  # top of caption
    cy1 = cy1  # bottom of caption

    if prefer_below:
        # Caption below element: caption top should be near element bottom
        vertical_cost = abs(cy0 - ey1)
        above_bonus = 0.0
    else:
        # Caption above element: caption bottom should be near element top
        vertical_cost = abs(cy1 - ey0)
        above_bonus = 0.0

    # Horizontal overlap
    overlap = max(0.0, min(ex1, cx1) - max(ex0, cx0))
    elem_w = max(1e-6, ex1 - ex0)
    cap_w = max(1e-6, cx1 - cx0)
    overlap_ratio = overlap / max(elem_w, cap_w)
    horizontal_cost = (1.0 - overlap_ratio) * 0.25

    return float(vertical_cost + horizontal_cost + above_bonus)
