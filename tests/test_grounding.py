from app.services.rag.grounding import find_ungrounded_numbers

CTX = ["| 1 | Kota Bekasi | 5,999,443.00 | | |", "UMK Kabupaten Subang 3,737,482.00 tahun 2026"]


def test_grounded_number_with_different_format_passes():
    assert find_ungrounded_numbers("UMK Kota Bekasi adalah Rp 5.999.443,00 [DAFTAR-UMK.pdf, Hal. 1]", CTX) == []


def test_fabricated_number_is_flagged():
    assert find_ungrounded_numbers("UMK Jawa Barat Rp 43.000.000", CTX) == ["43000000"]


def test_calculation_answers_are_skipped():
    assert find_ungrounded_numbers("Selisihnya Rp 2.261.961 (5.999.443 - 3.737.482)", CTX) == []


def test_small_numbers_and_years_ignored():
    assert find_ungrounded_numbers("Hal. 12, berlaku 2026", ["tanpa angka"]) == []


from app.services.rag.grounding import find_mislabeled_numbers

UMK_CTX = ["| 80 | Kabupaten Mojokerto | 5,176,101.00 |  |  |\n| 81 | Kabupaten Malang | 3,802,862.00 |  |  |\n| 82 | Kota Malang | 3,736,101.00 |  |  |"]


def test_mislabeled_region_is_flagged():
    ans = "| 6 | Provinsi Jawa Tengah | Kabupaten Semarang | 3,802,862.00 |"
    assert find_mislabeled_numbers(ans, UMK_CTX) == ["3802862"]


def test_correct_region_label_passes():
    assert find_mislabeled_numbers("UMK Kabupaten Malang adalah Rp 3.802.862,00 [DAFTAR-UMK.pdf, Hal. 2]", UMK_CTX) == []


def test_adjacent_row_label_is_not_accepted():
    assert find_mislabeled_numbers("Kabupaten Mojokerto: Rp 3.802.862", UMK_CTX) == ["3802862"]


def test_sentence_initial_word_is_not_an_entity_label():
    ctx = ["gantian biaya rawat jalan, konsultasi dokter, kacamata, dan obat resep hingga maksimal Rp 5.000.000 per tahun per karyawan"]
    ans = "Fasilitas penggantian biaya kacamata hingga maksimal Rp 5.000.000 per tahun per karyawan."
    assert find_mislabeled_numbers(ans, ctx) == []


def test_filename_words_are_not_entity_labels():
    ctx = ["kacamata hingga maksimal Rp 5.000.000 per tahun"]
    ans = "Berdasarkan dokumen Buku_Pedoman_Karyawan_2026.pdf, penggantian kacamata maksimal Rp 5.000.000. [Buku_Pedoman_Karyawan_2026.pdf]"
    assert find_mislabeled_numbers(ans, ctx) == []


RECORDS = [
    "NO: 31; PROVINSI: BANTEN; KABUPATEN/KOTA: Kabupaten Serang; UMK 2026 (Rp): 5,178,521.19; KETERANGAN: KEPUTUSAN GUBERNUR BANTEN\n"
    "NO: 34; PROVINSI: BANTEN; KABUPATEN/KOTA: Kota Serang; UMK 2026 (Rp): 4,665,927.94; KETERANGAN: KEPUTUSAN GUBERNUR BANTEN",
]


def test_kabupaten_vs_kota_swap_is_flagged_with_full_phrase_matching():
    wrong = "UMK Kabupaten Serang tahun 2026 adalah Rp 4.665.927,94."
    assert find_mislabeled_numbers(wrong, RECORDS) == ["4665927"]


def test_full_phrase_matching_accepts_the_correct_region():
    assert find_mislabeled_numbers("UMK Kabupaten Serang tahun 2026 adalah Rp 5.178.521,19.", RECORDS) == []
    assert find_mislabeled_numbers("UMK Kota Serang tahun 2026 adalah Rp 4.665.927,94.", RECORDS) == []


WRAPPED = [
    "[03_Artikel.pdf | Halaman 4]\nTidak berhenti sampai disitu,   Bjorka   kemudian   membuka penawaran   atas 3,2 miliar data\n"
    "yang diklaim berasal dari aplikasi Peduli Lindungi di Breached Forums seharga USD100.000 atau\n"
    "setara  dengan  Rp1,55  miliar  dalam  bentuk  bitcoin."
]


def test_label_on_previous_wrapped_line_of_prose_is_accepted():
    ans = "Harga penawaran yang diajukan Bjorka adalah USD100.000 atau setara dengan Rp1,55 miliar dalam bentuk bitcoin."
    assert find_mislabeled_numbers(ans, WRAPPED) == []


def test_wrapped_prose_still_flags_an_invented_entity():
    ans = "Harga penawaran yang diajukan Gozali adalah USD100.000 atau setara dengan Rp1,55 miliar dalam bentuk bitcoin."
    assert find_mislabeled_numbers(ans, WRAPPED) == ["100000"]


def test_table_rows_never_borrow_a_label_from_the_previous_row():
    ctx = ["Kota Malang adalah salah satu wilayah yang tercatat\nKabupaten Mojokerto 5,176,101.00 per bulan tercatat"]
    assert find_mislabeled_numbers("Kota Malang: Rp 5.176.101", ctx) == ["5176101"]
