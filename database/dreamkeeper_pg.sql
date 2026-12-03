-- ============================================================
-- DREAMKEEPER - Database PostgreSQL (12 tabel)
-- Cara pakai di pgAdmin:
--   1. Buat database baru bernama dreamkeeper_db (klik kanan Databases > Create).
--   2. Klik kanan dreamkeeper_db > Query Tool, buka file ini, lalu jalankan (F5).
-- ============================================================

DROP TABLE IF EXISTS tips, sumber_referensi, catatan_aktivitas, aktivitas_offline,
  mood_harian, penggunaan_aplikasi, catatan_harian, kategori_screen_time,
  aplikasi, kategori_aplikasi, profil_tidur, pengguna CASCADE;

-- 1. Akun pengguna
CREATE TABLE pengguna (
    id_pengguna SERIAL PRIMARY KEY,
    nama        VARCHAR(100) NOT NULL,
    email       VARCHAR(150) NOT NULL UNIQUE,
    password    VARCHAR(255) NOT NULL,
    role        VARCHAR(10) NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2. Target tidur tiap pengguna (one-to-one)
CREATE TABLE profil_tidur (
    id_profil           SERIAL PRIMARY KEY,
    id_pengguna         INT NOT NULL UNIQUE REFERENCES pengguna(id_pengguna) ON DELETE CASCADE ON UPDATE CASCADE,
    target_durasi_tidur INT NOT NULL DEFAULT 450 CHECK (target_durasi_tidur BETWEEN 60 AND 720),  -- menit
    jam_tidur_ideal     TIME NULL,
    jam_bangun_ideal    TIME NULL,
    batas_screen_time   INT NOT NULL DEFAULT 300 CHECK (batas_screen_time BETWEEN 0 AND 1440)     -- menit
);

-- 3. Master kategori aplikasi
CREATE TABLE kategori_aplikasi (
    id_kategori   SERIAL PRIMARY KEY,
    nama_kategori VARCHAR(100) NOT NULL UNIQUE
);

-- 4. Master daftar aplikasi
CREATE TABLE aplikasi (
    id_aplikasi   SERIAL PRIMARY KEY,
    id_kategori   INT NOT NULL REFERENCES kategori_aplikasi(id_kategori) ON UPDATE CASCADE,
    nama_aplikasi VARCHAR(100) NOT NULL UNIQUE
);

-- 5. Master klasifikasi total screen time harian
CREATE TABLE kategori_screen_time (
    id_kategori_st  SERIAL PRIMARY KEY,
    nama_kategori   VARCHAR(50) NOT NULL UNIQUE,
    batas_min_menit INT NOT NULL,
    batas_max_menit INT NOT NULL,
    CHECK (batas_max_menit >= batas_min_menit)
);

-- 6. Catatan tidur harian (satu per pengguna per tanggal)
--    durasi_tidur dihitung otomatis, termasuk jika tidur melewati tengah malam
CREATE TABLE catatan_harian (
    id_catatan   SERIAL PRIMARY KEY,
    id_pengguna  INT NOT NULL REFERENCES pengguna(id_pengguna) ON DELETE CASCADE ON UPDATE CASCADE,
    tanggal      DATE NOT NULL,
    jam_tidur    TIME NULL,
    jam_bangun   TIME NULL,
    durasi_tidur INT GENERATED ALWAYS AS (
        CAST(
            (EXTRACT(EPOCH FROM jam_bangun) - EXTRACT(EPOCH FROM jam_tidur)
             + CASE WHEN jam_bangun < jam_tidur THEN 86400 ELSE 0 END) / 60
        AS INT)
    ) STORED,
    UNIQUE (id_pengguna, tanggal)
);

-- 7. Penggunaan aplikasi per hari (total screen time = SUM durasi_menit)
CREATE TABLE penggunaan_aplikasi (
    id_penggunaan SERIAL PRIMARY KEY,
    id_catatan    INT NOT NULL REFERENCES catatan_harian(id_catatan) ON DELETE CASCADE ON UPDATE CASCADE,
    id_aplikasi   INT NOT NULL REFERENCES aplikasi(id_aplikasi) ON UPDATE CASCADE,
    durasi_menit  INT NOT NULL CHECK (durasi_menit >= 0),
    UNIQUE (id_catatan, id_aplikasi)
);

-- 8. Mood harian (one-to-one dengan catatan_harian)
CREATE TABLE mood_harian (
    id_mood      SERIAL PRIMARY KEY,
    id_catatan   INT NOT NULL UNIQUE REFERENCES catatan_harian(id_catatan) ON DELETE CASCADE ON UPDATE CASCADE,
    skor_mood    INT NOT NULL CHECK (skor_mood BETWEEN 1 AND 5),
    catatan_mood TEXT NULL
);

-- 9. Master aktivitas di luar layar
CREATE TABLE aktivitas_offline (
    id_aktivitas   SERIAL PRIMARY KEY,
    nama_aktivitas VARCHAR(100) NOT NULL UNIQUE,
    deskripsi      TEXT NULL
);

-- 10. Aktivitas offline per hari (many-to-many)
CREATE TABLE catatan_aktivitas (
    id_catatan   INT NOT NULL REFERENCES catatan_harian(id_catatan) ON DELETE CASCADE ON UPDATE CASCADE,
    id_aktivitas INT NOT NULL REFERENCES aktivitas_offline(id_aktivitas) ON UPDATE CASCADE,
    PRIMARY KEY (id_catatan, id_aktivitas)
);

-- 11. Sumber referensi (jurnal dan sumber resmi)
CREATE TABLE sumber_referensi (
    id_sumber    SERIAL PRIMARY KEY,
    judul_sumber VARCHAR(255) NOT NULL,
    penulis      VARCHAR(255) NOT NULL,
    tahun        INT NOT NULL,
    doi          VARCHAR(255) NULL UNIQUE,
    url          TEXT NOT NULL
);

-- 12. Tips (setiap tips wajib terhubung ke satu sumber)
CREATE TABLE tips (
    id_tips        SERIAL PRIMARY KEY,
    id_sumber      INT NOT NULL REFERENCES sumber_referensi(id_sumber) ON DELETE RESTRICT ON UPDATE CASCADE,
    judul_tips     VARCHAR(150) NOT NULL,
    deskripsi_tips TEXT NOT NULL,
    kategori_tips  VARCHAR(100) NOT NULL
);

-- ============================================================
-- DATA MASTER AWAL
-- ============================================================

INSERT INTO kategori_aplikasi (nama_kategori) VALUES
    ('Social Media'), ('Entertainment'), ('Gaming'),
    ('Communication'), ('Education'), ('Productivity'), ('Others');

INSERT INTO aplikasi (id_kategori, nama_aplikasi) VALUES
    (1, 'Instagram'), (1, 'TikTok'),
    (2, 'YouTube'), (2, 'Netflix'),
    (3, 'Mobile Legends'),
    (4, 'WhatsApp'),
    (5, 'Google Classroom'),
    (6, 'Google Docs'),
    (7, 'Lainnya');

-- Ambang 5 jam mengacu pada penelitian FK Unisba (2024).
-- Ambang 2 jam adalah pilihan desain kelompok dan perlu dijelaskan di laporan.
INSERT INTO kategori_screen_time (nama_kategori, batas_min_menit, batas_max_menit) VALUES
    ('Ringan', 0, 119),
    ('Sedang', 120, 299),
    ('Berlebihan', 300, 1440);

INSERT INTO aktivitas_offline (nama_aktivitas, deskripsi) VALUES
    ('Olahraga', 'Aktivitas fisik seperti lari, bersepeda, atau senam.'),
    ('Membaca Buku', 'Membaca buku cetak atau buku fisik di luar layar.'),
    ('Journaling', 'Menulis catatan harian secara manual.'),
    ('Bertemu Teman', 'Berkumpul atau mengobrol langsung dengan teman.'),
    ('Meditasi', 'Latihan pernapasan atau meditasi singkat.'),
    ('Jalan Santai', 'Berjalan kaki santai di luar ruangan.');

-- Hanya sumber yang sudah dibuka dan diperiksa. DOI NULL jika tidak tercantum di naskah.
INSERT INTO sumber_referensi (judul_sumber, penulis, tahun, doi, url) VALUES
    ('Hubungan Durasi Screen Time Smartphone dengan Durasi Tidur pada Mahasiswa FK Unisba',
        'Noeradiana dkk.', 2024, '10.29313/jiks.v6i1.11498',
        'https://ejournal.unisba.ac.id/index.php/jiks/article/download/11498/pdf'),
    ('Jurnal Pandu Husada Vol. 7 No. 3',
        'Malau & Utami', 2026, NULL,
        'https://jurnal.umsu.ac.id/index.php/JPH/article/download/28773/15059'),
    ('MAHESA Malahayati Vol. 3 No. 7',
        'Putra & Ulia', 2023, '10.33024/mahesa.v3i7.10358',
        'https://ejurnalmalahayati.ac.id/index.php/MAHESA/article/download/10358/Download%20Artikel'),
    ('Naskah Publikasi FK UMS',
        'Rozak & Hernawan', 2023, NULL,
        'https://eprints.ums.ac.id/122270/2/Naskah%20Publikasi.pdf'),
    ('Journal of Qualitative Health Research & Case Studies Reports Vol. 6 No. 3',
        'Ani, Suratini & Sudyasih', 2026, '10.56922/quilt.v6i3.2711',
        'https://e-jurnal.iphorr.com/index.php/qlt/article/download/2711/3405/19690');

INSERT INTO tips (id_sumber, judul_tips, deskripsi_tips, kategori_tips) VALUES
    (1, 'Pantau screen time di atas 5 jam',
        'Penelitian FK Unisba (2024) menemukan sebagian besar mahasiswa dengan screen time lebih dari 5 jam per hari tidurnya kurang dari 7 jam.',
        'Screen Time'),
    (3, 'Waspadai kebiasaan memakai HP berlebihan',
        'Penelitian MAHESA (2023) mengaitkan kecanduan smartphone dengan kualitas tidur mahasiswa.',
        'Kecanduan Gawai'),
    (4, 'Jauhkan HP saat hendak tidur (saran umum)',
        'Saran umum: letakkan HP di luar jangkauan saat hendak tidur. Penelitian FK UMS (2023) mengaitkan durasi penggunaan smartphone dengan kualitas tidur.',
        'Rutinitas Tidur'),
    (2, 'Hubungan belum konsisten',
        'Jurnal Pandu Husada (2026) tidak menemukan hubungan signifikan antara screen time dan kualitas tidur pada mahasiswa Kedokteran yang diteliti.',
        'Catatan Penelitian'),
    (5, 'Hubungan gadget dan tidur umumnya lemah',
        'Pada siswa SMA, penggunaan gadget berhubungan lemah dengan tidur (r = 0,156).',
        'Catatan Penelitian');
