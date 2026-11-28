"""Ekstraksi dokumen HTML ke teks bersih, catatan tabel 2D grid, dan konteks semantik gambar."""

import base64
import html
import re
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple
from app.services.table_records import _Carry, rows_to_records
from app.services.extractors.common import ExtractedPart


def _build_html_table_grid(table_rows: List[List[Tuple[int, int, str]]]) -> List[List[Optional[str]]]:
    """Mengonversi baris sel HTML (colspan, rowspan, text) menjadi grid 2D yang utuh.

    Meniru layout engine browser untuk menangani sel gabungan rowspan dan colspan secara dinamis,
    sehingga baris di bawah rowspan menerima None (diisi oleh forward-fill _Carry).
    """
    grid: List[List[Optional[str]]] = []
    active_rowspans: Dict[int, int] = {}

    for row_cells in table_rows:
        current_row: List[Optional[str]] = []
        col_idx = 0

        def advance_col():
            nonlocal col_idx
            while col_idx in active_rowspans and active_rowspans[col_idx] > 0:
                current_row.append(None)
                active_rowspans[col_idx] -= 1
                if active_rowspans[col_idx] == 0:
                    del active_rowspans[col_idx]
                col_idx += 1

        advance_col()

        for colspan, rowspan, cell_text in row_cells:
            advance_col()
            current_row.append(cell_text)
            if rowspan > 1:
                active_rowspans[col_idx] = rowspan - 1
            col_idx += 1

            for _ in range(colspan - 1):
                advance_col()
                current_row.append("")
                if rowspan > 1:
                    active_rowspans[col_idx] = rowspan - 1
                col_idx += 1

        advance_col()
        if any(c is not None and c != "" for c in current_row):
            grid.append(current_row)

    return grid


class HTMLDocumentExtractor(HTMLParser):
    """Parser HTML menggunakan pustaka standar untuk mengekstrak teks bersih, tabel, dan gambar."""

    def __init__(self):
        super().__init__()
        self.lines: List[str] = []
        self.cur_line: List[str] = []
        self.in_head = False
        self.in_title = False
        self.title_text = ""
        self.skip_stack: List[str] = []
        self.in_table = False
        self.cur_table_rows: List[List[Tuple[int, int, str]]] = []
        self.cur_row: List[Tuple[int, int, str]] = []
        self.cur_cell: List[str] = []
        self.cur_cell_colspan = 1
        self.cur_cell_rowspan = 1
        self.table_count = 0

    def _flush_line(self):
        if self.cur_line:
            raw_text = "".join(self.cur_line)
            text = re.sub(r"[\s\xa0]+", " ", raw_text).strip()
            if text:
                self.lines.append(text)
            self.cur_line = []

    def handle_starttag(self, tag: str, attrs: list):
        tag = tag.lower()
        attr_dict = dict(attrs)

        if tag in ("script", "style", "noscript"):
            self.skip_stack.append(tag)
            return

        if self.skip_stack:
            return

        if tag == "head":
            self.in_head = True
            return

        if self.in_head:
            if tag == "title":
                self.in_title = True
            return

        if tag == "table":
            self._flush_line()
            self.in_table = True
            self.cur_table_rows = []
            return

        if self.in_table:
            if tag == "tr":
                self.cur_row = []
            elif tag in ("td", "th"):
                self.cur_cell = []
                try:
                    self.cur_cell_colspan = max(1, int(attr_dict.get("colspan", 1)))
                except ValueError:
                    self.cur_cell_colspan = 1
                try:
                    self.cur_cell_rowspan = max(1, int(attr_dict.get("rowspan", 1)))
                except ValueError:
                    self.cur_cell_rowspan = 1
            return

        if tag == "img":
            self._flush_line()
            alt = attr_dict.get("alt", "").strip()
            title = attr_dict.get("title", "").strip()
            desc = alt or title
            if desc:
                self.lines.append(f"[Gambar: {desc}]")
            else:
                src = attr_dict.get("src", "").strip()
                if src.startswith("data:image/") and ";base64," in src:
                    try:
                        b64_data = src.split(";base64,")[1]
                        raw_bytes = base64.b64decode(b64_data)
                        if len(raw_bytes) >= 2048:
                            from app.services.extractors.image_cascade import ocr_embedded_image
                            ocr_txt = ocr_embedded_image(raw_bytes)
                            if ocr_txt:
                                self.lines.append(f"[Teks dari Diagram/Gambar: {ocr_txt}]")
                    except Exception:
                        pass
            return

        if tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "header", "footer", "hr"):
            self._flush_line()
        elif tag == "br":
            self._flush_line()
        elif tag == "li":
            self._flush_line()
            self.cur_line.append("- ")

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if self.skip_stack and self.skip_stack[-1] == tag:
            self.skip_stack.pop()
            return

        if self.skip_stack:
            return

        if tag == "head":
            self.in_head = False
            return

        if self.in_head:
            if tag == "title":
                self.in_title = False
            return

        if tag == "table":
            self.in_table = False
            if self.cur_table_rows:
                grid = _build_html_table_grid(self.cur_table_rows)
                records = rows_to_records(grid, _Carry())
                if records:
                    self.table_count += 1
                    self.lines.extend(records)
            self.cur_table_rows = []
            return

        if self.in_table:
            if tag in ("td", "th"):
                cell_text = html.unescape("".join(self.cur_cell))
                cell_text = re.sub(r"[\s\xa0]+", " ", cell_text).strip()
                self.cur_row.append((self.cur_cell_colspan, self.cur_cell_rowspan, cell_text))
                self.cur_cell = []
            elif tag == "tr":
                if any(c[2] for c in self.cur_row if c):
                    self.cur_table_rows.append(self.cur_row)
                self.cur_row = []
            return

        if tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "header", "footer"):
            self._flush_line()
        elif tag == "li":
            self._flush_line()

    def handle_data(self, data: str):
        if self.skip_stack:
            return
        if self.in_head:
            if self.in_title:
                self.title_text += data
            return

        unescaped = html.unescape(data)
        if self.in_table:
            self.cur_cell.append(unescaped)
        else:
            self.cur_line.append(unescaped)

    def close(self):
        super().close()
        self._flush_line()
        if self.title_text.strip():
            unescaped_title = html.unescape(self.title_text.strip())
            unescaped_title = re.sub(r"[\s\xa0]+", " ", unescaped_title).strip()
            if unescaped_title:
                self.lines.insert(0, unescaped_title)


def _decode_html(data: bytes) -> str:
    """Mendekode byte HTML dengan deteksi charset di meta, fallback UTF-8 lalu Latin-1."""
    sample = data[:4096].decode("ascii", errors="ignore")
    m = re.search(r'<meta[^>]+charset=["\']?([a-zA-Z0-9_\-]+)', sample, re.IGNORECASE)
    if not m:
        m = re.search(r'content=["\'][^"\']*charset=([a-zA-Z0-9_\-]+)', sample, re.IGNORECASE)
    if m:
        encoding = m.group(1).strip().lower()
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            pass

    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")


def extract_html(data: bytes) -> List[ExtractedPart]:
    """Ekstraksi teks bersih, catatan tabel, dan gambar dari berkas HTML."""
    if not data or not data.strip():
        return []

    try:
        html_str = _decode_html(data)
    except Exception as exc:
        raise ValueError(f"Gagal mendekode berkas HTML: {exc}") from exc

    parser = HTMLDocumentExtractor()
    try:
        parser.feed(html_str)
        parser.close()
    except Exception as exc:
        raise ValueError(f"Gagal memparsing struktur dokumen HTML: {exc}") from exc

    content = "\n".join(parser.lines).strip()
    if not content:
        return []

    return [ExtractedPart(
        text=content,
        label="Dokumen",
        table_count=parser.table_count,
        truncated=False,
    )]
