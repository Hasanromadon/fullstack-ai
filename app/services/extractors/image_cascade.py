"""Cost-Ordered Cascade Filter untuk gambar tersemat di dokumen Office (PPTX, DOCX, HTML).

Menerapkan standar industri (Unstructured/Docling):
1. Heuristik Ukuran: Mengabaikan ikon, bullet, dan garis dekorasi (< 2 KB).
2. Hash Deduplication: Mendeteksi logo, kop surat, dan watermark yang berulang di >= 2 slide/bagian.
3. Selective OCR: Menjalankan RapidOCR hanya pada diagram/infografis unik atau slide minim teks.
"""

import hashlib
import logging
from typing import Dict, List, Optional, Set

from app.core.config import settings

logger = logging.getLogger(__name__)

# Ambang batas ukuran minimal gambar untuk diproses OCR (2 KB untuk menyaring ikon/spacer)
MIN_IMAGE_BYTES: int = 2048

# Ambang batas frekuensi kemunculan gambar identik untuk diklasifikasikan sebagai logo/watermark
BOILERPLATE_IMAGE_THRESHOLD: int = 2


def compute_image_hash(image_bytes: bytes) -> str:
    """Menghitung sidik jari SHA-256 dari data biner gambar."""
    return hashlib.sha256(image_bytes).hexdigest()[:16]


def count_image_frequencies(images: List[bytes]) -> Dict[str, int]:
    """Menghitung frekuensi kemunculan setiap gambar dalam satu berkas dokumen."""
    counts: Dict[str, int] = {}
    for img_bytes in images:
        h = compute_image_hash(img_bytes)
        counts[h] = counts.get(h, 0) + 1
    return counts


def is_boilerplate_image(image_bytes: bytes, hash_counts: Dict[str, int]) -> bool:
    """Mengecek apakah gambar merupakan logo/watermark yang berulang di banyak bagian dokumen."""
    h = compute_image_hash(image_bytes)
    return hash_counts.get(h, 0) >= BOILERPLATE_IMAGE_THRESHOLD


def ocr_embedded_image(image_bytes: bytes) -> Optional[str]:
    """Menjalankan RapidOCR lokal pada berkas gambar tersemat jika OCR aktif."""
    if not settings.OCR_ENABLED:
        return None

    if len(image_bytes) < MIN_IMAGE_BYTES:
        return None

    try:
        from app.services.ocr_engine import ocr_image_bytes

        words, _ = ocr_image_bytes(image_bytes)
        if not words:
            return None

        # Filter kata dengan tingkat keyakinan (conf) yang memadai
        valid_words = [
            w.text for w in words
            if getattr(w, "conf", getattr(w, "confidence", 1.0)) >= settings.OCR_MIN_WORD_CONFIDENCE
        ]
        extracted_text = " ".join(valid_words).strip()
        if len(extracted_text) >= 5:
            return extracted_text
    except Exception as e:
        logger.debug(f"Pengecualian saat OCR gambar tersemat: {e}")

    return None


def extract_selective_image_text(
    images_on_part: List[bytes],
    global_hash_counts: Dict[str, int],
    text_length_on_part: int,
    force_ocr_threshold: int = 60,
) -> List[str]:
    """Menjalankan kaskade penyaringan cerdas pada kumpulan gambar dalam satu bagian dokumen (slide/halaman).

    Aturan Kaskade:
    1. Gambar < 2 KB langsung diabaikan (ikon / hiasan).
    2. Gambar yang berulang di >= 2 bagian dianggap logo/watermark dan diabaikan.
    3. Jika bagian dokumen minim teks (< 60 karakter) atau memiliki diagram unik, jalankan OCR.
    """
    image_texts: List[str] = []
    seen_hashes_on_part: Set[str] = set()

    is_sparse_text = text_length_on_part < force_ocr_threshold

    for img_bytes in images_on_part:
        if len(img_bytes) < MIN_IMAGE_BYTES:
            continue

        h = compute_image_hash(img_bytes)
        if h in seen_hashes_on_part:
            continue
        seen_hashes_on_part.add(h)

        # Abaikan jika ini logo/watermark yang berulang di seluruh dokumen
        if is_boilerplate_image(img_bytes, global_hash_counts):
            continue

        # Jika bagian dokumen minim teks atau gambar unik berukuran substansial, jalankan OCR
        if is_sparse_text or len(img_bytes) >= 20 * 1024:
            txt = ocr_embedded_image(img_bytes)
            if txt:
                image_texts.append(f"[Teks dari Diagram/Gambar: {txt}]")

    return image_texts
