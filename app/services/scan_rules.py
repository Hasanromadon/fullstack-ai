"""Deteksi garis tabel pada gambar hasil scan (OpenCV morfologi).

Garis vertikal menentukan batas kolom; garis horizontal menentukan rentang sel yang digabung
(label yang berada di tengah rentang diisikan ke semua baris dalam rentang itu)."""
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class RuleMap:
    verticals: List[Tuple[float, float, float]] = field(default_factory=list)  # (x, y_top, y_bottom)
    horizontal_mask: Optional[object] = None  # ndarray uint8, 255 pada piksel garis horizontal
    image_gray: Optional[object] = None       # ndarray uint8 grayscale gambar asli untuk deteksi simbol spasial

    def has_horizontal_rule(self, y0: float, y1: float, xa: float, xb: float, coverage: float = 0.6) -> bool:
        """Ada garis horizontal di pita y0..y1 yang menutupi >= coverage lebar xa..xb."""
        mask = self.horizontal_mask
        if mask is None:
            return False
        h, w = mask.shape
        y0, y1 = max(0, int(y0)), min(h, int(y1) + 1)
        xa, xb = max(0, int(xa) + 2), min(w, int(xb) - 2)
        if y1 <= y0 or xb <= xa:
            return False
        band = mask[y0:y1, xa:xb] > 0
        return bool(band.any(axis=0).mean() >= coverage)

    def horizontal_rule_ys(self, xa: float, xb: float, coverage: float = 0.6) -> List[float]:
        """Posisi-y garis horizontal yang menutupi >= coverage lebar xa..xb."""
        import numpy as np

        mask = self.horizontal_mask
        if mask is None:
            return []
        h, w = mask.shape
        xa, xb = max(0, int(xa) + 2), min(w, int(xb) - 2)
        if xb <= xa:
            return []
        fraction = (mask[:, xa:xb] > 0).mean(axis=1)
        rows = np.where(fraction >= coverage)[0]
        return [(a + b) / 2.0 for a, b in _group_positions(rows.tolist(), gap=4)]

    def vertical_boundaries(self, y_top: float, y_bottom: float, min_overlap: float = 0.7) -> List[float]:
        """Posisi-x garis vertikal yang membentang >= min_overlap dari tinggi blok tabel."""
        height = max(y_bottom - y_top, 1.0)
        xs = [
            x for x, a, b in self.verticals
            if (min(b, y_bottom) - max(a, y_top)) / height >= min_overlap
        ]
        return sorted(xs)


def _group_positions(positions, gap: int = 3) -> List[Tuple[int, int]]:
    groups: List[Tuple[int, int]] = []
    for p in positions:
        if groups and p - groups[-1][1] <= gap:
            groups[-1] = (groups[-1][0], p)
        else:
            groups.append((p, p))
    return groups


def detect_rules(image_rgb) -> RuleMap:
    """image_rgb: ndarray HxWx3 (uint8). Mengembalikan RuleMap kosong bila tidak ada garis."""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(np.asarray(image_rgb), cv2.COLOR_RGB2GRAY)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    h, w = bw.shape

    h_len = max(40, w // 25)
    v_len = max(40, h // 40)
    horizontal = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1)))
    vertical = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len)))

    verticals: List[Tuple[float, float, float]] = []
    col_has_ink = np.where(vertical.any(axis=0))[0]
    for a, b in _group_positions(col_has_ink):
        strip = vertical[:, a:b + 1].any(axis=1)
        ys = np.where(strip)[0]
        if len(ys):
            verticals.append(((a + b) / 2.0, float(ys.min()), float(ys.max())))

    return RuleMap(verticals=verticals, horizontal_mask=horizontal, image_gray=gray)
