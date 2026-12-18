# E-Library Admin Dashboard

Proyek ini dibuat untuk memenuhi tugas Milestone 1 sampai Milestone 3 dalam pengembangan antarmuka sistem informasi perpustakaan digital.

## Struktur folder
- `docs/PERANCANGAN.md` berisi perencanaan menu, ER-D, serta wireframe dan link Figma/Stitch
- `pages/` berisi halaman dashboard, master, form, dan laporan
- `assets/` berisi style dan script JavaScript

## Cara menjalankan
Gunakan Python 3.10+ untuk menjalankan backend API dan server web:

```bash
python server.py
```

Buka `http://localhost:8000`. File database SQLite berisi data demo disertakan di `data/elibrary.sqlite3`; jika file dihapus, server akan membuat database dan mengisinya kembali saat dijalankan.
Jangan buka `index.html` langsung atau gunakan ekstensi Live Server: keduanya hanya menyajikan file statis dan tidak menjalankan endpoint API.

## Akses admin dan anggota
- Login admin demo: `admin@perpus.id` / `admin123`
- Login anggota demo: `nadia@perpus.id` / `anggota123`
- Akun anggota dummy lainnya (termasuk `anggota004@perpus.id` hingga `anggota050@perpus.id`) memakai password `anggota123`.
- Anggota dapat mendaftar dan masuk melalui tab **Daftar Anggota** dan **Login Anggota** di halaman login.
- Anggota yang masuk dapat mengajukan buku dari portal anggota. Admin dapat menyetujui atau menolak permintaan melalui menu **Permintaan & Peminjaman**.
- Data buku, anggota, akun, permintaan, dan peminjaman disimpan di SQLite dan dipakai bersama oleh semua browser yang tersambung ke server.
- Hapus file database `data/elibrary.sqlite3` ketika server berhenti untuk membuat ulang database dan data dummy pada startup berikutnya.

Backend ini untuk demonstrasi/tugas lokal. Sebelum dipublikasikan, tambahkan konfigurasi keamanan dan deployment yang sesuai untuk lingkungan produksi.

## Deployment Vercel dengan PostgreSQL

Backend lokal tetap menggunakan SQLite. Untuk deployment Vercel, API berjalan sebagai Python Function di `api/index.py` dan menggunakan PostgreSQL agar perubahan data tetap tersimpan antar-request.

1. Import repository ini sebagai proyek di Vercel.
2. Dari Vercel Marketplace, hubungkan database PostgreSQL seperti Neon. Pastikan environment variable koneksi tersedia sebagai `DATABASE_URL` atau `POSTGRES_URL` pada environment deployment.
3. Deploy ulang proyek. Saat API pertama kali dipanggil, schema akan dibuat dan data dari `data/elibrary.sqlite3` (termasuk akun demo) akan diimpor satu kali.
4. Login admin demo tetap `admin@perpus.id` / `admin123`.

Jangan menaruh URL database atau kredensial di repository. Jika file SQLite demo tidak terlacak di Git, tambahkan `data/elibrary.sqlite3` sebelum deploy. Database Vercel dan database lokal adalah dua penyimpanan terpisah; perubahan lokal tidak otomatis disalin ke PostgreSQL setelah impor awal.

## Data dummy
- **Buku:** 50 judul dengan stok dan kategori bervariasi.
- **Anggota:** 50 anggota, termasuk Nadia Putri, Bima Pratama, dan Siti Rahma.
- Nama anggota dummy menggunakan nama Indonesia yang umum; data ini bukan identitas orang tertentu.
- **Peminjaman:** 50 transaksi, mencakup transaksi aktif, terlambat, dan selesai.
- **Permintaan:** 50 permintaan dengan status menunggu, disetujui, dan ditolak.
- Seed mengisi tabel hingga setidaknya 50 baris saat server dimulai, tanpa menghapus data yang sudah ada.

Backend menyimpan data dalam tabel `users`, `members`, `books`, `loans`, `loan_requests`, dan `app_meta`. Password disimpan sebagai hash, bukan teks biasa.
