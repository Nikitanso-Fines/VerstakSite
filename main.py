import hashlib
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(title="Verstak.ru Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "storage"
SKINS_DIR = STORAGE_DIR / "skins"
MODPACK_DIR = STORAGE_DIR / "modpack"
LAUNCHER_DIR = STORAGE_DIR / "launcher"
STATIC_DIR = BASE_DIR / "static"
DB_PATH = BASE_DIR / "verstak.db"

for d in (SKINS_DIR, MODPACK_DIR / "mods", MODPACK_DIR / "config", LAUNCHER_DIR, STATIC_DIR):
    d.mkdir(parents=True, exist_ok=True)

ADMIN_ROLES = {"Создатель", "Тех. админ"}
PLAYER_ROLES = {"Игрок", "Создатель", "Тех. админ"}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'Участник',
            approved INTEGER NOT NULL DEFAULT 0,
            reg_ip TEXT NOT NULL,
            token TEXT,
            created_at TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            age TEXT NOT NULL,
            discord TEXT NOT NULL,
            rp_experience TEXT NOT NULL,
            character_story TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'На рассмотрении',
            admin_comment TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS forum_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            author TEXT NOT NULL,
            author_role TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Открыта',
            created_at TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS forum_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            author TEXT NOT NULL,
            author_role TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            subject TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Открыт',
            created_at TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS ticket_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER NOT NULL,
            author TEXT NOT NULL,
            author_role TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS news (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()


init_db()


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def get_user_by_token(authorization: Optional[str]):
    if not authorization:
        return None
    token = authorization.replace("Bearer ", "").strip()
    if not token:
        return None
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE token = ?", (token,)).fetchone()
    conn.close()
    return user


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class ApplicationRegisterModel(BaseModel):
    username: str
    email: str
    password: str
    age: str
    discord: str
    rp_experience: str
    character_story: str


class LoginModel(BaseModel):
    username: str
    password: str


class ReviewApplicationModel(BaseModel):
    application_id: int
    decision: str
    comment: str = ""


class RoleChangeModel(BaseModel):
    username: str
    role: str


class ForumPostModel(BaseModel):
    title: str
    body: str


class CommentModel(BaseModel):
    message: str


class TicketModel(BaseModel):
    subject: str
    message: str


class StatusUpdateModel(BaseModel):
    status: str


class NewsModel(BaseModel):
    title: str
    body: str


@app.get("/", response_class=HTMLResponse)
def read_index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return index_file.read_text(encoding="utf-8")
    return "<h1>Verstak.ru API работает</h1>"


@app.post("/api/applications/apply")
def apply_and_register(data: ApplicationRegisterModel, request: Request):
    username = data.username.strip()
    email = data.email.strip().lower()
    if len(username) < 3 or len(username) > 20:
        raise HTTPException(status_code=400, detail="Никнейм должен быть от 3 до 20 символов")
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Укажите корректный адрес электронной почты")
    if len(data.password) < 4:
        raise HTTPException(status_code=400, detail="Пароль должен содержать минимум 4 символа")
    if len(data.character_story.strip()) < 10:
        raise HTTPException(status_code=400, detail="Заполните историю персонажа (минимум 10 символов)")

    ip = get_client_ip(request)
    is_creator = username.lower() == "nikitanso"
    conn = get_db()

    if not is_creator:
        ip_exists = conn.execute("SELECT id FROM users WHERE reg_ip = ? AND lower(username) != 'nikitanso'", (ip,)).fetchone()
        if ip_exists:
            conn.close()
            raise HTTPException(status_code=400, detail="С одного IP-адреса разрешён только один аккаунт")

    exists = conn.execute("SELECT id FROM users WHERE lower(username) = lower(?) OR email = ?", (username, email)).fetchone()
    if exists:
        conn.close()
        raise HTTPException(status_code=400, detail="Этот никнейм или почта уже зарегистрированы")

    role = "Создатель" if is_creator else "Участник"
    approved = 1 if is_creator else 0
    app_status = "Одобрена" if is_creator else "На рассмотрении"
    token = secrets.token_hex(24)
    now = datetime.now().strftime("%d.%m.%Y %H:%M")

    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (username, email, password_hash, role, approved, reg_ip, token, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (username, email, hash_password(data.password), role, approved, ip, token, now),
    )
    user_id = cur.lastrowid
    cur.execute(
        "INSERT INTO applications (user_id, username, age, discord, rp_experience, character_story, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, username, data.age.strip(), data.discord.strip(), data.rp_experience.strip(), data.character_story.strip(), app_status, now),
    )
    conn.commit()
    conn.close()
    return {
        "success": True,
        "username": username,
        "email": email,
        "role": role,
        "approved": bool(approved),
        "token": token,
    }


@app.post("/api/auth/login")
def launcher_login(data: LoginModel):
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE lower(username) = lower(?) OR lower(email) = lower(?)",
        (data.username.strip(), data.username.strip()),
    ).fetchone()
    if not user or user["password_hash"] != hash_password(data.password):
        conn.close()
        return {"success": False, "message": "Неверный логин или пароль"}

    if user["role"] not in PLAYER_ROLES and user["approved"] == 0:
        conn.close()
        return {"success": False, "message": "Ваша анкета ещё не одобрена. Ожидайте выдачи роли «Игрок»."}

    token = user["token"] or secrets.token_hex(24)
    conn.execute("UPDATE users SET token = ? WHERE id = ?", (token, user["id"]))
    conn.commit()
    conn.close()
    return {"success": True, "username": user["username"], "role": user["role"], "token": token}


@app.post("/api/site/login")
def site_login(data: LoginModel):
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE lower(username) = lower(?) OR lower(email) = lower(?)",
        (data.username.strip(), data.username.strip()),
    ).fetchone()
    if not user or user["password_hash"] != hash_password(data.password):
        conn.close()
        raise HTTPException(status_code=401, detail="Неверный логин/почта или пароль")

    token = user["token"] or secrets.token_hex(24)
    conn.execute("UPDATE users SET token = ? WHERE id = ?", (token, user["id"]))
    conn.commit()
    conn.close()
    return {
        "success": True,
        "username": user["username"],
        "email": user["email"],
        "role": user["role"],
        "approved": bool(user["approved"]),
        "token": token,
    }


@app.get("/api/me")
def get_me(authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Не авторизован")
    return {
        "username": user["username"],
        "email": user["email"],
        "role": user["role"],
        "approved": bool(user["approved"]),
    }


@app.get("/api/members")
def list_members():
    conn = get_db()
    rows = conn.execute("SELECT username, role, approved, created_at FROM users ORDER BY id ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.delete("/api/members/{username}")
def delete_member(username: str, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] != "Создатель":
        raise HTTPException(status_code=403, detail="Удалять участников может только Создатель")
    if username.lower() == "nikitanso":
        raise HTTPException(status_code=400, detail="Нельзя удалить аккаунт Создателя")
    conn = get_db()
    target = conn.execute("SELECT id FROM users WHERE lower(username) = lower(?)", (username.strip(),)).fetchone()
    if target:
        conn.execute("DELETE FROM applications WHERE user_id = ?", (target["id"],))
        conn.execute("DELETE FROM tickets WHERE user_id = ?", (target["id"],))
        conn.execute("DELETE FROM users WHERE id = ?", (target["id"],))
    conn.commit()
    conn.close()
    return {"success": True}


@app.get("/api/applications")
def list_applications(authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Не авторизован")
    conn = get_db()
    if user["role"] in ADMIN_ROLES:
        rows = conn.execute("SELECT * FROM applications ORDER BY id DESC").fetchall()
    else:
        rows = conn.execute("SELECT * FROM applications WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/applications/review")
def review_application(data: ReviewApplicationModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Доступно только Тех. админу и Создателю")

    conn = get_db()
    app_row = conn.execute("SELECT * FROM applications WHERE id = ?", (data.application_id,)).fetchone()
    if not app_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Заявка не найдена")

    if data.decision == "approve":
        conn.execute("UPDATE applications SET status = 'Одобрена', admin_comment = ? WHERE id = ?", (data.comment.strip(), data.application_id))
        conn.execute("UPDATE users SET approved = 1, role = CASE WHEN role = 'Участник' THEN 'Игрок' ELSE role END WHERE id = ?", (app_row["user_id"],))
    else:
        conn.execute("UPDATE applications SET status = 'Отклонена', admin_comment = ? WHERE id = ?", (data.comment.strip(), data.application_id))
    conn.commit()
    conn.close()
    return {"success": True}


@app.delete("/api/applications/{app_id}")
def delete_application(app_id: int, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Не авторизован")
    conn = get_db()
    row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    if row["user_id"] != user["id"] and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=403, detail="Нет прав на удаление")
    conn.execute("DELETE FROM applications WHERE id = ?", (app_id,))
    conn.commit()
    conn.close()
    return {"success": True}


@app.post("/api/admin/role")
def change_role(data: RoleChangeModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] != "Создатель":
        raise HTTPException(status_code=403, detail="Выдавать роли может только Создатель")
    if data.role not in {"Участник", "Игрок", "Тех. админ", "Создатель"}:
        raise HTTPException(status_code=400, detail="Недопустимая роль")

    approved = 0 if data.role == "Участник" else 1
    conn = get_db()
    conn.execute("UPDATE users SET role = ?, approved = ? WHERE lower(username) = lower(?)", (data.role, approved, data.username.strip()))
    conn.commit()
    conn.close()
    return {"success": True}


@app.get("/api/forum")
def get_forum(authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Форум доступен только игрокам")
    conn = get_db()
    posts = conn.execute("SELECT * FROM forum_posts ORDER BY id DESC").fetchall()
    result = []
    for p in posts:
        item = dict(p)
        comments = conn.execute("SELECT * FROM forum_comments WHERE post_id = ? ORDER BY id ASC", (p["id"],)).fetchall()
        item["comments"] = [dict(c) for c in comments]
        result.append(item)
    conn.close()
    return result


@app.post("/api/forum")
def create_forum_post(data: ForumPostModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Доступно только игрокам")
    if not data.title.strip() or not data.body.strip():
        raise HTTPException(status_code=400, detail="Заполните название и описание темы")
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    conn = get_db()
    conn.execute("INSERT INTO forum_posts (author, author_role, title, body, status, created_at) VALUES (?, ?, ?, ?, 'Открыта', ?)",
                 (user["username"], user["role"], data.title.strip(), data.body.strip(), now))
    conn.commit()
    conn.close()
    return {"success": True}


@app.post("/api/forum/{post_id}/status")
def set_forum_status(post_id: int, data: StatusUpdateModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Не авторизован")
    conn = get_db()
    post = conn.execute("SELECT * FROM forum_posts WHERE id = ?", (post_id,)).fetchone()
    if not post:
        conn.close()
        raise HTTPException(status_code=404, detail="Тема не найдена")
    if post["author"].lower() != user["username"].lower() and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=403, detail="Закрыть тему может только автор или администрация")
    conn.execute("UPDATE forum_posts SET status = ? WHERE id = ?", (data.status, post_id))
    conn.commit()
    conn.close()
    return {"success": True}


@app.delete("/api/forum/{post_id}")
def delete_forum_post(post_id: int, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Не авторизован")
    conn = get_db()
    post = conn.execute("SELECT * FROM forum_posts WHERE id = ?", (post_id,)).fetchone()
    if not post:
        conn.close()
        raise HTTPException(status_code=404, detail="Тема не найдена")
    if post["author"].lower() != user["username"].lower() and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=403, detail="Удалить тему может только автор или администрация")
    conn.execute("DELETE FROM forum_comments WHERE post_id = ?", (post_id,))
    conn.execute("DELETE FROM forum_posts WHERE id = ?", (post_id,))
    conn.commit()
    conn.close()
    return {"success": True}


@app.post("/api/forum/{post_id}/comment")
def add_forum_comment(post_id: int, data: CommentModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Доступно только игрокам")
    if not data.message.strip():
        raise HTTPException(status_code=400, detail="Введите сообщение")
    conn = get_db()
    post = conn.execute("SELECT * FROM forum_posts WHERE id = ?", (post_id,)).fetchone()
    if not post:
        conn.close()
        raise HTTPException(status_code=404, detail="Тема не найдена")
    if post["status"] == "Закрыта" and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=400, detail="Тема закрыта для новых сообщений")
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    conn.execute("INSERT INTO forum_comments (post_id, author, author_role, message, created_at) VALUES (?, ?, ?, ?, ?)",
                 (post_id, user["username"], user["role"], data.message.strip(), now))
    conn.commit()
    conn.close()
    return {"success": True}


@app.delete("/api/forum/comment/{comment_id}")
def delete_forum_comment(comment_id: int, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Не авторизован")
    conn = get_db()
    c = conn.execute("SELECT * FROM forum_comments WHERE id = ?", (comment_id,)).fetchone()
    if not c:
        conn.close()
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    if c["author"].lower() != user["username"].lower() and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=403, detail="Нет прав на удаление")
    conn.execute("DELETE FROM forum_comments WHERE id = ?", (comment_id,))
    conn.commit()
    conn.close()
    return {"success": True}


@app.get("/api/tickets")
def get_tickets(authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Доступно только игрокам")
    conn = get_db()
    if user["role"] in ADMIN_ROLES:
        rows = conn.execute("SELECT * FROM tickets ORDER BY id DESC").fetchall()
    else:
        rows = conn.execute("SELECT * FROM tickets WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()
    result = []
    for t in rows:
        item = dict(t)
        msgs = conn.execute("SELECT * FROM ticket_messages WHERE ticket_id = ? ORDER BY id ASC", (t["id"],)).fetchall()
        item["messages"] = [dict(m) for m in msgs]
        result.append(item)
    conn.close()
    return result


@app.post("/api/tickets")
def create_ticket(data: TicketModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Доступно только игрокам")
    if not data.subject.strip() or not data.message.strip():
        raise HTTPException(status_code=400, detail="Укажите название и описание проблемы")
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    conn = get_db()
    cur = conn.cursor()
    cur.execute("INSERT INTO tickets (user_id, username, subject, message, status, created_at) VALUES (?, ?, ?, ?, 'Открыт', ?)",
                (user["id"], user["username"], data.subject.strip(), data.message.strip(), now))
    ticket_id = cur.lastrowid
    cur.execute("INSERT INTO ticket_messages (ticket_id, author, author_role, message, created_at) VALUES (?, ?, ?, ?, ?)",
                (ticket_id, user["username"], user["role"], data.message.strip(), now))
    conn.commit()
    conn.close()
    return {"success": True}


@app.post("/api/tickets/{ticket_id}/message")
def add_ticket_message(ticket_id: int, data: CommentModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Не авторизован")
    conn = get_db()
    ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if not ticket:
        conn.close()
        raise HTTPException(status_code=404, detail="Обращение не найдено")
    if ticket["user_id"] != user["id"] and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=403, detail="Нет доступа к этому обращению")
    if ticket["status"] == "Закрыт" and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=400, detail="Тикет закрыт. Обратитесь к администрации или создайте новый.")
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    conn.execute("INSERT INTO ticket_messages (ticket_id, author, author_role, message, created_at) VALUES (?, ?, ?, ?, ?)",
                 (ticket_id, user["username"], user["role"], data.message.strip(), now))
    conn.commit()
    conn.close()
    return {"success": True}


@app.delete("/api/tickets/message/{msg_id}")
def delete_ticket_message(msg_id: int, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Не авторизован")
    conn = get_db()
    m = conn.execute("SELECT * FROM ticket_messages WHERE id = ?", (msg_id,)).fetchone()
    if not m:
        conn.close()
        raise HTTPException(status_code=404, detail="Сообщение не найдено")
    if m["author"].lower() != user["username"].lower() and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=403, detail="Нет прав на удаление")
    conn.execute("DELETE FROM ticket_messages WHERE id = ?", (msg_id,))
    conn.commit()
    conn.close()
    return {"success": True}


@app.post("/api/tickets/{ticket_id}/status")
def set_ticket_status(ticket_id: int, data: StatusUpdateModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Не авторизован")
    conn = get_db()
    ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if not ticket:
        conn.close()
        raise HTTPException(status_code=404, detail="Обращение не найдено")
    if ticket["user_id"] != user["id"] and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=403, detail="Нет прав на изменение статуса")
    conn.execute("UPDATE tickets SET status = ? WHERE id = ?", (data.status, ticket_id))
    conn.commit()
    conn.close()
    return {"success": True}


@app.delete("/api/tickets/{ticket_id}")
def delete_ticket(ticket_id: int, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in PLAYER_ROLES:
        raise HTTPException(status_code=403, detail="Не авторизован")
    conn = get_db()
    ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if not ticket:
        conn.close()
        raise HTTPException(status_code=404, detail="Обращение не найдено")
    if ticket["user_id"] != user["id"] and user["role"] not in ADMIN_ROLES:
        conn.close()
        raise HTTPException(status_code=403, detail="Нет прав на удаление")
    conn.execute("DELETE FROM ticket_messages WHERE ticket_id = ?", (ticket_id,))
    conn.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
    conn.commit()
    conn.close()
    return {"success": True}


@app.post("/api/skin/upload")
async def upload_skin(file: UploadFile = File(...), authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Не авторизован")
    content = await file.read()
    target = SKINS_DIR / f"{user['username']}.png"
    target.write_bytes(content)
    return {"success": True}


@app.post("/api/skin/upload_raw")
async def upload_skin_raw(request: Request, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Не авторизован")
    content = await request.body()
    target = SKINS_DIR / f"{user['username']}.png"
    target.write_bytes(content)
    return {"success": True}


@app.get("/api/skin/{username}")
def get_skin(username: str):
    clean = Path(username).name
    if clean.endswith(".png"):
        clean = clean[:-4]
    for f in SKINS_DIR.glob("*.png"):
        if f.stem.lower() == clean.lower():
            return FileResponse(f, media_type="image/png")
    raise HTTPException(status_code=404, detail="Скин не найден")


@app.get("/api/news")
def get_news():
    conn = get_db()
    rows = conn.execute("SELECT id, title, body, created_at as date FROM news ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/news")
def add_news(data: NewsModel, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    now = datetime.now().strftime("%d.%m.%Y")
    conn = get_db()
    conn.execute("INSERT INTO news (title, body, created_at) VALUES (?, ?, ?)", (data.title.strip(), data.body.strip(), now))
    conn.commit()
    conn.close()
    return {"success": True}


@app.delete("/api/news/{news_id}")
def delete_news(news_id: int, authorization: Optional[str] = Header(default=None)):
    user = get_user_by_token(authorization)
    if not user or user["role"] not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    conn = get_db()
    conn.execute("DELETE FROM news WHERE id = ?", (news_id,))
    conn.commit()
    conn.close()
    return {"success": True}


@app.get("/api/modpack/manifest")
def modpack_manifest():
    files = []
    for path in MODPACK_DIR.rglob("*"):
        if path.is_file():
            rel = path.relative_to(MODPACK_DIR).as_posix()
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            files.append({"path": rel, "sha256": sha, "size": path.stat().st_size})
    return {"files": files}


@app.get("/api/modpack/download/{file_path:path}")
def modpack_download(file_path: str):
    target = (MODPACK_DIR / file_path).resolve()
    if not str(target).startswith(str(MODPACK_DIR.resolve())) or not target.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден")
    return FileResponse(target)


@app.get("/api/launcher/download")
def download_launcher():
    for ext in ("*.exe", "*.jar"):
        found = list(LAUNCHER_DIR.glob(ext))
        if found:
            return FileResponse(found[0], filename=found[0].name)
    raise HTTPException(status_code=404, detail="Файл лаунчера ещё не загружен в storage/launcher")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
