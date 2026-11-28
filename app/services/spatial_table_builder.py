"""Algoritma spasial deteksi kolom, gutter, dan baris tabel tanpa garis."""

from typing import List, Optional, Tuple, Any
from app.services.numeric_normalizer import _is_numeric


def _column_ranges(cells: Any, n_rows: int, min_gutter: float) -> List[Tuple[float, float]]:
    """Kolom = rentang-x yang terisi sel pada cukup banyak baris."""
    if not cells:
        return []
    tolerance = int(0.03 * n_rows)
    points = sorted({c.x0 for c in cells} | {c.x1 for c in cells})
    occupied: List[List[float]] = []
    for a, b in zip(points, points[1:]):
        mid = (a + b) / 2
        coverage = sum(1 for c in cells if c.x0 <= mid <= c.x1)
        if coverage > tolerance:
            if occupied and a <= occupied[-1][1]:
                occupied[-1][1] = b
            else:
                occupied.append([a, b])
    merged: List[List[float]] = []
    for a, b in occupied:
        if merged and a - merged[-1][1] < min_gutter:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def _column_index(cell: Any, ranges: List[Tuple[float, float]]) -> int:
    best, best_overlap = 0, -1.0
    for i, (a, b) in enumerate(ranges):
        overlap = min(cell.x1, b) - max(cell.x0, a)
        if overlap > best_overlap:
            best, best_overlap = i, overlap
    return best


def _build_rows(
    line_words: List[List[Any]], ranges: List[Tuple[float, float]]
) -> Tuple[List[List[str]], List[Tuple[float, float]], List[List[Optional[Tuple[float, float]]]]]:
    from app.services.layout_tables import Cell

    rows: List[List[str]] = []
    spans: List[Tuple[float, float]] = []
    edges: List[List[Optional[Tuple[float, float]]]] = []
    for words in line_words:
        row = [""] * len(ranges)
        edge: List[Optional[Tuple[float, float]]] = [None] * len(ranges)
        for w in sorted(words, key=lambda w: w.x0):
            i = _column_index(Cell(w.text, w.x0, w.x1), ranges)
            row[i] = f"{row[i]} {w.text}".strip()
            edge[i] = (w.x0, w.x1) if edge[i] is None else (edge[i][0], max(edge[i][1], w.x1))
        top = min(w.top for w in words)
        bottom = max(w.bottom for w in words)
        filled = [i for i, v in enumerate(row) if v]
        is_continuation = (
            rows and not row[0] and filled and not any(_is_numeric(row[i]) for i in filled)
        )
        if is_continuation:
            for i in filled:
                rows[-1][i] = f"{rows[-1][i]} {row[i]}".strip()
                prev = edges[-1][i]
                edges[-1][i] = edge[i] if prev is None else (min(prev[0], edge[i][0]), max(prev[1], edge[i][1]))
            spans[-1] = (spans[-1][0], max(spans[-1][1], bottom))
        else:
            rows.append(row)
            spans.append((top, bottom))
            edges.append(edge)
    return rows, spans, edges


def _aligned_columns(rows, edges, tolerance: float) -> int:
    """Jumlah kolom yang tepinya sejajar antarbaris."""
    if not edges:
        return 0
    count = 0
    for c in range(len(edges[0])):
        cells = [(e[c], r[c]) for e, r in zip(edges, rows) if e[c] is not None]
        if len(cells) < 3:
            continue
        lefts = sorted(x[0] for x, _ in cells)
        rights = sorted(x[1] for x, _ in cells)
        left_med, right_med = lefts[len(lefts) // 2], rights[len(rights) // 2]
        left_ok = sum(abs(x - left_med) <= tolerance for x in lefts) / len(cells)
        right_ok = sum(abs(x - right_med) <= tolerance for x in rights) / len(cells)
        numeric = sum(_is_numeric(text) for _, text in cells) / len(cells) >= 0.6
        if left_ok >= 0.7 or (numeric and right_ok >= 0.7):
            count += 1
    return count


def _ranges_from_rules(rules, lines: List[Any], block_idx: List[int]) -> Optional[List[Tuple[float, float]]]:
    """Batas kolom dari garis vertikal gambar."""
    if rules is None:
        return None
    words = [w for k in block_idx for w in lines[k].words]
    top, bottom = min(w.top for w in words), max(w.bottom for w in words)
    xs = rules.vertical_boundaries(top, bottom)
    merged: List[float] = []
    for x in xs:
        if not merged or x - merged[-1] > 5:
            merged.append(x)
    if not 3 <= len(merged) <= 16:
        return None
    inside = sum(1 for w in words if merged[0] <= (w.x0 + w.x1) / 2 <= merged[-1])
    if inside / len(words) < 0.9:
        return None
    return [(merged[i], merged[i + 1]) for i in range(len(merged) - 1)]


def _fill_merged_groups(rows, spans, ranges, rules) -> None:
    """Kolom jarang (label sel gabungan) diisikan ke semua baris dalam rentang gabungannya."""
    n = len(rows)
    if rules is None or n < 3:
        return
    for c, (xa, xb) in enumerate(ranges):
        filled = [i for i in range(1, n) if rows[i][c]]
        if not filled or len(filled) > 0.5 * (n - 1) or any(_is_numeric(rows[i][c]) for i in filled):
            continue
        groups: List[List[int]] = [[1]]
        for i in range(1, n - 1):
            y_mid = (spans[i][1] + spans[i + 1][0]) / 2
            tol = max(3.0, 0.25 * (spans[i][1] - spans[i][0]))
            if rules.has_horizontal_rule(y_mid - tol, y_mid + tol, xa, xb):
                groups.append([i + 1])
            else:
                groups[-1].append(i + 1)
        for group in groups:
            parts: List[str] = []
            for i in group:
                if rows[i][c] and (not parts or parts[-1] != rows[i][c]):
                    parts.append(rows[i][c])
            if parts:
                label = " ".join(parts)
                for i in group:
                    rows[i][c] = label
