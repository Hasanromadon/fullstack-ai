import re
import unicodedata
import base64
from typing import Tuple, Optional

class TextNormalizer:
    """Normalisasi teks sebelum analisis injeksi untuk mencegah teknik evasive obfuscation."""

    # Zero-width spaces, soft hyphens, dan invisible unicode chars
    ZERO_WIDTH_CHARS = re.compile(r"[\u200B-\u200D\uFEFF\u00AD\u2060\u200E\u200F]")

    # Base64 string detector (panjang >= 16 karakter berakhiran = atau padding valid)
    BASE64_PATTERN = re.compile(r"(?:[A-Za-z0-9+/]{4}){3,}(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=|[A-Za-z0-9+/]{4})")

    @classmethod
    def clean_text(cls, text: str) -> str:
        """Menghapus zero-width chars dan mengubah Unicode NFKC homoglyphs ke standard ASCII."""
        # 1. Hapus invisible characters
        cleaned = cls.ZERO_WIDTH_CHARS.sub("", text)
        # 2. Normalisasi Unicode (NFKC) untuk mengatasi full-width letters (e.g. ｉｇｎｏｒｅ -> ignore)
        cleaned = unicodedata.normalize("NFKC", cleaned)
        # 3. Collapse multiple whitespaces
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

    @classmethod
    def detect_base64_payload(cls, text: str) -> Tuple[bool, Optional[str]]:
        """Mendeteksi apakah teks mengandung enkoding Base64 yang menyembunyikan payload instruksi."""
        matches = cls.BASE64_PATTERN.findall(text)
        for candidate in matches:
            try:
                decoded_bytes = base64.b64decode(candidate, validate=True)
                decoded_str = decoded_bytes.decode("utf-8", errors="ignore").strip()
                # Jika hasil dekode berupa teks alfabet yang bermakna
                if len(decoded_str) >= 8 and any(c.isalpha() for c in decoded_str):
                    return True, decoded_str
            except Exception:
                continue
        return False, None
