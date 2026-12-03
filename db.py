"""Koneksi ke PostgreSQL dan helper query sederhana.
Semua query memakai parameter (%s) agar aman dari SQL injection.
"""
import os

import psycopg2
import psycopg2.extras
from flask import g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(BASE_DIR, "database", "dreamkeeper_pg.sql")

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", "5432")),
    "dbname": os.environ.get("DB_NAME", "dreamkeeper_db"),
    "user": os.environ.get("DB_USER", "postgres"),
    "password": os.environ.get("DB_PASSWORD", "postgres"),
    "sslmode": os.environ.get("DB_SSLMODE", "prefer"),
}


def _connect():
    return psycopg2.connect(**DB_CONFIG, cursor_factory=psycopg2.extras.RealDictCursor)


def get_conn():
    """Satu koneksi per request, disimpan di flask.g."""
    if "conn" not in g:
        g.conn = _connect()
    return g.conn


def close_conn(_exc=None):
    conn = g.pop("conn", None)
    if conn is not None:
        conn.close()  # tanpa commit berarti otomatis rollback


def fetch_all(sql, params=()):
    cur = get_conn().cursor()
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    return rows


def fetch_one(sql, params=()):
    cur = get_conn().cursor()
    cur.execute(sql, params)
    row = cur.fetchone()
    cur.close()
    return row


def execute(sql, params=()):
    cur = get_conn().cursor()
    cur.execute(sql, params)
    cur.close()


def commit():
    get_conn().commit()


def rollback():
    get_conn().rollback()


def init_db():
    """Buat tabel dan data master hanya jika tabel pengguna belum ada.
    Penting: file SQL memuat DROP TABLE, jadi jangan dijalankan ulang di database yang sudah berisi data.
    """
    conn = _connect()
    cur = conn.cursor()
    cur.execute("SELECT to_regclass('public.pengguna') AS ada")
    sudah_ada = cur.fetchone()["ada"] is not None
    if not sudah_ada:
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            cur.execute(f.read())
        conn.commit()
        print("Tabel dan data master berhasil dibuat.")
    cur.close()
    conn.close()
