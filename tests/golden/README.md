# Golden set

- `questions.json` + `hr_handbook.md`, `api_platform.md`: korpus sintetis di repo (`tests/test_retrieval_golden.py`).
- `real_docs.json`: pertanyaan untuk PDF publik di folder `GOLDEN_REAL_DOCS_DIR` (`tests/test_retrieval_real_docs.py`).
- `water_sector_docs.json`: 18 pertanyaan terjawab + 4 di luar domain untuk 8 PDF sektor air limbah (SNI 2398:2017 tangki septik,
  juknis/pedoman penilaian kinerja UPTD dan BUMD, SOP UPTD PALD, paparan SOP Gresik-Lumajang). PDF tidak disimpan di repo;
  pakai dengan `scripts/calibrate_gate.py <folder_pdf> tests/golden/water_sector_docs.json --top-k 3`.
