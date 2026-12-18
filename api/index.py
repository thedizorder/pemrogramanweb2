import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import psycopg
from psycopg.rows import dict_row


ROOT = Path(__file__).resolve().parents[1]
DEMO_DATABASE = ROOT / "data" / "elibrary.sqlite3"
PASSWORD_ITERATIONS = 310_000
SESSION_LIFETIME = timedelta(days=7)
INITIALIZED = False
INITIALIZATION_LOCK = threading.Lock()
LOGGER = logging.getLogger("elibrary.api")


class ApiError(Exception):
    def __init__(self, message, status=400):
        self.message = message
        self.status = status


def get_database_url():
    for key in ("DATABASE_URL", "POSTGRES_URL", "POSTGRES_PRISMA_URL"):
        value = os.environ.get(key)
        if value:
            return value
    raise ApiError(
        "PostgreSQL belum terhubung. Tambahkan integrasi Neon/Postgres dan "
        "atur DATABASE_URL atau POSTGRES_URL di environment Vercel.",
        503,
    )


def open_database():
    return psycopg.connect(
        get_database_url(),
        connect_timeout=10,
        row_factory=dict_row,
    )


def schema_statements():
    return (
        """CREATE TABLE IF NOT EXISTS members (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            address TEXT NOT NULL,
            registered_at TIMESTAMPTZ NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            name TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
            member_id TEXT REFERENCES members(id)
        )""",
        """CREATE TABLE IF NOT EXISTS books (
            id TEXT PRIMARY KEY,
            isbn TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            category TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('Tersedia', 'Dipinjam', 'Kosong')),
            stock INTEGER NOT NULL CHECK (stock >= 0)
        )""",
        """CREATE TABLE IF NOT EXISTS loans (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL REFERENCES members(id),
            book_id TEXT NOT NULL REFERENCES books(id),
            loan_date DATE NOT NULL,
            due_date DATE NOT NULL,
            loan_days INTEGER NOT NULL CHECK (loan_days BETWEEN 1 AND 30),
            status TEXT NOT NULL,
            returned_at DATE,
            created_at TIMESTAMPTZ NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS loan_requests (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL REFERENCES members(id),
            book_id TEXT NOT NULL REFERENCES books(id),
            loan_days INTEGER NOT NULL CHECK (loan_days BETWEEN 1 AND 30),
            status TEXT NOT NULL,
            requested_at TIMESTAMPTZ NOT NULL,
            resolved_at TIMESTAMPTZ
        )""",
        """CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
            expires_at TIMESTAMPTZ NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""",
    )


def import_demo_database(db):
    if not DEMO_DATABASE.is_file():
        raise ApiError(
            "File database dummy tidak ikut ter-deploy. Pastikan "
            "data/elibrary.sqlite3 ada di repository Vercel.",
            503,
        )

    database_uri = DEMO_DATABASE.as_uri() + "?mode=ro&immutable=1"
    with sqlite3.connect(database_uri, uri=True) as source:
        source.row_factory = sqlite3.Row
        imports = (
            (
                "members",
                "INSERT INTO members (id, name, phone, email, address, registered_at) "
                "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ),
            (
                "books",
                "INSERT INTO books (id, isbn, title, author, category, status, stock) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ),
            (
                "users",
                "INSERT INTO users (username, password_hash, name, role, member_id) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ),
            (
                "loans",
                "INSERT INTO loans (id, member_id, book_id, loan_date, due_date, loan_days, "
                "status, returned_at, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT DO NOTHING",
            ),
            (
                "loan_requests",
                "INSERT INTO loan_requests (id, member_id, book_id, loan_days, status, "
                "requested_at, resolved_at) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT DO NOTHING",
            ),
            (
                "app_meta",
                "INSERT INTO app_meta (key, value) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            ),
        )
        columns = {
            "members": ("id", "name", "phone", "email", "address", "registered_at"),
            "books": ("id", "isbn", "title", "author", "category", "status", "stock"),
            "users": ("username", "password_hash", "name", "role", "member_id"),
            "loans": (
                "id", "member_id", "book_id", "loan_date", "due_date", "loan_days",
                "status", "returned_at", "created_at",
            ),
            "loan_requests": (
                "id", "member_id", "book_id", "loan_days", "status", "requested_at",
                "resolved_at",
            ),
            "app_meta": ("key", "value"),
        }
        for table, statement in imports:
            rows = source.execute(
                f"SELECT {', '.join(columns[table])} FROM {table}"
            ).fetchall()
            db.cursor().executemany(statement, [tuple(row) for row in rows])

    db.execute(
        "INSERT INTO app_meta (key, value) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        ("vercel_demo_import_v1", "done"),
    )


def ensure_database():
    global INITIALIZED
    if INITIALIZED:
        return
    with INITIALIZATION_LOCK:
        if INITIALIZED:
            return
        try:
            with open_database() as db:
                for statement in schema_statements():
                    db.execute(statement)
                marker = db.execute(
                    "SELECT value FROM app_meta WHERE key = %s",
                    ("vercel_demo_import_v1",),
                ).fetchone()
                if not marker:
                    import_demo_database(db)
            INITIALIZED = True
        except ApiError:
            raise
        except (psycopg.Error, sqlite3.Error) as error:
            LOGGER.exception("PostgreSQL initialization failed")
            raise ApiError(
                "Tidak dapat menyiapkan PostgreSQL. Periksa DATABASE_URL dan "
                "pastikan database Vercel dapat diakses.",
                503,
            ) from error


def password_hash(password):
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"{salt.hex()}:{derived.hex()}"


def password_matches(password, encoded):
    try:
        salt_hex, expected = encoded.split(":", 1)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex),
            PASSWORD_ITERATIONS,
        ).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def json_default(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def require_fields(data, fields):
    missing = []
    for field in fields:
        value = data.get(field)
        if field == "loanDays":
            if value is None or isinstance(value, bool) or not str(value).strip():
                missing.append(field)
        elif not isinstance(value, str) or not value.strip():
            missing.append(field)
    if missing:
        raise ApiError(f"Field wajib belum diisi: {', '.join(missing)}.")


def validate_days(value):
    if isinstance(value, bool) or not (
        isinstance(value, int) or isinstance(value, str) and value.isdigit()
    ):
        raise ApiError("Lama peminjaman harus berupa bilangan bulat.")
    days = int(value)
    if days < 1 or days > 30:
        raise ApiError("Lama peminjaman harus antara 1 sampai 30 hari.")
    return days


def validate_stock(value):
    if isinstance(value, bool) or not (
        isinstance(value, int) or isinstance(value, str) and value.isdigit()
    ):
        raise ApiError("Stok harus berupa bilangan bulat.")
    stock = int(value)
    if stock < 0:
        raise ApiError("Stok tidak boleh kurang dari nol.")
    return stock


def validate_book_status(status):
    if status not in ("Tersedia", "Dipinjam", "Kosong"):
        raise ApiError("Status buku tidak valid.")


def get_current_user(db, request, required_role=None):
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise ApiError("Silakan masuk terlebih dahulu.", 401)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    row = db.execute(
        """SELECT u.username AS email, u.name, u.role, u.member_id AS "memberId"
           FROM sessions s JOIN users u ON u.username = s.username
           WHERE s.token_hash = %s AND s.expires_at > now()""",
        (token_hash,),
    ).fetchone()
    if not row:
        raise ApiError("Sesi tidak valid atau sudah berakhir. Silakan masuk kembali.", 401)
    if required_role and row["role"] != required_role:
        raise ApiError("Anda tidak memiliki akses untuk tindakan ini.", 403)
    return row


def get_loans(db, member_id=None):
    query = """SELECT l.id, l.member_id AS "memberId", m.name AS "memberName",
                      l.book_id AS "bookId", b.title AS "bookTitle", b.category,
                      l.loan_date AS "loanDate", l.due_date AS "dueDate",
                      l.loan_days AS "loanDays", l.status,
                      l.returned_at AS "returnedAt"
               FROM loans l
               JOIN members m ON m.id = l.member_id
               JOIN books b ON b.id = l.book_id"""
    values = ()
    if member_id:
        query += " WHERE l.member_id = %s"
        values = (member_id,)
    query += " ORDER BY l.created_at DESC, l.id DESC"
    return db.execute(query, values).fetchall()


def get_requests(db, member_id=None):
    query = """SELECT r.id, r.member_id AS "memberId", m.name AS "memberName",
                      r.book_id AS "bookId", b.title AS "bookTitle",
                      r.loan_days AS "loanDays", r.status,
                      r.requested_at AS "requestedAt", r.resolved_at AS "resolvedAt"
               FROM loan_requests r
               JOIN members m ON m.id = r.member_id
               JOIN books b ON b.id = r.book_id"""
    values = ()
    if member_id:
        query += " WHERE r.member_id = %s"
        values = (member_id,)
    query += " ORDER BY r.requested_at DESC, r.id DESC"
    return db.execute(query, values).fetchall()


def next_member_id(db):
    year = date.today().year
    db.execute("LOCK TABLE members IN EXCLUSIVE MODE")
    row = db.execute(
        """SELECT COALESCE(MAX(SUBSTRING(id FROM 8)::INTEGER), 0) AS sequence
           FROM members WHERE id ~ %s""",
        (rf"^A-{year}-[0-9]+$",),
    ).fetchone()
    return f"A-{year}-{row['sequence'] + 1:03d}"


def next_book_id(db):
    db.execute("LOCK TABLE books IN EXCLUSIVE MODE")
    row = db.execute(
        """SELECT COALESCE(MAX(SUBSTRING(id FROM 4)::INTEGER), 0) AS sequence
           FROM books WHERE id ~ '^BK-[0-9]+$'"""
    ).fetchone()
    return f"BK-{row['sequence'] + 1:03d}"


class handler(BaseHTTPRequestHandler):
    def log_message(self, format_string, *args):
        LOGGER.info("%s - %s", self.address_string(), format_string % args)

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False, default=json_default).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 1_000_000:
                raise ApiError("Ukuran data terlalu besar.", 413)
            data = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError) as error:
            raise ApiError("Format JSON tidak valid.") from error
        if not isinstance(data, dict):
            raise ApiError("Data harus berupa objek JSON.")
        return data

    def route_path(self):
        parsed = urlparse(self.path)
        forwarded_path = parse_qs(parsed.query).get("path", [None])[0]
        path = unquote(forwarded_path if forwarded_path is not None else parsed.path)
        path = path.strip("/")
        if path == "api":
            return "/"
        if path.startswith("api/"):
            path = path[4:]
        return f"/{path}"

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def do_PUT(self):
        self.dispatch()

    def do_PATCH(self):
        self.dispatch()

    def do_DELETE(self):
        self.dispatch()

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Allow", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.end_headers()

    def dispatch(self):
        try:
            ensure_database()
            path = self.route_path()
            data = self.read_json() if self.command in ("POST", "PUT", "PATCH") else {}
            with open_database() as db:
                result, status = self.route_api_request(db, path, data)
            self.send_json(result, status)
        except ApiError as error:
            self.send_json({"error": error.message}, error.status)
        except psycopg.IntegrityError as error:
            LOGGER.info("Database constraint rejected request: %s", error)
            message = "Email atau ISBN sudah terdaftar." if "unique" in str(error).lower() else "Data terkait tidak valid."
            self.send_json({"error": message}, 409)
        except psycopg.Error:
            LOGGER.exception("PostgreSQL request failed")
            self.send_json({"error": "Terjadi kesalahan saat mengakses PostgreSQL."}, 503)
        except Exception:
            LOGGER.exception("Unhandled API request error")
            self.send_json({"error": "Terjadi kesalahan pada server API."}, 500)

    def route_api_request(self, db, path, data):
        method = self.command
        if method == "POST" and path == "/auth/login":
            require_fields(data, ("email", "password", "role"))
            if data["role"] not in ("admin", "member"):
                raise ApiError("Jenis akun tidak valid.")
            row = db.execute(
                """SELECT username, password_hash, name, role, member_id
                   FROM users WHERE username = %s""",
                (data["email"].strip().lower(),),
            ).fetchone()
            if not row or row["role"] != data["role"] or not password_matches(data["password"], row["password_hash"]):
                raise ApiError("Email atau password salah.", 401)
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO sessions (token_hash, username, expires_at) VALUES (%s, %s, %s)",
                (
                    hashlib.sha256(token.encode("utf-8")).hexdigest(),
                    row["username"],
                    datetime.now(timezone.utc) + SESSION_LIFETIME,
                ),
            )
            user = {
                "email": row["username"],
                "name": row["name"],
                "role": row["role"],
                "memberId": row["member_id"],
            }
            return {"token": token, "user": user}, 200

        if method == "POST" and path == "/auth/register":
            require_fields(data, ("name", "phone", "email", "address", "password"))
            email = data["email"].strip().lower()
            if len(data["password"]) < 6:
                raise ApiError("Password harus memiliki minimal 6 karakter.")
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ApiError("Format email tidak valid.")
            if db.execute("SELECT 1 FROM members WHERE email = %s", (email,)).fetchone():
                raise ApiError("Email tersebut sudah terdaftar.", 409)
            member_id = next_member_id(db)
            name = data["name"].strip()
            db.execute(
                """INSERT INTO members (id, name, phone, email, address, registered_at)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (
                    member_id, name, data["phone"].strip(), email, data["address"].strip(),
                    datetime.now(timezone.utc),
                ),
            )
            db.execute(
                """INSERT INTO users (username, password_hash, name, role, member_id)
                   VALUES (%s, %s, %s, 'member', %s)""",
                (email, password_hash(data["password"]), name, member_id),
            )
            return {"success": True, "memberId": member_id}, 201

        if method == "POST" and path == "/auth/logout":
            token = self.headers.get("Authorization", "").partition(" ")[2]
            if token:
                db.execute(
                    "DELETE FROM sessions WHERE token_hash = %s",
                    (hashlib.sha256(token.encode("utf-8")).hexdigest(),),
                )
            return {"success": True}, 200

        if method == "GET" and path == "/auth/me":
            user = get_current_user(db, self)
            member = None
            if user["memberId"]:
                member = db.execute(
                    "SELECT id, name, email FROM members WHERE id = %s",
                    (user["memberId"],),
                ).fetchone()
            return {"user": user, "member": member}, 200

        user = get_current_user(db, self)

        if method == "GET" and path == "/books":
            rows = db.execute(
                """SELECT id, isbn, title, author, category, status, stock
                   FROM books ORDER BY id"""
            ).fetchall()
            return {"books": rows}, 200

        if method == "GET" and path == "/members":
            get_current_user(db, self, "admin")
            rows = db.execute(
                """SELECT id, name, phone, email, address,
                          registered_at AS "registeredAt"
                   FROM members ORDER BY registered_at DESC"""
            ).fetchall()
            return {"members": rows}, 200

        if method == "GET" and path == "/loans":
            member_id = user["memberId"] if user["role"] == "member" else None
            return {"loans": get_loans(db, member_id)}, 200

        if method == "GET" and path == "/requests":
            member_id = user["memberId"] if user["role"] == "member" else None
            return {"requests": get_requests(db, member_id)}, 200

        if method == "GET" and path == "/dashboard":
            get_current_user(db, self, "admin")
            book_totals = db.execute(
                "SELECT COUNT(*) AS count, COALESCE(SUM(stock), 0) AS stock FROM books"
            ).fetchone()
            members = db.execute("SELECT COUNT(*) AS count FROM members").fetchone()["count"]
            loans = get_loans(db)
            active = [loan for loan in loans if loan["status"] not in ("Dikembalikan", "Selesai")]
            today = date.today()
            due_soon = sum(
                1 for loan in active
                if 0 <= (loan["dueDate"] - today).days <= 3
            )
            categories = db.execute(
                """SELECT category, SUM(stock) AS count FROM books
                   GROUP BY category ORDER BY count DESC"""
            ).fetchall()
            monthly = db.execute(
                """SELECT TO_CHAR(loan_date, 'YYYY-MM') AS month, COUNT(*) AS borrowed,
                          SUM(CASE WHEN status IN ('Dikembalikan', 'Selesai') THEN 1 ELSE 0 END) AS returned
                   FROM loans GROUP BY 1 ORDER BY 1 DESC LIMIT 7"""
            ).fetchall()
            return {
                "totalBooks": book_totals["stock"],
                "totalTitles": book_totals["count"],
                "activeMembers": members,
                "activeLoans": len(active),
                "dueSoon": due_soon,
                "overdue": sum(1 for loan in active if loan["dueDate"] < today),
                "categories": categories,
                "monthly": list(reversed(monthly)),
            }, 200

        if method == "GET" and path == "/reports":
            get_current_user(db, self, "admin")
            loans = get_loans(db)
            grouped = {}
            for loan in loans:
                month = loan["loanDate"].strftime("%Y-%m")
                grouped.setdefault(month, {"month": month, "loans": 0, "returned": 0, "overdue": 0})
                grouped[month]["loans"] += 1
                if loan["status"] in ("Dikembalikan", "Selesai"):
                    grouped[month]["returned"] += 1
                elif loan["dueDate"] < date.today():
                    grouped[month]["overdue"] += 1
            reports = sorted(grouped.values(), key=lambda item: item["month"], reverse=True)
            categories = db.execute(
                """SELECT category, SUM(stock) AS stock FROM books
                   GROUP BY category ORDER BY stock DESC"""
            ).fetchall()
            returned = sum(1 for loan in loans if loan["status"] in ("Dikembalikan", "Selesai"))
            overdue = sum(
                1 for loan in loans
                if loan["status"] not in ("Dikembalikan", "Selesai")
                and loan["dueDate"] < date.today()
            )
            return {
                "reports": reports,
                "totalLoans": len(loans),
                "totalReturned": returned,
                "overdue": overdue,
                "categories": categories,
            }, 200

        if method == "POST" and path == "/books":
            get_current_user(db, self, "admin")
            require_fields(data, ("isbn", "title", "author", "category", "status"))
            validate_book_status(data["status"])
            stock = validate_stock(data.get("stock"))
            book_id = next_book_id(db)
            db.execute(
                """INSERT INTO books (id, isbn, title, author, category, status, stock)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (
                    book_id, data["isbn"].strip(), data["title"].strip(),
                    data["author"].strip(), data["category"].strip(),
                    data["status"], stock,
                ),
            )
            return {"success": True, "bookId": book_id}, 201

        if method == "POST" and path == "/members":
            get_current_user(db, self, "admin")
            require_fields(data, ("name", "phone", "email", "address"))
            email = data["email"].strip().lower()
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ApiError("Format email tidak valid.")
            member_id = next_member_id(db)
            db.execute(
                """INSERT INTO members (id, name, phone, email, address, registered_at)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (
                    member_id, data["name"].strip(), data["phone"].strip(), email,
                    data["address"].strip(), datetime.now(timezone.utc),
                ),
            )
            return {"success": True, "memberId": member_id}, 201

        if method == "POST" and path == "/loans":
            get_current_user(db, self, "admin")
            require_fields(data, ("memberId", "bookId", "loanDate", "dueDate", "loanDays"))
            loan_days = validate_days(data["loanDays"])
            try:
                loan_date = date.fromisoformat(data["loanDate"])
                due_date = date.fromisoformat(data["dueDate"])
            except (TypeError, ValueError) as error:
                raise ApiError("Tanggal peminjaman tidak valid.") from error
            if due_date <= loan_date or (due_date - loan_date).days != loan_days:
                raise ApiError("Tanggal kembali harus sesuai dengan lama peminjaman.")
            member = db.execute(
                "SELECT id FROM members WHERE id = %s", (data["memberId"],)
            ).fetchone()
            book = db.execute(
                "SELECT * FROM books WHERE id = %s FOR UPDATE", (data["bookId"],)
            ).fetchone()
            waiting = db.execute(
                """SELECT COUNT(*) AS count FROM loan_requests
                   WHERE book_id = %s AND status = 'Menunggu'""",
                (data["bookId"],),
            ).fetchone()["count"]
            if not member or not book:
                raise ApiError("Anggota atau buku tidak ditemukan.", 404)
            if book["stock"] - waiting <= 0 or book["status"] == "Kosong":
                raise ApiError("Stok buku tidak tersedia.", 409)
            loan_id = f"PJ-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2).upper()}"
            db.execute(
                """INSERT INTO loans
                   (id, member_id, book_id, loan_date, due_date, loan_days, status, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, 'Aktif', %s)""",
                (
                    loan_id, data["memberId"], data["bookId"], loan_date,
                    due_date, loan_days, datetime.now(timezone.utc),
                ),
            )
            remaining = book["stock"] - 1
            next_status = "Kosong" if remaining == 0 else (
                "Dipinjam" if remaining < book["stock"] else book["status"]
            )
            db.execute(
                "UPDATE books SET stock = %s, status = %s WHERE id = %s",
                (remaining, next_status, data["bookId"]),
            )
            return {"success": True, "loanId": loan_id}, 201

        if method == "POST" and path == "/requests":
            get_current_user(db, self, "member")
            require_fields(data, ("bookId", "loanDays"))
            loan_days = validate_days(data["loanDays"])
            member_id = user["memberId"]
            book = db.execute(
                "SELECT * FROM books WHERE id = %s FOR UPDATE", (data["bookId"],)
            ).fetchone()
            if not book:
                raise ApiError("Buku tidak ditemukan.", 404)
            waiting = db.execute(
                """SELECT COUNT(*) AS count FROM loan_requests
                   WHERE book_id = %s AND status = 'Menunggu'""",
                (book["id"],),
            ).fetchone()["count"]
            if book["stock"] - waiting <= 0 or book["status"] == "Kosong":
                raise ApiError("Stok buku tidak tersedia.", 409)
            duplicate = db.execute(
                """SELECT 1 FROM loan_requests
                   WHERE member_id = %s AND book_id = %s AND status = 'Menunggu'
                   UNION SELECT 1 FROM loans
                   WHERE member_id = %s AND book_id = %s
                     AND status NOT IN ('Dikembalikan', 'Selesai') LIMIT 1""",
                (member_id, book["id"], member_id, book["id"]),
            ).fetchone()
            if duplicate:
                raise ApiError(
                    "Anda sudah memiliki permintaan menunggu atau peminjaman aktif untuk buku ini.",
                    409,
                )
            request_id = f"REQ-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3).upper()}"
            db.execute(
                """INSERT INTO loan_requests
                   (id, member_id, book_id, loan_days, status, requested_at)
                   VALUES (%s, %s, %s, %s, 'Menunggu', %s)""",
                (
                    request_id, member_id, book["id"], loan_days,
                    datetime.now(timezone.utc),
                ),
            )
            return {"success": True, "requestId": request_id}, 201

        book_match = re.fullmatch(r"/books/([^/]+)", path)
        if method == "PUT" and book_match:
            get_current_user(db, self, "admin")
            require_fields(data, ("isbn", "title", "author", "category", "status"))
            validate_book_status(data["status"])
            stock = validate_stock(data.get("stock"))
            cursor = db.execute(
                """UPDATE books SET isbn = %s, title = %s, author = %s,
                          category = %s, status = %s, stock = %s WHERE id = %s""",
                (
                    data["isbn"].strip(), data["title"].strip(), data["author"].strip(),
                    data["category"].strip(), data["status"], stock, book_match.group(1),
                ),
            )
            if cursor.rowcount == 0:
                raise ApiError("Buku tidak ditemukan.", 404)
            return {"success": True}, 200

        if method == "DELETE" and book_match:
            get_current_user(db, self, "admin")
            cursor = db.execute(
                "DELETE FROM books WHERE id = %s", (book_match.group(1),)
            )
            if cursor.rowcount == 0:
                raise ApiError("Buku tidak ditemukan.", 404)
            return {"success": True}, 200

        request_match = re.fullmatch(r"/requests/([^/]+)", path)
        if method == "PATCH" and request_match:
            get_current_user(db, self, "admin")
            if data.get("status") not in ("Disetujui", "Ditolak"):
                raise ApiError("Status permintaan tidak valid.")
            request_row = db.execute(
                """SELECT * FROM loan_requests
                   WHERE id = %s AND status = 'Menunggu' FOR UPDATE""",
                (request_match.group(1),),
            ).fetchone()
            if not request_row:
                raise ApiError("Permintaan tidak ditemukan atau sudah diproses.", 404)
            if data["status"] == "Disetujui":
                book = db.execute(
                    "SELECT * FROM books WHERE id = %s FOR UPDATE",
                    (request_row["book_id"],),
                ).fetchone()
                if not book or book["stock"] <= 0 or book["status"] == "Kosong":
                    raise ApiError(
                        "Stok buku sudah habis; permintaan tidak dapat dikonfirmasi.",
                        409,
                    )
                loan_date = date.today()
                due_date = loan_date + timedelta(days=request_row["loan_days"])
                loan_id = f"PJ-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2).upper()}"
                db.execute(
                    """INSERT INTO loans
                       (id, member_id, book_id, loan_date, due_date, loan_days, status, created_at)
                       VALUES (%s, %s, %s, %s, %s, %s, 'Aktif', %s)""",
                    (
                        loan_id, request_row["member_id"], request_row["book_id"],
                        loan_date, due_date, request_row["loan_days"],
                        datetime.now(timezone.utc),
                    ),
                )
                remaining = book["stock"] - 1
                db.execute(
                    "UPDATE books SET stock = %s, status = %s WHERE id = %s",
                    (
                        remaining,
                        "Kosong" if remaining == 0 else "Dipinjam",
                        request_row["book_id"],
                    ),
                )
            db.execute(
                """UPDATE loan_requests SET status = %s, resolved_at = %s
                   WHERE id = %s""",
                (data["status"], datetime.now(timezone.utc), request_match.group(1)),
            )
            return {"success": True}, 200

        raise ApiError("Endpoint tidak ditemukan.", 404)
