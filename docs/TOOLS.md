# Tools harian Ruang

Semua 18 tools personal berjalan lokal. Huawei workspace opsional menyediakan generator LLD dan kerangka KPI Reporting Studio. Catatan, tugas, snippet, preferensi, favorit, dan nama aksi penggunaan disimpan oleh Django. Perbandingan teks, CSV/JSON, checksum, gambar, dan hasil generator browser tetap di browser. PDF dan LLD diproses backend lokal. Capture Studio serta PDF ke Gambar menyimpan berkas di `data/outputs/`.

| Tool               | Kegunaan                            | Batas dan perilaku                                                                                                           |
| ------------------ | ----------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| JSON formatter     | Validasi, format, minify            | Input UI 500.000 karakter; kedalaman 100. Angka besar, desimal, escape, dan urutan key dipertahankan.                        |
| Ubah teks          | Kapitalisasi, slug, spasi, hitungan | 200.000 karakter; mendukung huruf Unicode.                                                                                   |
| Base64             | Encode/decode teks UTF-8            | 200.000 karakter; decode menolak data yang bukan UTF-8 valid.                                                                |
| Password generator | Kata sandi acak                     | 12–64 karakter; random kriptografis dengan rejection sampling. Tidak disimpan.                                               |
| Timer fokus        | Fokus dan jeda                      | Deadline disimpan di browser; perpindahan tool/refresh tetap menghitung. Penyelesaian dicatat saat panel dibuka kembali.     |
| Catatan cepat      | Catatan bebas                       | 100.000 karakter; autosave ke SQLite, draf gagal kirim dipertahankan di browser.                                             |
| Tugas harian       | Prioritas dan tenggat               | Maksimal 1.000 tugas; judul 180 karakter, detail 4.000 karakter. Filter tanggal memakai Asia/Makassar.                       |
| Pustaka snippet    | Template atau teks siap pakai       | Maksimal 500 snippet; judul 120, kategori 40, isi 20.000 karakter. Teks tidak dieksekusi.                                    |
| CSV & JSON         | Konversi tabel/data                 | Mendukung koma, titik koma, tab, kutipan, dan sel multiline. Nilai CSV dipertahankan sebagai teks agar nol depan tetap utuh. |
| Bandingkan teks    | Dua editor dengan diff langsung     | Berkas maksimal 4 MB dan 2 juta karakter per editor; UTF-8 atau UTF-16 dengan BOM.                                            |
| Tanggal & waktu    | Epoch, ISO, zona waktu, interval    | Unit epoch dipilih eksplisit. ISO memerlukan offset. Hari kerja menghitung Senin–Jumat tanpa kalender hari libur.            |
| URL toolkit        | Encode/decode dan query             | Pemeriksa menerima URL HTTP/HTTPS. Parameter berulang tetap terlihat. Tidak membuka tautan secara otomatis.                  |
| UUID generator     | Identitas UUID v4                   | 1–100 ID per proses, menggunakan crypto.randomUUID browser.                                                                  |
| Checksum berkas    | SHA-256 dan pencocokan              | Maksimal 50 MB; berkas tidak diunggah ke server.                                                                             |
| Olah gambar        | Resize, format, anotasi, blur        | JPG/PNG/WebP maksimal 20 MB/40 MP; hasil maksimal 20 MP dan sisi 8.192 piksel; maksimal 100 anotasi.                          |
| PDF ke Word        | PDF ke DOCX editable + OCR          | Maksimal 25 MB/100 halaman, satu pekerjaan aktif, batas proses 5 menit. PDF bersandi ditolak.                               |
| PDF ke Gambar      | Gambar resolusi tinggi dan editor halaman | PDF 25 MB/100 halaman; 150/300/600 DPI, PNG/JPEG/WebP/TIFF, 40 MP dan sisi 8.192 px per halaman. Tambah/hapus/susun/edit, undo/redo, ekspor satuan/ZIP. |
| Capture Studio     | Screenshot ke DOCX                 | Windows, sesi manual. Maksimal 200 screenshot per sesi, 40 MP per gambar/256 MB PNG total.                                |
| LLD Script Builder | XLSX ke dua script initial UPF | Huawei workspace opsional; maksimal 10 MB, dua sheet sesuai template. Nama interface manual, ekspor TXT/INI/ZIP, preview empat tahap dan kebutuhan baseline/cleanup yang belum lengkap. |
| TDF dari LLD | LLD XLSX ke TDF UPF | Isi Local NE, Location, dan Local Operator atau pakai nilai bawaan. Ekspor XLSX dengan sheet IP Pool kosong bernama sesuai Local NE. |
| Initial Config dari LLD | LLD XLSX ke konfigurasi awal UPF | Atur hostname dan pilihan interface, tinjau MML, lalu unduh sebagai TXT, INI, CONF, atau CFG. |
| Batch Ping | NGPING S1U/GN dan ping Windows OM | Unduh XLSX S1U/GN, atau salin skrip OM dan tinjau log untuk mengekspor hasil XLSX. |
| KPI Reporting Studio | Draft pipeline monitoring U2020 | Belum aktif; simpan draft sumber KPI, schedule, email/Telegram per profil, referensi secret, dan checklist integrasi. Tidak melakukan login, render grafik, menjadwalkan, atau mengirim pesan. |

## Batch Ping Huawei

Unggah TDF XLSX dan, untuk S1U, daftar IPv4 RAN dalam TXT, CSV, atau XLSX. Ukuran maksimal masing-masing berkas 10 MB. TXT menerima satu IP per baris. CSV atau XLSX menerima satu kolom IPv4 atau tabel dengan header seperti `IP RAN` dan kolom opsional `VPN` untuk menentukan VPN per tujuan.

- **S1U** memasangkan setiap IPv4 sumber di `Local Service IP` dengan setiap tujuan dari daftar RAN. Setiap perintah memakai dua paket.
- **GN** memasangkan setiap IPv4 sumber di `Local Service IP` dengan setiap `Destination IP` dari bagian Gn di sheet `TDF`.
- **OM** menampilkan satu perintah `ping <IPv4>` untuk setiap host unik dari CIDR dan setiap IP tunggal di `Local Service IP` pada bagian OM. CIDR `/30` dan prefix yang lebih pendek mengecualikan alamat network dan broadcast. CIDR `/31` mencakup dua alamat dan `/32` satu alamat. Entri berupa rentang awal–akhir dilewati. Isi satu IP tujuan manual untuk menguji alamat tertentu, atau biarkan kosong untuk memakai semua target TDF.

VPN bawaan S1U dan GN diambil dari `Datacom VRF Name` di kolom I sheet `TDF` untuk tiap layanan. Isi VPN manual jika diperlukan. S1U memakai VPN per tujuan jika daftar RAN menyediakannya. Isi satu IP sumber manual untuk membatasi ekspor ke IP tersebut.

Unduh XLSX terpisah untuk S1U dan GN. Masukkan `OK`, `NOK`, atau hasil ping seperti `0.00% packet loss` di kolom **Result**. Filter **Status** menampilkan OK untuk 0% loss dan NOK untuk loss di atas 0%. Persentase memakai jumlah hasil OK dan NOK sebagai penyebut. Sel kosong atau hasil yang belum dikenali dihitung sebagai Pending.

Untuk OM, salin skrip dari layar, jalankan sendiri di CMD atau PowerShell, lalu simpan dan unggah log terminal dalam format teks. TDF hanya diperlukan untuk membuat skrip. Pembaca log mengenali ringkasan ping Windows dan format Unix yang setara. Jika alamat yang sama muncul beberapa kali, hasil lengkap terakhir dipakai. Satu skrip atau log memuat hingga 10.000 IP dan ukuran log maksimal 10 MB.

Di web, gunakan filter IP atau status dan pilih 25, 50, atau 75 baris per halaman. Loss di bawah 100% berstatus `OK` dengan angka loss tetap terlihat. Loss 100% berstatus `NOK` dan bisa dicentang sebagai `NA` untuk IP yang belum terpakai. Centang atau kosongkan **NA halaman ini** untuk mengubah semua baris dengan loss 100% di halaman yang tampil. Ekspor XLSX memuat seluruh hasil log dan pilihan NA, termasuk baris yang tersembunyi oleh filter web. Persentase OK/NOK mengecualikan NA.

## Pencarian global

`Ctrl+K` atau tombol Cari global mencari alat dan isi data tersimpan. Minimal dua karakter dan maksimal 200 karakter. Pencarian mencakup quick note, judul/detail semua tugas (termasuk selesai), serta judul/isi/kategori snippet di kedua workspace. Maksimal 10 hasil tugas dan 10 snippet, ditambah quick note; perjelas query bila masih ada hasil lain. Hasil tugas/snippet membuka editor item yang sesuai langsung. Query dan cuplikan tidak disimpan sebagai aktivitas.

## Bandingkan teks

Kedua panel Monaco dapat diedit pada tampilan **Semua**. Tempel teks, gunakan **Buka**, atau jatuhkan satu berkas ke sisi tujuan; dua berkas sekaligus masuk ke kiri lalu kanan. Perbedaan diperbarui otomatis. Panah salin berada pada baris yang bersangkutan, dengan undo/redo untuk edit dan penyalinan. Filter **Berbeda**, **Sama**, dan **Berpindah** menampilkan hasil baca saja dengan nomor baris sumber; pilih **Edit** untuk kembali ke editor lengkap. Blok identik yang berbeda posisi ditandai dan dapat disamakan urutannya ke kiri/kanan tanpa membuat duplikat.

**Simpan**, **Simpan sebagai**, dan **Tutup** tersedia per sisi; perubahan yang belum disimpan mendapatkan pilihan simpan, jangan simpan, atau batal. Pada browser yang mendukung akses berkas langsung, simpan memperbarui berkas yang dibuka; browser lain menggunakan unduhan. Encoding UTF-8, UTF-8 BOM, serta UTF-16 LE/BE dengan BOM dipertahankan. Akhir baris seragam LF/CRLF/CR dipertahankan saat disimpan; akhir baris campuran menjadi LF. Format biner ditolak.

Sesi bernama menyimpan snapshot kedua panel dan pengaturan di IndexedDB browser, terpisah dari penyimpanan berkas. Draft kerja dipulihkan otomatis. Sesi/draft tidak masuk backup database Ruang; setelah dipulihkan, pilih lokasi kembali ketika pertama menyimpan berkas. Panduan dan batas deteksi perpindahan: [TEXT_COMPARE.md](TEXT_COMPARE.md).

## Konversi CSV

Header harus terisi dan unik; jumlah kolom tiap baris harus sesuai. File impor wajib UTF-8 valid. CSV ke JSON menghasilkan nilai teks; JSON ke CSV menerima array objek datar. Angka JSON tidak dibulatkan ketika dikonversi.

Proteksi formula spreadsheet aktif secara default ketika mengekspor CSV. Nilai yang berpotensi dibaca sebagai formula diberi awalan apostrof. Ini mengubah representasi sel dengan sengaja; opsi dapat dimatikan saat kebutuhan pertukaran data memerlukan nilai persis. Pratinjau dan helper UI menjelaskan pilihan ini.

## Gambar

Format sumber diperiksa dari header berkas dan dimensinya dibatasi sebelum decode. SVG tidak diterima. Ekspor melalui canvas menghapus metadata sumber dan menghasilkan gambar diam. JPEG mengisi area transparan dengan putih. Kualitas hanya berlaku pada JPEG/WebP; PNG tidak memakai pengaturan kualitas lossy. Ukuran berkas hasil tidak selalu lebih kecil.

Anotasi tersedia sebagai kotak, bulat/elips, panah, nomor, tulisan, dan area blur. Setelah menggambar, mode Pilih aktif otomatis. Seret objek untuk memindahkan, handle sudut untuk resize, dan handle putar untuk rotasi. Tahan Shift saat memutar untuk langkah 15°. Panel properti menyediakan ukuran, warna/garis, rotasi, serta skew horizontal/vertikal (maksimal ±45°); undo/redo dan hapus tersedia. Tulisan maksimal 1.000 karakter dan nomor 1–999. Anotasi mengikuti ukuran gambar saat resize dan digabung ke piksel saat ekspor. Proyek anotasi tidak disimpan otomatis; simpan gambar hasil sebelum menutup panel.

Di Olah Gambar, nomor memakai ukuran awal 27 × 27 px dan warna merah `#FF0000`. Perubahan properti berlaku pada anotasi berikutnya dari jenis yang sama sampai aplikasi dimuat ulang. Klik untuk memakai ukuran yang diatur, atau seret saat menggambar kotak, bulat, panah, atau blur untuk menentukan ukuran langsung. Pilih **Simpan sebagai default** pada anotasi terpilih untuk menyimpan pengaturannya di browser.

## PDF ke Gambar

Pilih 150, 300, atau 600 DPI sebelum impor. Render PDF dan ekspor berjalan di backend lokal, sedangkan editor memakai anotasi gambar yang sudah ada (kotak, bulat, panah, nomor, tulisan, blur, rotasi/skew anotasi). Output editor mempertahankan ukuran halaman asli hingga 40 MP dan menyediakan resize serta rotasi hasil 90°. Tambah PDF/gambar/halaman kosong, hapus dan geser halaman, serta undo/redo menentukan susunan ekspor. Hanya thumbnail kecil yang dimuat oleh galeri.

Unduh halaman terpilih atau semua halaman sebagai ZIP dalam urutan tampilan. Format PNG lossless, JPEG, WebP (lossy/lossless), dan TIFF tersedia; JPEG mengisi transparansi dengan putih. PNG/JPEG/TIFF mencatat DPI; WebP mengandalkan dimensi piksel. File hasil lokal disimpan di `data/outputs/pdf-images/` dan ikut backup. Susunan browser tidak disimpan otomatis. Batas dan cara kerja ada di [PDF_IMAGES.md](PDF_IMAGES.md).

## PDF ke Word

Unggah PDF untuk menghasilkan DOCX dengan teks yang dapat diedit. Engine lokal mencoba memulihkan paragraf, tabel, kolom, serta gambar. Layout tidak dapat dijamin sama persis: periksa font, tabel, header/footer, dan pemisahan halaman setelah membuka hasil di Word.

OCR otomatis membaca halaman scan dengan Tesseract lokal, model `tessdata_best`, dan bahasa Indonesia/Inggris. Pilih bahasa sesuai dokumen; pilih **Baca ulang semua halaman** untuk PDF dengan lapisan teks yang rusak, atau **Tanpa OCR** untuk hanya memakai teks digital. Hasil scan disusun menjadi teks yang terlihat dan dapat diedit, bukan satu gambar halaman. Bentuk huruf asli tidak dipulihkan persis. Scan buram, tulisan tangan, formula, tabel kompleks, dan urutan baca dapat kurang akurat; periksa hasilnya. PDF kosong, rusak, bersandi, atau melewati batas ditolak dengan pesan status.

Pekerjaan berjalan di proses terpisah dengan tahap validasi, OCR bila diperlukan, konversi, dan verifikasi DOCX. Status dan jumlah halaman OCR dapat dipantau dari panel; satu konversi berjalan pada satu waktu dengan batas 5 menit. Pecah scan besar jika melewati batas waktu. Berkas sumber, hasil, status, dan log disimpan di `data/outputs/pdf/<uuid>/`; tidak ada penghapusan otomatis saat ini.

## Capture Studio

### Screenshot ke DOCX

Mulai sesi secara manual, pilih **Ctrl+Shift+S** (default) atau **Ctrl+Alt+S**, lalu tunggu status aktif. Shortcut yang sedang digunakan aplikasi lain menghasilkan error; pilih alternatif atau hentikan pemakai shortcut tersebut. Tombol tangkap di panel juga tersedia saat sesi aktif.

Setiap tangkapan layar utama disimpan sebagai PNG dan ditambahkan ke satu DOCX landscape, satu gambar per halaman dengan nomor/waktu. Rasio gambar dipertahankan agar muat halaman. DOCX diganti secara atomik setelah setiap tangkapan berhasil; hasil sebelumnya tetap tersedia jika tangkapan berikutnya gagal. Tekanan shortcut berulang saat proses sibuk digabung agar tidak membentuk antrean tanpa batas.

Hentikan sesi setelah selesai, lalu unduh DOCX dari sesi saat ini atau riwayat. Data tersimpan di `data/outputs/captures/<uuid>/` (`frames/`, `report.docx`, dan status). Maksimal 200 screenshot, 40 MP per gambar dan total PNG 256 MB per sesi.

Sesi screenshot berlanjut sampai dihentikan atau backend berhenti. Tidak ada auto-start atau pemulihan sesi otomatis. Proses helper memantau umur backend agar berhenti setelah proses induk keluar. Capture Studio tidak menyediakan perekaman input. Pengujian otomatis memakai gambar buatan dan tidak mengambil layar pengguna.

## Data produktivitas

Simpan tugas/snippet menunggu respons API sebelum memperbarui daftar. Jika gagal, isian editor tetap ada agar dapat dicoba lagi. Penghapusan memakai konfirmasi. Draf otomatis hanya tersedia untuk Catatan Cepat; simpan isian editor tugas/snippet sebelum menutup panel.

Backup workspace menyertakan SQLite, secret, serta folder `data/files/` dan `data/outputs/` jika ada. Hentikan pekerjaan PDF dan sesi screenshot sebelum backup agar hasil tidak berubah saat disalin. Unduhan browser yang disimpan di luar folder tersebut tidak tercakup. Data dan backup tersimpan tanpa enkripsi aplikasi.
