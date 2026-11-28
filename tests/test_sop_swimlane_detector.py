"""Pengujian unit detektor simbol visual flowchart/swimlane (sop_swimlane_detector.py)."""

import pytest
import numpy as np
import cv2

from app.services.sop_swimlane_detector import detect_cell_symbol


def test_empty_cell_returns_none():
    """Memastikan sel putih polos tidak terdeteksi simbol apapun."""
    cell = np.ones((50, 100), dtype=np.uint8) * 255
    assert detect_cell_symbol(cell) is None


def test_process_box_detected_as_active():
    """Memastikan gambar kotak proses terdeteksi sebagai [Aktif]."""
    cell = np.ones((60, 120), dtype=np.uint8) * 255
    # Gambar kotak persegi panjang di tengah sel
    cv2.rectangle(cell, (30, 15), (90, 45), color=0, thickness=2)

    result = detect_cell_symbol(cell)
    assert result == "[Aktif]"


def test_decision_diamond_detected_as_decision():
    """Memastikan gambar belah ketupat keputusan terdeteksi sebagai [Persetujuan/Keputusan]."""
    cell = np.ones((80, 100), dtype=np.uint8) * 255
    # Gambar belah ketupat (diamond)
    pts = np.array([[50, 15], [85, 40], [50, 65], [15, 40]], np.int32)
    cv2.polylines(cell, [pts], isClosed=True, color=0, thickness=2)

    result = detect_cell_symbol(cell)
    assert result == "[Persetujuan/Keputusan]"


def test_tiny_cell_returns_none():
    """Memastikan potongan sel yang terlalu kecil diabaikan tanpa error."""
    tiny = np.ones((5, 5), dtype=np.uint8) * 255
    assert detect_cell_symbol(tiny) is None
