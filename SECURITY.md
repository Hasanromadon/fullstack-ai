# Kebijakan keamanan

## Melaporkan kerentanan

Jangan membuka issue publik untuk kerentanan. Gunakan fitur **Report a vulnerability** di tab *Security* repositori
(GitHub Private Vulnerability Reporting). Sertakan langkah untuk mereproduksi, versi atau komit yang terdampak, dan
dampaknya. Laporan ditanggapi secepat yang memungkinkan; ini proyek yang dipelihara oleh satu orang, jadi belum ada
jaminan waktu.

## Cakupan

Yang relevan: bypass autentikasi atau isolasi tenant, kebocoran data lintas tenant, prompt injection yang menembus
guardrail, path traversal, dan eksekusi kode lewat berkas yang diunggah.

## Yang perlu diketahui pengguna

- Tanpa `API_KEY` atau `API_KEYS`, API terbuka. Itu hanya untuk pengembangan lokal.
- Jangan membuka layanan ke internet tanpa reverse proxy, TLS, dan kunci API yang kuat.
- Dengan `LLM_PROVIDER=openai_compatible`, potongan dokumen dikirim ke penyedia tersebut.
- Guardrail dan isolasi tenant belum ditinjau oleh pihak independen.
