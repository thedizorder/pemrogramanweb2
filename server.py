import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse


ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("ELIBRARY_DATABASE", ROOT / "data" / "elibrary.sqlite3"))
PASSWORD_ITERATIONS = 310_000
SESSIONS = {}
SESSIONS_LOCK = threading.Lock()
INDONESIAN_DEMO_NAMES = (
    "Aditya Pratama", "Ayu Lestari", "Dimas Saputra", "Putri Amelia",
    "Fajar Ramadhan", "Rizky Maulana", "Dewi Anggraini", "Muhammad Farhan",
    "Nurul Hidayah", "Andi Setiawan", "Citra Maharani", "Bagas Pamungkas",
    "Rina Oktaviani", "Yoga Pratama", "Intan Permata", "Arif Kurniawan",
    "Wulan Sari", "Budi Santoso", "Ratna Puspita", "Eko Prasetyo",
    "Maya Safitri", "Reza Firmansyah", "Nabila Putri", "Wahyu Hidayat",
    "Sari Wulandari", "Taufik Akbar", "Fitri Handayani", "Ilham Maulana",
    "Kartika Sari", "Galih Nugraha", "Melati Purnamasari", "Andika Wijaya",
    "Laila Nuraini", "Rendi Kurnia", "Tiara Maharani", "Hendra Gunawan",
    "Sinta Amelia", "Bayu Aji", "Desi Ratnasari", "Aldi Saputra",
    "Rara Sekar", "Dedi Kurniawan", "Vina Aprilia", "Rafi Setiawan",
    "Yuni Astuti", "Joko Susilo", "Nadia Kusuma",
)


def password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"{salt.hex()}:{derived.hex()}"


def demo_member_name(sequence):
    index = sequence - 4
    if 0 <= index < len(INDONESIAN_DEMO_NAMES):
        return INDONESIAN_DEMO_NAMES[index]
    return f"{INDONESIAN_DEMO_NAMES[sequence % len(INDONESIAN_DEMO_NAMES)]} Pratama"


def password_matches(password, encoded):
    try:
        salt_hex, expected = encoded.split(":", 1)
        actual = password_hash(password, bytes.fromhex(salt_hex)).split(":", 1)[1]
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def connect():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize_database():
    today = date.today()
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS members (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                address TEXT NOT NULL,
                registered_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                name TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
                member_id TEXT REFERENCES members(id)
            );
            CREATE TABLE IF NOT EXISTS books (
                id TEXT PRIMARY KEY,
                isbn TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                category TEXT NOT NULL,
                status TEXT NOT NULL,
                stock INTEGER NOT NULL CHECK (stock >= 0)
            );
            CREATE TABLE IF NOT EXISTS loans (
                id TEXT PRIMARY KEY,
                member_id TEXT NOT NULL REFERENCES members(id),
                book_id TEXT NOT NULL REFERENCES books(id),
                loan_date TEXT NOT NULL,
                due_date TEXT NOT NULL,
                loan_days INTEGER NOT NULL CHECK (loan_days BETWEEN 1 AND 30),
                status TEXT NOT NULL,
                returned_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS loan_requests (
                id TEXT PRIMARY KEY,
                member_id TEXT NOT NULL REFERENCES members(id),
                book_id TEXT NOT NULL REFERENCES books(id),
                loan_days INTEGER NOT NULL CHECK (loan_days BETWEEN 1 AND 30),
                status TEXT NOT NULL,
                requested_at TEXT NOT NULL,
                resolved_at TEXT
            );
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        seeded = db.execute(
            "SELECT value FROM app_meta WHERE key = 'demo_seed_v1'"
        ).fetchone()
        if seeded:
            ensure_demo_data(db)
            return

        members = [
            ("A-2026-001", "Nadia Putri", "081234567801", "nadia@perpus.id", "Jl. Melati No. 12"),
            ("A-2026-002", "Bima Pratama", "081234567802", "bima@perpus.id", "Jl. Kenanga No. 8"),
            ("A-2026-003", "Siti Rahma", "081234567803", "siti@perpus.id", "Jl. Mawar No. 21"),
        ]
        registered_at = datetime.now(timezone.utc).isoformat()
        db.executemany(
            "INSERT INTO members (id, name, phone, email, address, registered_at) VALUES (?, ?, ?, ?, ?, ?)",
            [(*member, registered_at) for member in members],
        )
        books = [
            ("BK-001", "978-602-123-456-7", "Algoritma & Struktur Data", "Rudi Hartono", "Sains", "Tersedia", 24),
            ("BK-002", "978-602-987-321-1", "Sejarah Indonesia Modern", "Rina Kurnia", "Sosial", "Dipinjam", 11),
            ("BK-003", "978-602-565-009-5", "UI/UX untuk Perpustakaan Digital", "Adi Wijaya", "Teknik", "Tersedia", 30),
            ("BK-004", "978-602-113-778-4", "Ekonomi Kreatif", "Rizki Fauzan", "Bisnis", "Kosong", 0),
        ]
        db.executemany(
            "INSERT INTO books (id, isbn, title, author, category, status, stock) VALUES (?, ?, ?, ?, ?, ?, ?)",
            books,
        )
        db.executemany(
            "INSERT INTO users (username, password_hash, name, role, member_id) VALUES (?, ?, ?, ?, ?)",
            [
                ("admin@perpus.id", password_hash("admin123"), "Admin Pustaka", "admin", None),
                ("nadia@perpus.id", password_hash("anggota123"), "Nadia Putri", "member", "A-2026-001"),
            ],
        )

        sample_loans = [
            ("PJ-DEMO-001", "A-2026-001", "BK-001", today - timedelta(days=2), today + timedelta(days=5), 7, "Aktif", None),
            ("PJ-DEMO-002", "A-2026-002", "BK-002", today - timedelta(days=12), today - timedelta(days=5), 7, "Aktif", None),
            ("PJ-DEMO-003", "A-2026-003", "BK-003", today - timedelta(days=20), today - timedelta(days=13), 7, "Dikembalikan", today - timedelta(days=12)),
        ]
        db.executemany(
            """INSERT INTO loans
               (id, member_id, book_id, loan_date, due_date, loan_days, status, returned_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    loan_id, member_id, book_id, loan_date.isoformat(), due_date.isoformat(),
                    days, status, returned.isoformat() if returned else None, registered_at,
                )
                for loan_id, member_id, book_id, loan_date, due_date, days, status, returned in sample_loans
            ],
        )
        db.execute(
            """INSERT INTO loan_requests
               (id, member_id, book_id, loan_days, status, requested_at)
               VALUES (?, ?, ?, ?, 'Menunggu', ?)""",
            ("REQ-DEMO-001", "A-2026-001", "BK-003", 7, registered_at),
        )
        db.execute(
            "INSERT INTO app_meta (key, value) VALUES ('demo_seed_v1', 'done')"
        )
        ensure_demo_data(db)


def ensure_demo_data(db):
    seeded = db.execute(
        "SELECT value FROM app_meta WHERE key = 'demo_seed_v2'"
    ).fetchone()
    if seeded:
        ensure_indonesian_demo_names(db)
        return

    today = date.today()
    now = datetime.now(timezone.utc).isoformat()
    categories = ("Sains", "Sosial", "Teknik", "Bisnis")
    books = db.execute("SELECT id, stock FROM books ORDER BY id").fetchall()
    book_sequence = max(
        [int(match.group(1)) for book in books if (match := re.fullmatch(r"BK-(\d+)", book["id"]))] or [0]
    )
    while len(books) < 50:
        book_sequence += 1
        category = categories[(book_sequence - 1) % len(categories)]
        stock = 2 + book_sequence % 9
        db.execute(
            """INSERT INTO books (id, isbn, title, author, category, status, stock)
               VALUES (?, ?, ?, ?, ?, 'Tersedia', ?)""",
            (
                f"BK-{book_sequence:03d}",
                f"978-602-900-{book_sequence:06d}",
                f"Koleksi Demo {book_sequence:03d}",
                f"Penulis Demo {book_sequence:03d}",
                category,
                stock,
            ),
        )
        books = db.execute("SELECT id, stock FROM books ORDER BY id").fetchall()

    members = db.execute("SELECT id, name, email FROM members ORDER BY id").fetchall()
    member_sequence = max(
        [
            int(match.group(2))
            for member in members
            if (match := re.fullmatch(r"A-(\d{4})-(\d+)", member["id"]))
            and int(match.group(1)) == today.year
        ] or [0]
    )
    while len(members) < 50:
        member_sequence += 1
        member_id = f"A-{today.year}-{member_sequence:03d}"
        email = f"anggota{member_sequence:03d}@perpus.id"
        name = demo_member_name(member_sequence)
        db.execute(
            """INSERT INTO members (id, name, phone, email, address, registered_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                member_id,
                name,
                f"0812{member_sequence:08d}",
                email,
                f"Jl. Perpustakaan No. {member_sequence}",
                now,
            ),
        )
        members = db.execute("SELECT id, name, email FROM members ORDER BY id").fetchall()

    for member in members:
        db.execute(
            """INSERT OR IGNORE INTO users (username, password_hash, name, role, member_id)
               VALUES (?, ?, ?, 'member', ?)""",
            (member["email"], password_hash("anggota123"), member["name"], member["id"]),
        )

    member_ids = [member["id"] for member in members]
    loan_count = db.execute("SELECT COUNT(*) FROM loans").fetchone()[0]
    demo_loan_ids = [
        int(match.group(1))
        for row in db.execute("SELECT id FROM loans").fetchall()
        if (match := re.fullmatch(r"PJ-DEMO-(\d+)", row["id"]))
    ]
    loan_sequence = max(demo_loan_ids or [0])
    loan_books = db.execute(
        "SELECT id, stock FROM books WHERE stock > 0 ORDER BY id"
    ).fetchall()
    while loan_count < 50:
        loan_sequence += 1
        member_id = member_ids[(loan_sequence - 1) % len(member_ids)]
        book = loan_books[(loan_sequence + 6) % len(loan_books)]
        is_returned = loan_sequence % 4 == 0
        is_overdue = not is_returned and loan_sequence % 8 == 0
        loan_date = today - timedelta(days=20 if is_returned else 12 if is_overdue else 2)
        due_date = loan_date + timedelta(days=7)
        returned_at = (due_date + timedelta(days=1)).isoformat() if is_returned else None
        db.execute(
            """INSERT INTO loans
               (id, member_id, book_id, loan_date, due_date, loan_days, status, returned_at, created_at)
               VALUES (?, ?, ?, ?, ?, 7, ?, ?, ?)""",
            (
                f"PJ-DEMO-{loan_sequence:03d}",
                member_id,
                book["id"],
                loan_date.isoformat(),
                due_date.isoformat(),
                "Dikembalikan" if is_returned else "Aktif",
                returned_at,
                now,
            ),
        )
        if not is_returned:
            db.execute(
                """UPDATE books
                   SET stock = stock - 1, status = CASE WHEN stock = 1 THEN 'Kosong' ELSE 'Dipinjam' END
                   WHERE id = ?""",
                (book["id"],),
            )
        loan_count += 1

    request_count = db.execute("SELECT COUNT(*) FROM loan_requests").fetchone()[0]
    demo_request_ids = [
        int(match.group(1))
        for row in db.execute("SELECT id FROM loan_requests").fetchall()
        if (match := re.fullmatch(r"REQ-DEMO-(\d+)", row["id"]))
    ]
    request_sequence = max(demo_request_ids or [0])
    request_books = db.execute(
        "SELECT id FROM books WHERE stock > 0 ORDER BY id"
    ).fetchall()
    while request_count < 50:
        request_sequence += 1
        member_id = member_ids[(request_sequence + 8) % len(member_ids)]
        book = request_books[(request_sequence - 1) % len(request_books)]
        status = ("Menunggu", "Menunggu", "Disetujui", "Ditolak")[request_sequence % 4]
        db.execute(
            """INSERT INTO loan_requests
               (id, member_id, book_id, loan_days, status, requested_at, resolved_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                f"REQ-DEMO-{request_sequence:03d}",
                member_id,
                book["id"],
                5 + request_sequence % 10,
                status,
                now,
                now if status != "Menunggu" else None,
            ),
        )
        request_count += 1

    db.execute(
        "INSERT INTO app_meta (key, value) VALUES ('demo_seed_v2', 'done')"
    )
    ensure_indonesian_demo_names(db)


def ensure_indonesian_demo_names(db):
    migrated = db.execute(
        "SELECT value FROM app_meta WHERE key = 'demo_seed_v3'"
    ).fetchone()
    if migrated:
        return

    placeholder_members = db.execute(
        "SELECT id, name, email FROM members WHERE name LIKE 'Anggota Demo %'"
    ).fetchall()
    for member in placeholder_members:
        match = re.fullmatch(r"anggota(\d+)@perpus\.id", member["email"])
        if not match:
            continue
        name = demo_member_name(int(match.group(1)))
        db.execute(
            "UPDATE members SET name = ? WHERE id = ?",
            (name, member["id"]),
        )
        db.execute(
            "UPDATE users SET name = ? WHERE member_id = ? AND username = ?",
            (name, member["id"], member["email"]),
        )

    db.execute(
        "INSERT INTO app_meta (key, value) VALUES ('demo_seed_v3', 'done')"
    )


def row_dict(row):
    return dict(row) if row is not None else None


def make_loan_id():
    return f"PJ-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2).upper()}"


def get_loans(db, member_id=None):
    query = """
        SELECT l.id, l.member_id AS memberId, m.name AS memberName,
               l.book_id AS bookId, b.title AS bookTitle, b.category,
               l.loan_date AS loanDate, l.due_date AS dueDate,
               l.loan_days AS loanDays, l.status, l.returned_at AS returnedAt
        FROM loans l
        JOIN members m ON m.id = l.member_id
        JOIN books b ON b.id = l.book_id
    """
    values = ()
    if member_id:
        query += " WHERE l.member_id = ?"
        values = (member_id,)
    query += " ORDER BY l.created_at DESC, l.id DESC"
    return [dict(row) for row in db.execute(query, values).fetchall()]


def get_requests(db, member_id=None):
    query = """
        SELECT r.id, r.member_id AS memberId, m.name AS memberName,
               r.book_id AS bookId, b.title AS bookTitle, r.loan_days AS loanDays,
               r.status, r.requested_at AS requestedAt, r.resolved_at AS resolvedAt
        FROM loan_requests r
        JOIN members m ON m.id = r.member_id
        JOIN books b ON b.id = r.book_id
    """
    values = ()
    if member_id:
        query += " WHERE r.member_id = ?"
        values = (member_id,)
    query += " ORDER BY r.requested_at DESC, r.id DESC"
    return [dict(row) for row in db.execute(query, values).fetchall()]


class ApiError(Exception):
    def __init__(self, message, status=400):
        self.message = message
        self.status = status


class LibraryHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format_string, *args):
        print(f"{self.address_string()} - {format_string % args}")

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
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
            value = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            raise ApiError("Format JSON tidak valid.")
        if not isinstance(value, dict):
            raise ApiError("Data harus berupa objek JSON.")
        return value

    def require_fields(self, data, fields):
        missing = []
        for field in fields:
            value = data.get(field)
            if field == "loanDays":
                if value is None or not str(value).strip():
                    missing.append(field)
            elif not isinstance(value, str) or not value.strip():
                missing.append(field)
        if missing:
            raise ApiError(f"Field wajib belum diisi: {', '.join(missing)}.")

    def current_user(self, required_role=None):
        authorization = self.headers.get("Authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise ApiError("Silakan masuk terlebih dahulu.", 401)
        with SESSIONS_LOCK:
            user = SESSIONS.get(token)
        if not user:
            raise ApiError("Sesi tidak valid atau sudah berakhir. Silakan masuk kembali.", 401)
        if required_role and user["role"] != required_role:
            raise ApiError("Anda tidak memiliki akses untuk tindakan ini.", 403)
        return user

    def do_GET(self):
        if not urlparse(self.path).path.startswith("/api/"):
            return super().do_GET()
        try:
            path = unquote(urlparse(self.path).path)
            user = self.current_user()
            with connect() as db:
                if path == "/api/auth/me":
                    member = db.execute(
                        "SELECT id, name, email FROM members WHERE id = ?",
                        (user.get("memberId"),),
                    ).fetchone() if user.get("memberId") else None
                    return self.send_json({"user": user, "member": row_dict(member)})
                if path == "/api/books":
                    books = db.execute(
                        "SELECT id, isbn, title, author, category, status, stock FROM books ORDER BY id"
                    ).fetchall()
                    return self.send_json({"books": [dict(row) for row in books]})
                if path == "/api/members":
                    self.current_user("admin")
                    members = db.execute(
                        "SELECT id, name, phone, email, address, registered_at AS registeredAt FROM members ORDER BY registered_at DESC"
                    ).fetchall()
                    return self.send_json({"members": [dict(row) for row in members]})
                if path == "/api/loans":
                    return self.send_json({"loans": get_loans(db, user.get("memberId") if user["role"] == "member" else None)})
                if path == "/api/requests":
                    return self.send_json({"requests": get_requests(db, user.get("memberId") if user["role"] == "member" else None)})
                if path == "/api/dashboard":
                    self.current_user("admin")
                    books = db.execute("SELECT COUNT(*) AS count, COALESCE(SUM(stock), 0) AS stock FROM books").fetchone()
                    members = db.execute("SELECT COUNT(*) AS count FROM members").fetchone()["count"]
                    loans = get_loans(db)
                    active = [loan for loan in loans if loan["status"] not in ("Dikembalikan", "Selesai")]
                    today = date.today()
                    due_soon = sum(
                        1 for loan in active
                        if 0 <= (date.fromisoformat(loan["dueDate"]) - today).days <= 3
                    )
                    categories = db.execute(
                        "SELECT category, SUM(stock) AS count FROM books GROUP BY category ORDER BY count DESC"
                    ).fetchall()
                    monthly = db.execute(
                        """SELECT substr(loan_date, 1, 7) AS month,
                                  COUNT(*) AS borrowed,
                                  SUM(CASE WHEN status IN ('Dikembalikan', 'Selesai') THEN 1 ELSE 0 END) AS returned
                           FROM loans GROUP BY month ORDER BY month DESC LIMIT 7"""
                    ).fetchall()
                    return self.send_json({
                        "totalBooks": books["stock"],
                        "totalTitles": books["count"],
                        "activeMembers": members,
                        "activeLoans": len(active),
                        "dueSoon": due_soon,
                        "overdue": sum(1 for loan in active if date.fromisoformat(loan["dueDate"]) < today),
                        "categories": [dict(row) for row in categories],
                        "monthly": [dict(row) for row in reversed(monthly)],
                    })
                if path == "/api/reports":
                    self.current_user("admin")
                    loans = get_loans(db)
                    grouped = {}
                    for loan in loans:
                        month = loan["loanDate"][:7]
                        grouped.setdefault(month, {"month": month, "loans": 0, "returned": 0, "overdue": 0})
                        grouped[month]["loans"] += 1
                        if loan["status"] in ("Dikembalikan", "Selesai"):
                            grouped[month]["returned"] += 1
                        elif date.fromisoformat(loan["dueDate"]) < date.today():
                            grouped[month]["overdue"] += 1
                    reports = sorted(grouped.values(), key=lambda item: item["month"], reverse=True)
                    categories = db.execute(
                        "SELECT category, SUM(stock) AS stock FROM books GROUP BY category ORDER BY stock DESC"
                    ).fetchall()
                    returned = sum(1 for loan in loans if loan["status"] in ("Dikembalikan", "Selesai"))
                    overdue = sum(
                        1 for loan in loans
                        if loan["status"] not in ("Dikembalikan", "Selesai")
                        and date.fromisoformat(loan["dueDate"]) < date.today()
                    )
                    return self.send_json({
                        "reports": reports,
                        "totalLoans": len(loans),
                        "totalReturned": returned,
                        "overdue": overdue,
                        "categories": [dict(row) for row in categories],
                    })
                return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
        except ApiError as error:
            self.send_json({"error": error.message}, error.status)
        except sqlite3.IntegrityError as error:
            self.send_json({"error": f"Data tidak dapat diproses: {error}."}, 409)
        except Exception as error:
            print(f"API error: {error}")
            self.send_json({"error": "Terjadi kesalahan pada server."}, 500)

    def do_POST(self):
        if not urlparse(self.path).path.startswith("/api/"):
            return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
        try:
            path = unquote(urlparse(self.path).path)
            data = self.read_json()
            if path == "/api/auth/login":
                self.require_fields(data, ("email", "password", "role"))
                role = data["role"]
                if role not in ("admin", "member"):
                    raise ApiError("Jenis akun tidak valid.")
                with connect() as db:
                    row = db.execute(
                        "SELECT username, password_hash, name, role, member_id FROM users WHERE username = ? COLLATE NOCASE",
                        (data["email"].strip(),),
                    ).fetchone()
                if not row or row["role"] != role or not password_matches(data["password"], row["password_hash"]):
                    raise ApiError("Email atau password salah.", 401)
                user = {
                    "email": row["username"],
                    "name": row["name"],
                    "role": row["role"],
                    "memberId": row["member_id"],
                }
                token = secrets.token_urlsafe(32)
                with SESSIONS_LOCK:
                    SESSIONS[token] = user
                return self.send_json({"token": token, "user": user})
            if path == "/api/auth/logout":
                token = self.headers.get("Authorization", "").partition(" ")[2]
                with SESSIONS_LOCK:
                    SESSIONS.pop(token, None)
                return self.send_json({"success": True})
            if path == "/api/auth/register":
                self.require_fields(data, ("name", "phone", "email", "address", "password"))
                email = data["email"].strip().lower()
                if len(data["password"]) < 6:
                    raise ApiError("Password harus memiliki minimal 6 karakter.")
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    raise ApiError("Format email tidak valid.")
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if db.execute("SELECT 1 FROM members WHERE email = ? COLLATE NOCASE", (email,)).fetchone():
                        raise ApiError("Email tersebut sudah terdaftar.", 409)
                    year = date.today().year
                    prefix = f"A-{year}-"
                    rows = db.execute("SELECT id FROM members WHERE id LIKE ?", (prefix + "%",)).fetchall()
                    sequence = max(
                        [int(row["id"][len(prefix):]) for row in rows if row["id"][len(prefix):].isdigit()] or [0]
                    ) + 1
                    member_id = f"{prefix}{sequence:03d}"
                    db.execute(
                        "INSERT INTO members (id, name, phone, email, address, registered_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (member_id, data["name"].strip(), data["phone"].strip(), email, data["address"].strip(), datetime.now(timezone.utc).isoformat()),
                    )
                    db.execute(
                        "INSERT INTO users (username, password_hash, name, role, member_id) VALUES (?, ?, ?, 'member', ?)",
                        (email, password_hash(data["password"]), data["name"].strip(), member_id),
                    )
                return self.send_json({"success": True, "memberId": member_id}, 201)
            user = self.current_user("admin") if path in ("/api/books", "/api/members", "/api/loans") else self.current_user("member") if path == "/api/requests" else None
            if path == "/api/books":
                self.require_fields(data, ("isbn", "title", "author", "category", "status"))
                self.validate_book_status(data["status"])
                stock = self.validate_stock(data.get("stock"))
                with connect() as db:
                    highest = db.execute(
                        "SELECT MAX(CAST(substr(id, 4) AS INTEGER)) AS number FROM books WHERE id GLOB 'BK-[0-9]*'"
                    ).fetchone()["number"] or 0
                    book_id = f"BK-{highest + 1:03d}"
                    db.execute(
                        "INSERT INTO books (id, isbn, title, author, category, status, stock) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (book_id, data["isbn"].strip(), data["title"].strip(), data["author"].strip(), data["category"].strip(), data["status"], stock),
                    )
                return self.send_json({"success": True, "bookId": book_id}, 201)
            if path == "/api/members":
                self.require_fields(data, ("name", "phone", "email", "address"))
                email = data["email"].strip().lower()
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    raise ApiError("Format email tidak valid.")
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    if db.execute("SELECT 1 FROM members WHERE email = ? COLLATE NOCASE", (email,)).fetchone():
                        raise ApiError("Email tersebut sudah terdaftar.", 409)
                    year = date.today().year
                    prefix = f"A-{year}-"
                    rows = db.execute("SELECT id FROM members WHERE id LIKE ?", (prefix + "%",)).fetchall()
                    sequence = max(
                        [int(row["id"][len(prefix):]) for row in rows if row["id"][len(prefix):].isdigit()] or [0]
                    ) + 1
                    member_id = f"{prefix}{sequence:03d}"
                    db.execute(
                        "INSERT INTO members (id, name, phone, email, address, registered_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (member_id, data["name"].strip(), data["phone"].strip(), email, data["address"].strip(), datetime.now(timezone.utc).isoformat()),
                    )
                return self.send_json({"success": True, "memberId": member_id}, 201)
            if path == "/api/loans":
                self.require_fields(data, ("memberId", "bookId", "loanDate", "dueDate", "loanDays"))
                loan_days = self.validate_days(data.get("loanDays"))
                try:
                    loan_date = date.fromisoformat(data["loanDate"])
                    due_date = date.fromisoformat(data["dueDate"])
                except (TypeError, ValueError):
                    raise ApiError("Tanggal peminjaman tidak valid.")
                if due_date <= loan_date or (due_date - loan_date).days != loan_days:
                    raise ApiError("Tanggal kembali harus sesuai dengan lama peminjaman.")
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    member = db.execute("SELECT id FROM members WHERE id = ?", (data["memberId"],)).fetchone()
                    book = db.execute("SELECT * FROM books WHERE id = ?", (data["bookId"],)).fetchone()
                    waiting = db.execute(
                        "SELECT COUNT(*) AS count FROM loan_requests WHERE book_id = ? AND status = 'Menunggu'",
                        (data["bookId"],),
                    ).fetchone()["count"]
                    if not member or not book:
                        raise ApiError("Anggota atau buku tidak ditemukan.", 404)
                    if book["stock"] - waiting <= 0 or book["status"] == "Kosong":
                        raise ApiError("Stok buku tidak tersedia.", 409)
                    loan_id = make_loan_id()
                    db.execute(
                        """INSERT INTO loans
                           (id, member_id, book_id, loan_date, due_date, loan_days, status, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, 'Aktif', ?)""",
                        (loan_id, data["memberId"], data["bookId"], loan_date.isoformat(), due_date.isoformat(), loan_days, datetime.now(timezone.utc).isoformat()),
                    )
                    remaining = book["stock"] - 1
                    db.execute(
                        "UPDATE books SET stock = ?, status = ? WHERE id = ?",
                        (remaining, "Kosong" if remaining == 0 else ("Dipinjam" if remaining < book["stock"] else book["status"]), data["bookId"]),
                    )
                return self.send_json({"success": True, "loanId": loan_id}, 201)
            if path == "/api/requests":
                self.require_fields(data, ("bookId", "loanDays"))
                loan_days = self.validate_days(data.get("loanDays"))
                member_id = user["memberId"]
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    book = db.execute("SELECT * FROM books WHERE id = ?", (data["bookId"],)).fetchone()
                    if not book:
                        raise ApiError("Buku tidak ditemukan.", 404)
                    waiting = db.execute(
                        "SELECT COUNT(*) AS count FROM loan_requests WHERE book_id = ? AND status = 'Menunggu'",
                        (book["id"],),
                    ).fetchone()["count"]
                    if book["stock"] - waiting <= 0 or book["status"] == "Kosong":
                        raise ApiError("Stok buku tidak tersedia.", 409)
                    duplicate = db.execute(
                        """SELECT 1 FROM loan_requests WHERE member_id = ? AND book_id = ? AND status = 'Menunggu'
                           UNION SELECT 1 FROM loans WHERE member_id = ? AND book_id = ? AND status NOT IN ('Dikembalikan', 'Selesai') LIMIT 1""",
                        (member_id, book["id"], member_id, book["id"]),
                    ).fetchone()
                    if duplicate:
                        raise ApiError("Anda sudah memiliki permintaan menunggu atau peminjaman aktif untuk buku ini.", 409)
                    request_id = f"REQ-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3).upper()}"
                    db.execute(
                        """INSERT INTO loan_requests
                           (id, member_id, book_id, loan_days, status, requested_at)
                           VALUES (?, ?, ?, ?, 'Menunggu', ?)""",
                        (request_id, member_id, book["id"], loan_days, datetime.now(timezone.utc).isoformat()),
                    )
                return self.send_json({"success": True, "requestId": request_id}, 201)
            return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
        except ApiError as error:
            self.send_json({"error": error.message}, error.status)
        except sqlite3.IntegrityError as error:
            message = "Email atau ISBN sudah terdaftar." if "UNIQUE" in str(error) else "Data terkait tidak valid."
            self.send_json({"error": message}, 409)
        except Exception as error:
            print(f"API error: {error}")
            self.send_json({"error": "Terjadi kesalahan pada server."}, 500)

    def validate_days(self, value):
        if isinstance(value, bool) or not (
            isinstance(value, int) or isinstance(value, str) and value.isdigit()
        ):
            raise ApiError("Lama peminjaman harus berupa bilangan bulat.")
        try:
            days = int(value)
        except (ValueError, TypeError):
            raise ApiError("Lama peminjaman harus berupa angka.")
        if days < 1 or days > 30:
            raise ApiError("Lama peminjaman harus antara 1 sampai 30 hari.")
        return days

    def validate_stock(self, value):
        if isinstance(value, bool) or not (
            isinstance(value, int) or isinstance(value, str) and value.isdigit()
        ):
            raise ApiError("Stok harus berupa bilangan bulat.")
        try:
            stock = int(value)
        except (ValueError, TypeError):
            raise ApiError("Stok harus berupa bilangan bulat.")
        if stock < 0:
            raise ApiError("Stok tidak boleh kurang dari nol.")
        return stock

    def validate_book_status(self, status):
        if status not in ("Tersedia", "Dipinjam", "Kosong"):
            raise ApiError("Status buku tidak valid.")

    def do_PUT(self):
        try:
            self.current_user("admin")
            path = unquote(urlparse(self.path).path)
            match = re.fullmatch(r"/api/books/([^/]+)", path)
            if not match:
                return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
            data = self.read_json()
            self.require_fields(data, ("isbn", "title", "author", "category", "status"))
            self.validate_book_status(data["status"])
            stock = self.validate_stock(data.get("stock"))
            with connect() as db:
                cursor = db.execute(
                    """UPDATE books SET isbn = ?, title = ?, author = ?, category = ?, status = ?, stock = ?
                       WHERE id = ?""",
                    (data["isbn"].strip(), data["title"].strip(), data["author"].strip(), data["category"].strip(), data["status"], stock, match.group(1)),
                )
                if not cursor.rowcount:
                    raise ApiError("Buku tidak ditemukan.", 404)
            self.send_json({"success": True})
        except ApiError as error:
            self.send_json({"error": error.message}, error.status)
        except sqlite3.IntegrityError:
            self.send_json({"error": "ISBN sudah digunakan oleh buku lain."}, 409)
        except Exception as error:
            print(f"API error: {error}")
            self.send_json({"error": "Terjadi kesalahan pada server."}, 500)

    def do_DELETE(self):
        try:
            self.current_user("admin")
            path = unquote(urlparse(self.path).path)
            match = re.fullmatch(r"/api/books/([^/]+)", path)
            if not match:
                return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
            with connect() as db:
                cursor = db.execute("DELETE FROM books WHERE id = ?", (match.group(1),))
                if not cursor.rowcount:
                    raise ApiError("Buku tidak ditemukan.", 404)
            self.send_json({"success": True})
        except ApiError as error:
            self.send_json({"error": error.message}, error.status)
        except sqlite3.IntegrityError:
            self.send_json({"error": "Buku tidak dapat dihapus karena memiliki riwayat transaksi."}, 409)
        except Exception as error:
            print(f"API error: {error}")
            self.send_json({"error": "Terjadi kesalahan pada server."}, 500)

    def do_PATCH(self):
        try:
            self.current_user("admin")
            path = unquote(urlparse(self.path).path)
            match = re.fullmatch(r"/api/requests/([^/]+)", path)
            if not match:
                return self.send_json({"error": "Endpoint tidak ditemukan."}, 404)
            data = self.read_json()
            if data.get("status") not in ("Disetujui", "Ditolak"):
                raise ApiError("Status permintaan tidak valid.")
            request_id = match.group(1)
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                request = db.execute(
                    "SELECT * FROM loan_requests WHERE id = ? AND status = 'Menunggu'",
                    (request_id,),
                ).fetchone()
                if not request:
                    raise ApiError("Permintaan tidak ditemukan atau sudah diproses.", 404)
                if data["status"] == "Disetujui":
                    book = db.execute("SELECT * FROM books WHERE id = ?", (request["book_id"],)).fetchone()
                    if not book or book["stock"] <= 0 or book["status"] == "Kosong":
                        raise ApiError("Stok buku sudah habis; permintaan tidak dapat dikonfirmasi.", 409)
                    loan_date = date.today()
                    due_date = loan_date + timedelta(days=request["loan_days"])
                    db.execute(
                        """INSERT INTO loans
                           (id, member_id, book_id, loan_date, due_date, loan_days, status, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, 'Aktif', ?)""",
                        (make_loan_id(), request["member_id"], request["book_id"], loan_date.isoformat(), due_date.isoformat(), request["loan_days"], datetime.now(timezone.utc).isoformat()),
                    )
                    remaining = book["stock"] - 1
                    db.execute(
                        "UPDATE books SET stock = ?, status = ? WHERE id = ?",
                        (remaining, "Kosong" if remaining == 0 else "Dipinjam", request["book_id"]),
                    )
                db.execute(
                    "UPDATE loan_requests SET status = ?, resolved_at = ? WHERE id = ?",
                    (data["status"], datetime.now(timezone.utc).isoformat(), request_id),
                )
            self.send_json({"success": True})
        except ApiError as error:
            self.send_json({"error": error.message}, error.status)
        except sqlite3.IntegrityError:
            self.send_json({"error": "Data transaksi terkait tidak valid."}, 409)
        except Exception as error:
            print(f"API error: {error}")
            self.send_json({"error": "Terjadi kesalahan pada server."}, 500)


if __name__ == "__main__":
    initialize_database()
    host = os.environ.get("ELIBRARY_HOST", "127.0.0.1")
    port = int(os.environ.get("ELIBRARY_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), LibraryHandler)
    print(f"E-Library berjalan di http://{host}:{port}")
    print("Akun demo admin: admin@perpus.id / admin123")
    print("Akun demo anggota: nadia@perpus.id / anggota123")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        server.server_close()
