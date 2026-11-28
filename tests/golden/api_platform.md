# Dokumentasi Platform API Pembayaran

## Autentikasi

### Kunci API
Setiap permintaan wajib menyertakan header X-API-Key. Kunci sandbox berawalan sk_test dan kunci produksi berawalan sk_live. Kunci yang bocor harus segera dicabut melalui dasbor dan akan diganti dalam 5 menit.

### Token Akses
Token akses berlaku selama 60 menit. Gunakan endpoint refresh sebelum token kedaluwarsa. Token refresh berlaku 30 hari dan hanya dapat dipakai satu kali.

## Batas Laju dan Kuota

### Batas Permintaan
Batas laju standar adalah 100 permintaan per menit per kunci API. Melebihi batas menghasilkan respons HTTP 429 dengan header Retry-After yang berisi jumlah detik tunggu.

### Penanganan Kegagalan
Klien harus melakukan retry dengan exponential backoff, maksimal 5 percobaan, mulai dari jeda 1 detik. Permintaan pembayaran wajib menyertakan header Idempotency-Key agar retry tidak membuat transaksi ganda.

## Webhook

### Pengiriman Webhook
Webhook dikirim dengan metode POST dan ditandatangani menggunakan HMAC SHA-256 pada header X-Signature. Endpoint penerima wajib membalas HTTP 200 dalam 10 detik, jika tidak webhook dicoba ulang hingga 8 kali selama 24 jam.

### Jenis Peristiwa
Peristiwa yang tersedia adalah payment.succeeded, payment.failed, refund.created, dan payout.paid. Setiap peristiwa memuat ID unik yang dapat dipakai untuk deduplikasi.

## Biaya

### Biaya Transaksi
Biaya kartu kredit adalah 2,9 persen ditambah Rp 2.000 per transaksi berhasil. Transfer bank virtual account dikenakan biaya flat Rp 4.000. Transaksi gagal tidak dikenakan biaya.

### Pencairan Dana
Dana dicairkan otomatis pada hari kerja berikutnya (T+1) ke rekening terdaftar. Pencairan minimum adalah Rp 50.000, saldo di bawah itu dibawa ke hari berikutnya.
