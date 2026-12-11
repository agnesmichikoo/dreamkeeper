"""Dreamkeeper - aplikasi web sleep wellness (Flask + PostgreSQL).

Jalankan:  py app.py   lalu buka http://127.0.0.1:5000
"""
import os
import re
from datetime import date, datetime, timedelta
from functools import wraps

import psycopg2
import psycopg2.errors
from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "ganti-dengan-kunci-rahasia-sendiri")
app.teardown_appcontext(db.close_conn)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------
# Helper umum
# ---------------------------------------------------------------

def format_durasi(menit):
    if menit is None:
        return "-"
    menit = int(round(menit))
    return f"{menit // 60}j {menit % 60:02d}m"


def parse_jam(teks):
    """Ubah 'HH:MM' menjadi string jika valid. Kosong berarti None."""
    teks = (teks or "").strip()
    if not teks:
        return None
    try:
        datetime.strptime(teks, "%H:%M")
    except ValueError:
        raise ValueError("Format jam tidak valid. Gunakan HH:MM, misalnya 23:30.")
    return teks


def parse_bilangan(teks, minimal, maksimal, nama):
    teks = (teks or "").strip()
    if teks == "":
        return None
    try:
        nilai = int(teks)
    except ValueError:
        raise ValueError(f"{nama} harus berupa angka.")
    if not minimal <= nilai <= maksimal:
        raise ValueError(f"{nama} harus antara {minimal} dan {maksimal}.")
    return nilai


def cek_password(pw):
    """Aturan password baru. Mengembalikan pesan error, atau None jika valid."""
    if len(pw) < 8:
        return "Password minimal 8 karakter."
    if len(pw) > 128:
        return "Password maksimal 128 karakter."
    if not re.search(r"[A-Z]", pw):
        return "Password harus memuat minimal 1 huruf besar (A-Z)."
    if not re.search(r"[a-z]", pw):
        return "Password harus memuat minimal 1 huruf kecil (a-z)."
    if not re.search(r"[0-9]", pw):
        return "Password harus memuat minimal 1 angka (0-9)."
    if not re.search(r"[^A-Za-z0-9]", pw):
        return "Password harus memuat minimal 1 simbol, misalnya ! @ # $ %."
    return None


def parse_jam_durasi(teks, nama):
    """Ubah durasi dalam jam (boleh pecahan, misalnya 1.5) menjadi menit. Kosong berarti None."""
    teks = (teks or "").strip().replace(",", ".")
    if teks == "":
        return None
    try:
        jam = float(teks)
    except ValueError:
        raise ValueError(f"Durasi {nama} harus berupa angka jam, misalnya 1.5.")
    if not 0 <= jam <= 24:
        raise ValueError(f"Durasi {nama} harus antara 0 dan 24 jam.")
    return int(round(jam * 60))


def kategori_untuk(menit, daftar_kategori):
    """Tentukan kategori screen time dari tabel kategori_screen_time."""
    for k in daftar_kategori:
        if k["batas_min_menit"] <= menit <= k["batas_max_menit"]:
            return k["nama_kategori"]
    return "-"


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Silakan login terlebih dahulu.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Silakan login terlebih dahulu.", "error")
            return redirect(url_for("login"))
        # Cek role langsung dari database, bukan dari session
        row = db.fetch_one("SELECT role FROM pengguna WHERE id_pengguna = %s", (session["user_id"],))
        if not row or row["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def aktif_user():
    return session["user_id"]


def ambil_profil(uid):
    row = db.fetch_one(
        "SELECT target_durasi_tidur, jam_tidur_ideal, jam_bangun_ideal, batas_screen_time "
        "FROM profil_tidur WHERE id_pengguna = %s", (uid,))
    if row is None:
        return {"target_durasi_tidur": 450, "jam_tidur_ideal": None,
                "jam_bangun_ideal": None, "batas_screen_time": 300}
    return row


def ambil_harian(uid, mulai, sampai):
    """Catatan harian + total screen time (SUM) + mood + jumlah aktivitas dalam rentang tanggal."""
    return db.fetch_all(
        """
        SELECT c.id_catatan, c.tanggal, c.jam_tidur, c.jam_bangun, c.durasi_tidur,
               COALESCE(SUM(p.durasi_menit), 0) AS screen_menit,
               m.skor_mood, m.catatan_mood,
               (SELECT COUNT(*) FROM catatan_aktivitas ca
                 WHERE ca.id_catatan = c.id_catatan) AS jumlah_aktivitas
        FROM catatan_harian c
        LEFT JOIN penggunaan_aplikasi p ON p.id_catatan = c.id_catatan
        LEFT JOIN mood_harian m ON m.id_catatan = c.id_catatan
        WHERE c.id_pengguna = %s AND c.tanggal BETWEEN %s AND %s
        GROUP BY c.id_catatan, m.id_mood, m.skor_mood, m.catatan_mood
        ORDER BY c.tanggal
        """,
        (uid, mulai, sampai),
    )


def ambil_kategori_st():
    return db.fetch_all(
        "SELECT nama_kategori, batas_min_menit, batas_max_menit "
        "FROM kategori_screen_time ORDER BY batas_min_menit")


# ---------------------------------------------------------------
# Halaman publik
# ---------------------------------------------------------------

@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        nama = (request.form.get("nama") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        error = None

        if not (1 <= len(nama) <= 100):
            error = "Nama wajib diisi (maksimal 100 karakter)."
        elif not EMAIL_RE.match(email) or len(email) > 150:
            error = "Format email tidak valid."
        else:
            error = cek_password(password)

        if error is None:
            if db.fetch_one("SELECT 1 FROM pengguna WHERE email = %s", (email,)):
                error = "Email sudah terdaftar. Silakan login."

        if error:
            flash(error, "error")
            return render_template("register.html", nama=nama, email=email)

        try:
            row = db.fetch_one(
                "INSERT INTO pengguna (nama, email, password) VALUES (%s, %s, %s) RETURNING id_pengguna",
                (nama, email, generate_password_hash(password)))
            db.execute("INSERT INTO profil_tidur (id_pengguna) VALUES (%s)", (row["id_pengguna"],))
            db.commit()
        except psycopg2.Error:
            db.rollback()
            flash("Registrasi gagal. Coba lagi.", "error")
            return render_template("register.html", nama=nama, email=email)

        session["user_id"] = row["id_pengguna"]
        flash("Akun berhasil dibuat. Atur target tidurmu terlebih dahulu.", "ok")
        return redirect(url_for("settings"))

    return render_template("register.html", nama="", email="")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        user = db.fetch_one("SELECT id_pengguna, password FROM pengguna WHERE email = %s", (email,))
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id_pengguna"]
            return redirect(url_for("dashboard"))
        flash("Email atau password salah.", "error")
        return render_template("login.html", email=email)
    return render_template("login.html", email="")


@app.route("/logout")
def logout():
    session.clear()
    flash("Kamu sudah logout.", "ok")
    return redirect(url_for("index"))


# ---------------------------------------------------------------
# Halaman pengguna (perlu login)
# ---------------------------------------------------------------

@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    uid = aktif_user()
    if request.method == "POST":
        try:
            target = parse_jam_durasi(request.form.get("target_durasi_tidur"), "Target tidur")
            batas = parse_jam_durasi(request.form.get("batas_screen_time"), "Batas screen time")
            if target is not None and not 60 <= target <= 720:
                raise ValueError("Target tidur harus antara 1 dan 12 jam.")
            jam_tidur = parse_jam(request.form.get("jam_tidur_ideal"))
            jam_bangun = parse_jam(request.form.get("jam_bangun_ideal"))
            if target is None or batas is None:
                raise ValueError("Target tidur dan batas screen time wajib diisi.")
        except ValueError as e:
            flash(str(e), "error")
            return redirect(url_for("settings"))

        try:
            db.execute(
                """
                INSERT INTO profil_tidur (id_pengguna, target_durasi_tidur, jam_tidur_ideal,
                                          jam_bangun_ideal, batas_screen_time)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (id_pengguna) DO UPDATE SET
                    target_durasi_tidur = EXCLUDED.target_durasi_tidur,
                    jam_tidur_ideal = EXCLUDED.jam_tidur_ideal,
                    jam_bangun_ideal = EXCLUDED.jam_bangun_ideal,
                    batas_screen_time = EXCLUDED.batas_screen_time
                """,
                (uid, target, jam_tidur, jam_bangun, batas))
            db.commit()
            flash("Pengaturan tersimpan.", "ok")
        except psycopg2.Error:
            db.rollback()
            flash("Gagal menyimpan pengaturan.", "error")
        return redirect(url_for("settings"))

    profil = ambil_profil(uid)
    return render_template(
        "settings.html", profil=profil,
        target_jam=round(profil["target_durasi_tidur"] / 60, 2),
        batas_jam=round(profil["batas_screen_time"] / 60, 2))


@app.route("/dashboard")
@login_required
def dashboard():
    uid = aktif_user()
    hari_ini = date.today()
    profil = ambil_profil(uid)
    target = profil["target_durasi_tidur"]
    batas = profil["batas_screen_time"]
    kategori = ambil_kategori_st()

    # 14 hari terakhir: 7 hari terbaru dipakai untuk tampilan, 7 sebelumnya untuk perbandingan
    data14 = ambil_harian(uid, hari_ini - timedelta(days=13), hari_ini)
    by_tgl = {r["tanggal"]: r for r in data14}
    minggu_ini = [r for r in data14 if r["tanggal"] > hari_ini - timedelta(days=7)]
    minggu_lalu = [r for r in data14 if r["tanggal"] <= hari_ini - timedelta(days=7)]

    hari_rec = by_tgl.get(hari_ini)
    kemarin_rec = by_tgl.get(hari_ini - timedelta(days=1))

    # Habit hari ini: 5 kebiasaan
    habit = []
    if hari_rec:
        habit = [
            ("Sleep on Target", hari_rec["durasi_tidur"] is not None and hari_rec["durasi_tidur"] >= target),
            ("Screen Time on Limit", 0 < hari_rec["screen_menit"] <= batas),
            ("Record Daily Mood", hari_rec["skor_mood"] is not None),
            ("Complete Daily Journal", hari_rec["jam_tidur"] is not None and hari_rec["jam_bangun"] is not None),
            ("Do Offline Activity", hari_rec["jumlah_aktivitas"] > 0),
        ]
    else:
        habit = [(nama, False) for nama in [
            "Sleep on Target", "Screen Time on Limit", "Record Daily Mood",
            "Complete Daily Journal", "Do Offline Activity"]]
    selesai_hari_ini = sum(1 for _, ok in habit if ok)
    progres_hari_ini = round(selesai_hari_ini / 5 * 100)

    # Persentase habit selama 7 hari (jumlah habit selesai / (7 hari x 5 habit))
    total_centang = 0
    for i in range(7):
        tgl = hari_ini - timedelta(days=i)
        r = by_tgl.get(tgl)
        if r:
            total_centang += sum([
                r["durasi_tidur"] is not None and r["durasi_tidur"] >= target,
                0 < r["screen_menit"] <= batas,
                r["skor_mood"] is not None,
                r["jam_tidur"] is not None and r["jam_bangun"] is not None,
                r["jumlah_aktivitas"] > 0,
            ])
    persen_minggu = round(total_centang / 35 * 100)

    # Insight berbasis data (hanya ditampilkan jika datanya ada)
    insight = []
    if hari_rec and kemarin_rec and hari_rec["screen_menit"] and kemarin_rec["screen_menit"]:
        selisih = hari_rec["screen_menit"] - kemarin_rec["screen_menit"]
        if selisih > 0:
            insight.append(f"Screen time Anda naik {selisih} menit dibanding kemarin.")
        elif selisih < 0:
            insight.append(f"Screen time Anda turun {-selisih} menit dibanding kemarin.")
        else:
            insight.append("Screen time Anda sama dengan kemarin.")

    tidur_minggu_ini = [r["durasi_tidur"] for r in minggu_ini if r["durasi_tidur"] is not None]
    if tidur_minggu_ini:
        kurang = sum(1 for t in tidur_minggu_ini if t < target)
        if kurang:
            insight.append(f"Durasi tidur Anda di bawah target selama {kurang} hari minggu ini.")

    tidur_minggu_lalu = [r["durasi_tidur"] for r in minggu_lalu if r["durasi_tidur"] is not None]
    if tidur_minggu_ini and tidur_minggu_lalu:
        rata_ini = sum(tidur_minggu_ini) / len(tidur_minggu_ini)
        rata_lalu = sum(tidur_minggu_lalu) / len(tidur_minggu_lalu)
        if rata_ini > rata_lalu + 5:
            insight.append("Rata-rata durasi tidur Anda membaik dibanding minggu sebelumnya.")
        elif rata_ini < rata_lalu - 5:
            insight.append("Rata-rata durasi tidur Anda menurun dibanding minggu sebelumnya.")
        else:
            insight.append("Rata-rata durasi tidur Anda relatif stabil dibanding minggu sebelumnya.")

    if not insight:
        insight.append("Belum cukup data untuk evaluasi. Catat kebiasaanmu beberapa hari lagi.")

    # Data grafik 7 hari (kosong = None agar grafik tidak menggambar nilai palsu)
    labels, grafik_tidur, grafik_screen, grafik_mood = [], [], [], []
    for i in range(6, -1, -1):
        tgl = hari_ini - timedelta(days=i)
        r = by_tgl.get(tgl)
        labels.append(tgl.strftime("%d %b"))
        grafik_tidur.append(r["durasi_tidur"] if r and r["durasi_tidur"] is not None else None)
        grafik_screen.append(r["screen_menit"] if r and r["screen_menit"] else None)
        grafik_mood.append(r["skor_mood"] if r and r["skor_mood"] is not None else None)

    tidur_list = [r["durasi_tidur"] for r in minggu_ini if r["durasi_tidur"] is not None]
    screen_list = [r["screen_menit"] for r in minggu_ini if r["screen_menit"]]
    mood_list = [r["skor_mood"] for r in minggu_ini if r["skor_mood"] is not None]

    persen_screen_hari_ini = None
    if hari_rec and batas:
        persen_screen_hari_ini = min(100, round(hari_rec["screen_menit"] / batas * 100))

    return render_template(
        "dashboard.html",
        hari_ini=hari_ini,
        hari_rec=hari_rec,
        target=format_durasi(target),
        target_menit=target,
        batas=batas,
        batas_str=format_durasi(batas),
        kategori_hari_ini=kategori_untuk(hari_rec["screen_menit"], kategori) if hari_rec else None,
        persen_screen_hari_ini=persen_screen_hari_ini,
        habit=habit,
        progres_hari_ini=progres_hari_ini,
        persen_minggu=persen_minggu,
        insight=insight,
        rata_tidur=format_durasi(sum(tidur_list) / len(tidur_list)) if tidur_list else "-",
        rata_screen=format_durasi(sum(screen_list) / len(screen_list)) if screen_list else "-",
        rata_mood=round(sum(mood_list) / len(mood_list), 1) if mood_list else "-",
        format_durasi=format_durasi,
        chart={"labels": labels, "tidur": grafik_tidur, "screen": grafik_screen,
               "mood": grafik_mood, "target": target, "batas": batas},
    )


MAKS_BARIS_APLIKASI = 15


@app.route("/catat", methods=["GET", "POST"])
@login_required
def catat():
    uid = aktif_user()
    daftar_app = db.fetch_all(
        "SELECT a.id_aplikasi, a.nama_aplikasi, a.id_kategori FROM aplikasi a ORDER BY a.nama_aplikasi")
    daftar_kategori = db.fetch_all(
        "SELECT id_kategori, nama_kategori FROM kategori_aplikasi ORDER BY nama_kategori")
    id_kategori_valid = {k["id_kategori"] for k in daftar_kategori}
    # Pencarian nama tidak peka huruf besar/kecil agar 'instagram' dan 'Instagram' dianggap sama
    app_by_nama = {a["nama_aplikasi"].lower(): a for a in daftar_app}
    aktivitas = db.fetch_all("SELECT id_aktivitas, nama_aktivitas FROM aktivitas_offline ORDER BY nama_aktivitas")
    id_aktivitas_valid = {a["id_aktivitas"] for a in aktivitas}

    if request.method == "POST":
        try:
            try:
                tanggal = datetime.strptime(request.form.get("tanggal", ""), "%Y-%m-%d").date()
            except ValueError:
                raise ValueError("Tanggal tidak valid.")
            if tanggal > date.today():
                raise ValueError("Tanggal tidak boleh di masa depan.")
            jam_tidur = parse_jam(request.form.get("jam_tidur"))
            jam_bangun = parse_jam(request.form.get("jam_bangun"))
            if (jam_tidur is None) != (jam_bangun is None):
                raise ValueError("Isi jam tidur dan jam bangun dua-duanya, atau kosongkan keduanya.")
            skor = parse_bilangan(request.form.get("skor_mood"), 1, 5, "Mood")
            catatan_mood = (request.form.get("catatan_mood") or "").strip()[:500] or None

            # Screen time diisi pengguna sendiri: nama, kategori (untuk aplikasi baru), dan menit
            pemakaian = {}  # nama (lowercase) -> [nama, id_kategori_atau_None, menit]
            for i in range(MAKS_BARIS_APLIKASI):
                nama = (request.form.get(f"app_nama_{i}") or "").strip()
                menit_teks = request.form.get(f"app_jam_{i}")
                if not nama and not (menit_teks or "").strip():
                    continue
                if not nama:
                    raise ValueError("Isi nama aplikasi pada baris yang sudah ada durasinya.")
                if len(nama) > 100:
                    raise ValueError(f"Nama aplikasi '{nama[:20]}...' terlalu panjang (maksimal 100 karakter).")
                menit = parse_jam_durasi(menit_teks, nama)
                if not menit:
                    continue
                kunci = nama.lower()
                if kunci in pemakaian:
                    pemakaian[kunci][2] += menit
                    continue
                kat_teks = request.form.get(f"app_kat_{i}") or ""
                kategori = None
                if kunci not in app_by_nama:
                    # Aplikasi baru wajib punya kategori agar terhubung ke tabel kategori_aplikasi
                    if not kat_teks.isdigit() or int(kat_teks) not in id_kategori_valid:
                        raise ValueError(f"Pilih kategori untuk aplikasi baru '{nama}'.")
                    kategori = int(kat_teks)
                pemakaian[kunci] = [nama, kategori, menit]
            if sum(p[2] for p in pemakaian.values()) > 1440:
                raise ValueError("Total screen time melebihi 24 jam.")

            aktivitas_dipilih = []
            for akt in request.form.getlist("aktivitas"):
                if not akt.isdigit() or int(akt) not in id_aktivitas_valid:
                    raise ValueError("Aktivitas tidak dikenal.")
                aktivitas_dipilih.append(int(akt))
            aktivitas_lain = (request.form.get("aktivitas_lain") or "").strip()
            if len(aktivitas_lain) > 100:
                raise ValueError("Nama aktivitas lainnya maksimal 100 karakter.")
        except ValueError as e:
            flash(str(e), "error")
            return redirect(url_for("catat", tanggal=request.form.get("tanggal", "")))

        try:
            row = db.fetch_one(
                """
                INSERT INTO catatan_harian (id_pengguna, tanggal, jam_tidur, jam_bangun)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (id_pengguna, tanggal) DO UPDATE SET
                    jam_tidur = EXCLUDED.jam_tidur,
                    jam_bangun = EXCLUDED.jam_bangun
                RETURNING id_catatan
                """,
                (uid, tanggal, jam_tidur, jam_bangun))
            id_catatan = row["id_catatan"]

            db.execute("DELETE FROM penggunaan_aplikasi WHERE id_catatan = %s", (id_catatan,))
            for nama, id_kat_baru, menit in pemakaian.values():
                existing = app_by_nama.get(nama.lower())
                if existing:
                    id_app = existing["id_aplikasi"]
                else:
                    # Aplikasi baru disimpan ke master aplikasi (FK ke kategori_aplikasi)
                    baru = db.fetch_one(
                        "INSERT INTO aplikasi (id_kategori, nama_aplikasi) VALUES (%s, %s) RETURNING id_aplikasi",
                        (id_kat_baru, nama))
                    id_app = baru["id_aplikasi"]
                    app_by_nama[nama.lower()] = {"id_aplikasi": id_app, "nama_aplikasi": nama,
                                                 "id_kategori": id_kat_baru}
                db.execute(
                    "INSERT INTO penggunaan_aplikasi (id_catatan, id_aplikasi, durasi_menit) VALUES (%s, %s, %s)",
                    (id_catatan, id_app, menit))

            if skor is not None:
                db.execute(
                    """
                    INSERT INTO mood_harian (id_catatan, skor_mood, catatan_mood) VALUES (%s, %s, %s)
                    ON CONFLICT (id_catatan) DO UPDATE SET
                        skor_mood = EXCLUDED.skor_mood, catatan_mood = EXCLUDED.catatan_mood
                    """,
                    (id_catatan, skor, catatan_mood))
            else:
                db.execute("DELETE FROM mood_harian WHERE id_catatan = %s", (id_catatan,))

            if aktivitas_lain:
                # Aktivitas tulisan sendiri disimpan ke master aktivitas_offline lalu dipilih
                cocok = next((a for a in aktivitas if a["nama_aktivitas"].lower() == aktivitas_lain.lower()), None)
                if cocok:
                    id_lain = cocok["id_aktivitas"]
                else:
                    baru = db.fetch_one(
                        "INSERT INTO aktivitas_offline (nama_aktivitas) VALUES (%s) RETURNING id_aktivitas",
                        (aktivitas_lain,))
                    id_lain = baru["id_aktivitas"]
                if id_lain not in aktivitas_dipilih:
                    aktivitas_dipilih.append(id_lain)

            db.execute("DELETE FROM catatan_aktivitas WHERE id_catatan = %s", (id_catatan,))
            for id_akt in aktivitas_dipilih:
                db.execute(
                    "INSERT INTO catatan_aktivitas (id_catatan, id_aktivitas) VALUES (%s, %s)",
                    (id_catatan, id_akt))

            db.commit()
            flash("Catatan tersimpan.", "ok")
        except psycopg2.Error:
            db.rollback()
            flash("Gagal menyimpan catatan. Coba lagi.", "error")
        return redirect(url_for("catat", tanggal=tanggal.isoformat()))

    # GET
    tanggal_str = request.args.get("tanggal") or date.today().isoformat()
    try:
        tanggal = datetime.strptime(tanggal_str, "%Y-%m-%d").date()
    except ValueError:
        tanggal = date.today()
    catatan = db.fetch_one(
        "SELECT * FROM catatan_harian WHERE id_pengguna = %s AND tanggal = %s", (uid, tanggal))
    pemakaian_awal, terpilih, mood = [], set(), None
    if catatan:
        pemakaian_awal = db.fetch_all(
            """
            SELECT a.nama_aplikasi, a.id_kategori, p.durasi_menit
            FROM penggunaan_aplikasi p JOIN aplikasi a ON a.id_aplikasi = p.id_aplikasi
            WHERE p.id_catatan = %s ORDER BY p.id_penggunaan
            """, (catatan["id_catatan"],))
        for r in db.fetch_all(
                "SELECT id_aktivitas FROM catatan_aktivitas WHERE id_catatan = %s", (catatan["id_catatan"],)):
            terpilih.add(r["id_aktivitas"])
        mood = db.fetch_one(
            "SELECT skor_mood, catatan_mood FROM mood_harian WHERE id_catatan = %s", (catatan["id_catatan"],))

    for r in pemakaian_awal:
        r["durasi_jam"] = round(r["durasi_menit"] / 60, 2)

    # Baris yang tampil: minimal 3, atau sebanyak data yang sudah tersimpan
    baris_tampil = max(3, len(pemakaian_awal))
    return render_template(
        "catat.html", tanggal=tanggal.isoformat(), hari_ini=date.today().isoformat(),
        catatan=catatan, mood=mood, daftar_app=daftar_app, daftar_kategori=daftar_kategori,
        aktivitas=aktivitas, pemakaian_awal=pemakaian_awal, baris_tampil=baris_tampil,
        maks_baris=MAKS_BARIS_APLIKASI, terpilih=terpilih)


@app.route("/catat/hapus/<int:id_catatan>", methods=["POST"])
@login_required
def hapus_catatan(id_catatan):
    try:
        # Filter id_pengguna mencegah pengguna menghapus catatan milik orang lain
        db.execute("DELETE FROM catatan_harian WHERE id_catatan = %s AND id_pengguna = %s",
                   (id_catatan, aktif_user()))
        db.commit()
        flash("Catatan dihapus.", "ok")
    except psycopg2.Error:
        db.rollback()
        flash("Gagal menghapus catatan.", "error")
    return redirect(url_for("riwayat"))


@app.route("/riwayat")
@login_required
def riwayat():
    uid = aktif_user()
    profil = ambil_profil(uid)
    kategori = ambil_kategori_st()
    hari_ini = date.today()
    rows = ambil_harian(uid, date(2000, 1, 1), hari_ini)
    data = []
    for r in reversed(rows):
        data.append({
            "id_catatan": r["id_catatan"],
            "tanggal": r["tanggal"],
            "screen": r["screen_menit"],
            "kategori": kategori_untuk(r["screen_menit"], kategori) if r["screen_menit"] else "-",
            "tidur": r["durasi_tidur"],
            "mood": r["skor_mood"],
            "tidur_kurang": r["durasi_tidur"] is not None and r["durasi_tidur"] < profil["target_durasi_tidur"],
            "berlebihan": r["screen_menit"] > profil["batas_screen_time"],
        })
    return render_template("riwayat.html", data=data, format_durasi=format_durasi)


@app.route("/laporan")
@login_required
def laporan():
    uid = aktif_user()
    hari_ini = date.today()
    mulai = hari_ini - timedelta(days=6)
    profil = ambil_profil(uid)
    target, batas = profil["target_durasi_tidur"], profil["batas_screen_time"]
    rows = ambil_harian(uid, mulai, hari_ini)

    hari_tercatat = len(rows)
    total_screen = db.fetch_one(
        """
        SELECT COALESCE(SUM(p.durasi_menit), 0) AS total
        FROM penggunaan_aplikasi p JOIN catatan_harian c ON c.id_catatan = p.id_catatan
        WHERE c.id_pengguna = %s AND c.tanggal BETWEEN %s AND %s
        """, (uid, mulai, hari_ini))["total"]

    tidur = [r["durasi_tidur"] for r in rows if r["durasi_tidur"] is not None]
    moods = [r["skor_mood"] for r in rows if r["skor_mood"] is not None]
    hari_target_tercapai = sum(1 for t in tidur if t >= target)
    hari_dalam_batas = sum(1 for r in rows if r["screen_menit"] and r["screen_menit"] <= batas)
    hari_dengan_screen = sum(1 for r in rows if r["screen_menit"])

    # Rata-rata tidur pada hari screen time di atas dan di bawah batas (hanya menyatakan pola yang terlihat)
    tidur_di_atas = [r["durasi_tidur"] for r in rows
                     if r["screen_menit"] > batas and r["durasi_tidur"] is not None]
    tidur_di_bawah = [r["durasi_tidur"] for r in rows
                      if r["screen_menit"] and r["screen_menit"] <= batas and r["durasi_tidur"] is not None]
    pola = None
    if tidur_di_atas and tidur_di_bawah:
        pola = (
            f"Pada hari dengan screen time di atas batas, rata-rata tidur tercatat "
            f"{format_durasi(sum(tidur_di_atas) / len(tidur_di_atas))}. Pada hari lainnya, "
            f"{format_durasi(sum(tidur_di_bawah) / len(tidur_di_bawah))}. "
            f"Ini menunjukkan pola dalam data Anda, bukan sebab-akibat."
        )

    # Breakdown kategori aplikasi (SUM per kategori, dihitung dari database)
    kategori_rows = db.fetch_all(
        """
        SELECT k.nama_kategori, SUM(p.durasi_menit) AS menit
        FROM penggunaan_aplikasi p
        JOIN catatan_harian c ON c.id_catatan = p.id_catatan
        JOIN aplikasi a ON a.id_aplikasi = p.id_aplikasi
        JOIN kategori_aplikasi k ON k.id_kategori = a.id_kategori
        WHERE c.id_pengguna = %s AND c.tanggal BETWEEN %s AND %s
        GROUP BY k.nama_kategori ORDER BY menit DESC
        """, (uid, mulai, hari_ini))
    breakdown = [{"nama": r["nama_kategori"], "menit": r["menit"],
                  "persen": round(r["menit"] / total_screen * 100) if total_screen else 0}
                 for r in kategori_rows]

    top_aplikasi = db.fetch_all(
        """
        SELECT a.nama_aplikasi, SUM(p.durasi_menit) AS menit
        FROM penggunaan_aplikasi p
        JOIN catatan_harian c ON c.id_catatan = p.id_catatan
        JOIN aplikasi a ON a.id_aplikasi = p.id_aplikasi
        WHERE c.id_pengguna = %s AND c.tanggal BETWEEN %s AND %s
        GROUP BY a.nama_aplikasi ORDER BY menit DESC LIMIT 3
        """, (uid, mulai, hari_ini))

    by_tgl = {r["tanggal"]: r for r in rows}
    labels, l_tidur, l_screen, l_mood = [], [], [], []
    for i in range(6, -1, -1):
        tgl = hari_ini - timedelta(days=i)
        r = by_tgl.get(tgl)
        labels.append(tgl.strftime("%d %b"))
        l_tidur.append(r["durasi_tidur"] if r else None)
        l_screen.append(r["screen_menit"] if r and r["screen_menit"] else None)
        l_mood.append(r["skor_mood"] if r else None)

    return render_template(
        "laporan.html",
        mulai=mulai, sampai=hari_ini,
        hari_tercatat=hari_tercatat,
        total_screen=format_durasi(total_screen),
        rata_screen=format_durasi(total_screen / hari_dengan_screen) if hari_dengan_screen else "-",
        rata_tidur=format_durasi(sum(tidur) / len(tidur)) if tidur else "-",
        rata_mood=round(sum(moods) / len(moods), 1) if moods else "-",
        hari_target_tercapai=hari_target_tercapai,
        hari_dalam_batas=hari_dalam_batas,
        hari_dengan_screen=hari_dengan_screen,
        target=format_durasi(target), batas=format_durasi(batas),
        pola=pola, breakdown=breakdown, top_aplikasi=top_aplikasi,
        format_durasi=format_durasi,
        chart={"labels": labels, "tidur": l_tidur, "screen": l_screen, "mood": l_mood,
               "target": target, "batas": batas},
    )


@app.route("/fokus")
@login_required
def fokus():
    return render_template("fokus.html")


# ---------------------------------------------------------------
# Admin: kelola data master
# ---------------------------------------------------------------

def jalankan_admin(sql, params, sukses, gagal_default="Gagal menyimpan perubahan."):
    try:
        db.execute(sql, params)
        db.commit()
        flash(sukses, "ok")
    except psycopg2.errors.UniqueViolation:
        db.rollback()
        flash("Data sudah ada.", "error")
    except psycopg2.errors.ForeignKeyViolation:
        db.rollback()
        flash("Data tidak bisa dihapus karena masih dipakai di data lain.", "error")
    except psycopg2.errors.CheckViolation:
        db.rollback()
        flash("Nilai di luar batas yang diizinkan.", "error")
    except psycopg2.Error:
        db.rollback()
        flash(gagal_default, "error")
    return redirect(url_for("admin"))


@app.route("/admin")
@admin_required
def admin():
    return render_template(
        "admin.html",
        kategori_app=db.fetch_all("SELECT * FROM kategori_aplikasi ORDER BY nama_kategori"),
        aplikasi=db.fetch_all(
            "SELECT a.*, k.nama_kategori FROM aplikasi a JOIN kategori_aplikasi k "
            "ON k.id_kategori = a.id_kategori ORDER BY a.nama_aplikasi"),
        kategori_st=db.fetch_all("SELECT * FROM kategori_screen_time ORDER BY batas_min_menit"),
        aktivitas=db.fetch_all("SELECT * FROM aktivitas_offline ORDER BY nama_aktivitas"),
        sumber=db.fetch_all("SELECT * FROM sumber_referensi ORDER BY id_sumber"),
    )


@app.route("/admin/kategori-aplikasi/tambah", methods=["POST"])
@admin_required
def admin_kategori_tambah():
    nama = (request.form.get("nama_kategori") or "").strip()
    if not nama:
        flash("Nama kategori wajib diisi.", "error")
        return redirect(url_for("admin"))
    return jalankan_admin("INSERT INTO kategori_aplikasi (nama_kategori) VALUES (%s)", (nama,),
                          "Kategori aplikasi ditambahkan.")


@app.route("/admin/aplikasi/tambah", methods=["POST"])
@admin_required
def admin_aplikasi_tambah():
    nama = (request.form.get("nama_aplikasi") or "").strip()
    kat = request.form.get("id_kategori", "")
    if not nama or not kat.isdigit():
        flash("Nama aplikasi dan kategori wajib diisi.", "error")
        return redirect(url_for("admin"))
    return jalankan_admin("INSERT INTO aplikasi (id_kategori, nama_aplikasi) VALUES (%s, %s)",
                          (int(kat), nama), "Aplikasi ditambahkan.")


@app.route("/admin/aplikasi/hapus/<int:id_aplikasi>", methods=["POST"])
@admin_required
def admin_aplikasi_hapus(id_aplikasi):
    return jalankan_admin("DELETE FROM aplikasi WHERE id_aplikasi = %s", (id_aplikasi,),
                          "Aplikasi dihapus.")


@app.route("/admin/screen-time/<int:id_kat>/ubah", methods=["POST"])
@admin_required
def admin_screen_time_ubah(id_kat):
    try:
        mn = parse_bilangan(request.form.get("batas_min_menit"), 0, 1440, "Batas minimal")
        mx = parse_bilangan(request.form.get("batas_max_menit"), 0, 1440, "Batas maksimal")
    except ValueError as e:
        flash(str(e), "error")
        return redirect(url_for("admin"))
    if mn is None or mx is None or mx < mn:
        flash("Batas maksimal harus lebih besar atau sama dengan batas minimal.", "error")
        return redirect(url_for("admin"))
    return jalankan_admin(
        "UPDATE kategori_screen_time SET batas_min_menit = %s, batas_max_menit = %s WHERE id_kategori_st = %s",
        (mn, mx, id_kat), "Batas kategori diperbarui.")


@app.route("/admin/aktivitas/tambah", methods=["POST"])
@admin_required
def admin_aktivitas_tambah():
    nama = (request.form.get("nama_aktivitas") or "").strip()
    deskripsi = (request.form.get("deskripsi") or "").strip() or None
    if not nama:
        flash("Nama aktivitas wajib diisi.", "error")
        return redirect(url_for("admin"))
    return jalankan_admin("INSERT INTO aktivitas_offline (nama_aktivitas, deskripsi) VALUES (%s, %s)",
                          (nama, deskripsi), "Aktivitas ditambahkan.")


@app.route("/admin/aktivitas/hapus/<int:id_akt>", methods=["POST"])
@admin_required
def admin_aktivitas_hapus(id_akt):
    return jalankan_admin("DELETE FROM aktivitas_offline WHERE id_aktivitas = %s", (id_akt,),
                          "Aktivitas dihapus.")


@app.route("/admin/sumber/tambah", methods=["POST"])
@admin_required
def admin_sumber_tambah():
    judul = (request.form.get("judul_sumber") or "").strip()
    penulis = (request.form.get("penulis") or "").strip()
    tahun = request.form.get("tahun", "").strip()
    doi = (request.form.get("doi") or "").strip() or None
    url = (request.form.get("url") or "").strip()
    if not (judul and penulis and tahun.isdigit() and url.startswith("http")):
        flash("Judul, penulis, tahun, dan URL (diawali http) wajib diisi dengan benar.", "error")
        return redirect(url_for("admin"))
    return jalankan_admin(
        "INSERT INTO sumber_referensi (judul_sumber, penulis, tahun, doi, url) VALUES (%s, %s, %s, %s, %s)",
        (judul, penulis, int(tahun), doi, url), "Sumber ditambahkan.")


@app.route("/admin/sumber/hapus/<int:id_sumber>", methods=["POST"])
@admin_required
def admin_sumber_hapus(id_sumber):
    return jalankan_admin("DELETE FROM sumber_referensi WHERE id_sumber = %s", (id_sumber,),
                          "Sumber dihapus.")


@app.context_processor
def inject_status():
    """Menu Admin hanya tampil untuk akun dengan role admin."""
    is_admin = False
    uid = session.get("user_id")
    if uid:
        row = db.fetch_one("SELECT role FROM pengguna WHERE id_pengguna = %s", (uid,))
        is_admin = bool(row and row["role"] == "admin")
    return {"is_admin": is_admin}


@app.errorhandler(403)
def forbidden(_e):
    return render_template("error.html", judul="Akses ditolak",
                           pesan="Halaman ini hanya untuk admin."), 403


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", judul="Tidak ditemukan",
                           pesan="Halaman yang kamu cari tidak ada."), 404


db.init_db()

if __name__ == "__main__":
    app.run(debug=True)
