# ERD Dreamkeeper (12 tabel)

Salin blok di bawah ke https://mermaid.live untuk melihat diagramnya, lalu ekspor sebagai PNG untuk `database/erd.png`.

```mermaid
erDiagram
    pengguna ||--o| profil_tidur : "memiliki target"
    pengguna ||--o{ catatan_harian : "mencatat"
    kategori_aplikasi ||--o{ aplikasi : "mengelompokkan"
    catatan_harian ||--o{ penggunaan_aplikasi : "berisi"
    aplikasi ||--o{ penggunaan_aplikasi : "dipakai"
    catatan_harian ||--o| mood_harian : "punya mood"
    catatan_harian ||--o{ catatan_aktivitas : "berisi"
    aktivitas_offline ||--o{ catatan_aktivitas : "dilakukan"
    sumber_referensi ||--o{ tips : "menjadi dasar"

    pengguna { int id_pengguna PK  varchar email UK  enum role }
    profil_tidur { int id_profil PK  int id_pengguna UK  int target_durasi_tidur }
    kategori_aplikasi { int id_kategori PK  varchar nama_kategori UK }
    aplikasi { int id_aplikasi PK  int id_kategori FK  varchar nama_aplikasi UK }
    kategori_screen_time { int id_kategori_st PK  varchar nama_kategori  int batas_min_menit  int batas_max_menit }
    catatan_harian { int id_catatan PK  int id_pengguna FK  date tanggal  time jam_tidur  time jam_bangun  int durasi_tidur }
    penggunaan_aplikasi { int id_penggunaan PK  int id_catatan FK  int id_aplikasi FK  int durasi_menit }
    mood_harian { int id_mood PK  int id_catatan UK  int skor_mood  text catatan_mood }
    aktivitas_offline { int id_aktivitas PK  varchar nama_aktivitas UK  text deskripsi }
    catatan_aktivitas { int id_catatan PK,FK  int id_aktivitas PK,FK }
    sumber_referensi { int id_sumber PK  varchar judul_sumber  varchar doi  text url }
    tips { int id_tips PK  int id_sumber FK  varchar judul_tips  text deskripsi_tips }
```

## Catatan relasi
- **One-to-one:** `pengguna` ke `profil_tidur`, `catatan_harian` ke `mood_harian`.
- **One-to-many:** `pengguna` ke `catatan_harian`, `kategori_aplikasi` ke `aplikasi`, `catatan_harian` ke `penggunaan_aplikasi`, `sumber_referensi` ke `tips`.
- **Many-to-many:** `catatan_harian` dan `aktivitas_offline` lewat `catatan_aktivitas`.
- **Total screen time** tidak disimpan sebagai kolom. Dihitung dengan `SUM(durasi_menit)` dari `penggunaan_aplikasi`.
- **Durasi tidur** dihitung otomatis oleh kolom `durasi_tidur`, termasuk jika tidur melewati tengah malam.
