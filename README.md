# Dreamkeeper (Flask + PostgreSQL)

## Cara menjalankan
1. Buat database `dreamkeeper_db` di pgAdmin (atau biarkan aplikasi membuatnya lewat impor SQL).
2. Impor `database/dreamkeeper_pg.sql` lewat pgAdmin (Query Tool > buka file > Execute).
3. Install dependensi: `pip install -r requirements.txt`
4. Atur koneksi bila perlu (default: user postgres, password postgres, db dreamkeeper_db):
   DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
5. Jalankan: `py app.py` (Windows) atau `python app.py`, lalu buka http://127.0.0.1:5000

Admin: set `role = 'admin'` di tabel `pengguna` lewat pgAdmin untuk akun yang ingin dijadikan admin.
