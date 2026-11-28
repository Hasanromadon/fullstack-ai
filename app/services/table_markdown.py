"""Modul deteksi dan formatting tabel teks murni/Markdown."""

import re
from typing import List, Tuple


class TableExtractor:
    """Deteksi tabel dan pemformatan Markdown."""

    @staticmethod
    def detect_and_format_tables(text: str) -> Tuple[str, bool, int]:
        """Mendeteksi blok kolom tabel teks dan mengonversinya menjadi GitHub Flavored Markdown Table."""
        lines = text.split("\n")
        output_lines: List[str] = []
        table_buffer: List[List[str]] = []
        total_tables = 0

        def flush_table(buf: List[List[str]]) -> List[str]:
            nonlocal total_tables
            if len(buf) < 2:
                return [" ".join(row) for row in buf]

            max_cols = max(len(row) for row in buf)
            if max_cols < 2:
                return [" ".join(row) for row in buf]

            total_tables += 1
            md: List[str] = []
            # Header
            header = buf[0] + [""] * (max_cols - len(buf[0]))
            md.append("| " + " | ".join(header) + " |")
            md.append("| " + " | ".join([":---"] * max_cols) + " |")
            for row in buf[1:]:
                padded = row + [""] * (max_cols - len(row))
                md.append("| " + " | ".join(padded) + " |")
            return md

        for line in lines:
            stripped = line.strip()
            if not stripped:
                if table_buffer:
                    output_lines.extend(flush_table(table_buffer))
                    table_buffer = []
                output_lines.append("")
                continue

            # Deteksi kolom berdasarkan spasi lebar (>= 2 spasi) atau tab
            cols = [c.strip() for c in re.split(r'\s{2,}|\t', stripped) if c.strip()]
            if len(cols) >= 2:
                table_buffer.append(cols)
            else:
                if table_buffer:
                    output_lines.extend(flush_table(table_buffer))
                    table_buffer = []
                output_lines.append(stripped)

        if table_buffer:
            output_lines.extend(flush_table(table_buffer))

        formatted_text = "\n".join(output_lines)
        return formatted_text, total_tables > 0, total_tables
