"""Layout-aware reading-order sorting for single- and two-column PDF pages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class TextBlock:
    """A text block extracted from a PDF page with bounding-box coordinates."""

    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def x_center(self) -> float:
        return (self.x0 + self.x1) / 2.0


def _line_sort_key(block: TextBlock, y_tolerance: float = 5.0) -> tuple[int, float]:
    """Sort top-to-bottom (with small vertical tolerance), then left-to-right."""
    return (round(block.y0 / y_tolerance), block.x0)


def _find_column_split(blocks: Sequence[TextBlock], page_width: float) -> float:
    """Locate the vertical gutter between two columns in [0.22 * W, 0.78 * W]."""
    if page_width <= 0 or not blocks:
        return page_width * 0.5

    lo = page_width * 0.22
    hi = page_width * 0.78
    center = page_width * 0.5
    steps = 56  # ~1% page-width resolution
    best_x = center
    best_score: tuple[int, float] | None = None

    for i in range(steps + 1):
        cand = lo + (hi - lo) * (i / steps)
        # Count blocks crossing this candidate vertical line with a tiny margin
        crossings = sum(1 for b in blocks if b.x0 + 2.0 < cand < b.x1 - 2.0)
        left_count = sum(1 for b in blocks if b.x_center < cand)
        right_count = sum(1 for b in blocks if b.x_center >= cand)
        if left_count == 0 or right_count == 0:
            continue
        # Prefer fewest crossings, tie-break by closeness to page center
        score = (crossings, abs(cand - center))
        if best_score is None or score < best_score:
            best_score = score
            best_x = cand

    return best_x


def _is_spanning(block: TextBlock, page_width: float) -> bool:
    """Return True if a block truly spans across the full page width (e.g. header/footer)."""
    if page_width <= 0:
        return False
    # Asymmetric 2-col resumes often have a 25-32% sidebar and a 62-68% main column.
    # Require >= 72% width so main-column paragraphs are never misclassified as spanning.
    return block.width >= 0.72 * page_width


def sort_blocks_reading_order(
    blocks: Sequence[TextBlock],
    page_width: float,
) -> list[TextBlock]:
    """Order PDF text blocks for natural reading across 1-column and 2-column layouts.

    For two-column pages:
      top spanning blocks -> full left column -> full right column -> bottom spanning blocks.
    """
    cleaned = [b for b in blocks if b.text and b.text.strip()]
    if not cleaned:
        return []
    if len(cleaned) <= 2 or page_width <= 0:
        return sorted(cleaned, key=_line_sort_key)

    spanning = [b for b in cleaned if _is_spanning(b, page_width)]
    body = [b for b in cleaned if not _is_spanning(b, page_width)]

    if len(body) < 4:
        return sorted(cleaned, key=_line_sort_key)

    split_x = _find_column_split(body, page_width)

    left: list[TextBlock] = []
    right: list[TextBlock] = []
    extra_spanning: list[TextBlock] = []

    for b in body:
        # If a narrow-ish block still straddles split_x heavily, treat it as spanning
        if b.x0 + 6.0 < split_x < b.x1 - 6.0:
            extra_spanning.append(b)
        elif b.x_center < split_x:
            left.append(b)
        else:
            right.append(b)

    total_body_chars = sum(len(b.text.strip()) for b in left) + sum(
        len(b.text.strip()) for b in right
    )
    left_chars = sum(len(b.text.strip()) for b in left)
    right_chars = sum(len(b.text.strip()) for b in right)

    is_two_column = (
        len(left) >= 2
        and len(right) >= 2
        and total_body_chars > 0
        and left_chars >= 0.10 * total_body_chars
        and right_chars >= 0.10 * total_body_chars
    )

    if not is_two_column:
        return sorted(cleaned, key=_line_sort_key)

    all_spanning = spanning + extra_spanning
    col_top_y = min(b.y0 for b in left + right)
    col_bottom_y = max(b.y1 for b in left + right)

    top_spanning = [b for b in all_spanning if b.y0 <= col_top_y + 10.0]
    mid_spanning = [b for b in all_spanning if col_top_y + 10.0 < b.y0 < col_bottom_y - 10.0]
    bottom_spanning = [b for b in all_spanning if b.y0 >= col_bottom_y - 10.0]

    ordered: list[TextBlock] = []
    ordered.extend(sorted(top_spanning + mid_spanning, key=_line_sort_key))
    ordered.extend(sorted(left, key=_line_sort_key))
    ordered.extend(sorted(right, key=_line_sort_key))
    ordered.extend(sorted(bottom_spanning, key=_line_sort_key))
    return ordered


def extract_page_text_pymupdf(page: object) -> str:
    """Extract reading-order text from a PyMuPDF Page object."""
    raw_blocks = page.get_text("blocks")  # type: ignore[attr-defined]
    page_width = float(page.rect.width)  # type: ignore[attr-defined]

    blocks: list[TextBlock] = []
    for item in raw_blocks:
        # PyMuPDF block tuple: (x0, y0, x1, y1, text, block_no, block_type)
        if len(item) < 7 or item[6] != 0:
            continue
        text = (item[4] or "").strip()
        if not text:
            continue
        blocks.append(
            TextBlock(
                x0=float(item[0]),
                y0=float(item[1]),
                x1=float(item[2]),
                y1=float(item[3]),
                text=text,
            )
        )

    ordered = sort_blocks_reading_order(blocks, page_width)
    return "\n\n".join(b.text.strip() for b in ordered if b.text.strip())
