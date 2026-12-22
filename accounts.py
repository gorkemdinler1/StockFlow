"""Session management and role checks for StockFlow's single-origin UI."""

import hashlib
import os
import secrets
import sqlite3
import time
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.middleware.trustedhost import TrustedHostMiddleware

Role = Literal["admin", "warehouse", "sales", "viewer"]
PERMISSIONS = {
    "admin": [
        "product",
        "receive",
        "order",
        "shipped",
        "cancelled",
        "users",
        "export",
        "transfer",
        "manage_sites",
        "finance",
        "billing",
    ],
    "warehouse": ["product", "receive", "shipped", "transfer"],
    "sales": ["order", "cancelled", "billing"],
    "viewer": [],
}
COOKIE = "stockflow_session"
LIFETIME = 8 * 3600
HASH = PasswordHasher()
DUMMY = HASH.hash(secrets.token_urlsafe(32))


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,32}$")
    password: SecretStr = Field(min_length=1, max_length=128)


class Setup(Login):
    code: SecretStr = Field(min_length=1, max_length=128)


class NewUser(Login):
    role: Role


class EditUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role
    active: bool = Field(strict=True)
    password: SecretStr | None = Field(default=None, max_length=128)


class ChangePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: SecretStr = Field(max_length=128)
    password: SecretStr = Field(max_length=128)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def new_code(db):
    if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        raise ValueError("Yönetici hesabı zaten oluşturuldu.")
    code = secrets.token_urlsafe(20)
    db.execute("DELETE FROM setup_code")
    db.execute(
        "INSERT INTO setup_code VALUES(?,?)", (digest(code), int(time.time()) + 600)
    )
    return code


def password_hash(password):
    value = password.get_secret_value()
    if len(value) < 12 or not value.strip():
        raise HTTPException(422, "Parola 12–128 karakter olmalı.")
    return HASH.hash(value)


def valid(stored, password):
    try:
        return HASH.verify(stored, password.get_secret_value())
    except VerificationError:
        return False


def identity(db, request, permission=None):
    cookie = request.cookies.get(COOKIE, "")
    row = db.execute(
        """SELECT u.id, u.username, u.role, s.expires FROM sessions s
          JOIN users u ON u.id=s.user_id WHERE s.digest=? AND s.expires>? AND u.active=1""",
        (digest(cookie), int(time.time())),
    ).fetchone()
    if not row:
        raise HTTPException(401, "Lütfen giriş yapın.")
    rights = PERMISSIONS[row["role"]]
    if permission and permission not in rights:
        raise HTTPException(403, "Bu işlem için yetkiniz yok.")
    return dict(row, permissions=rights, remaining=row["expires"] - int(time.time()))


def create(db, item, role):
    try:
        return db.execute(
            "INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
            (item.username, password_hash(item.password), role),
        ).lastrowid
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Bu kullanıcı adı zaten kayıtlı.") from exc


def issue(db, request, response, uid):
    token = secrets.token_urlsafe(32)
    db.execute(
        "DELETE FROM sessions WHERE expires<=? OR digest=?",
        (int(time.time()), digest(request.cookies.get(COOKIE, ""))),
    )
    db.execute(
        "INSERT INTO sessions VALUES(?,?,?)",
        (digest(token), uid, int(time.time()) + LIFETIME),
    )
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        max_age=LIFETIME,
    )
    return {"ok": True}


def throttle(db, request):
    now = int(time.time())
    host = request.client.host if request.client else "local"
    db.execute("DELETE FROM failures WHERE at<=?", (now - 60,))
    if (
        db.execute("SELECT count(*) FROM failures WHERE host=?", (host,)).fetchone()[0]
        >= 10
    ):
        raise HTTPException(
            429, "Çok fazla deneme yapıldı. Bir dakika sonra tekrar deneyin."
        )
    return host, now


def install(app, transaction):
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if request.headers.get("X-StockFlow") != "1" or (
                origin and origin != str(request.base_url).rstrip("/")
            ):
                return JSONResponse({"detail": "İstek kaynağı doğrulanamadı."}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Avoid reflecting password inputs in validation responses.
        return JSONResponse({"detail": "Alanları ve değerleri kontrol edin."}, 422)

    @app.get("/health")
    def health():
        with transaction() as db:
            db.execute("SELECT 1 FROM users LIMIT 1")
            return {"status": "ok"}

    @app.get("/api/auth/me")
    def me(request: Request):
        with transaction() as db:
            if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                command = "python accounts.py"
                if os.environ.get("STOCKFLOW_DEMO") == "1":
                    command += " --demo"
                if os.environ.get("STOCKFLOW_COMPOSE") == "1":
                    command = "docker compose exec stockflow " + command
                return {"setup": True, "command": command}
            return identity(db, request)

    @app.post("/api/auth/setup", status_code=201)
    def setup(item: Setup, request: Request, response: Response):
        with transaction(True) as db:
            if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise HTTPException(409, "Kurulum tamamlanmış.")
            attempt = throttle(db, request)
            found = db.execute(
                "SELECT 1 FROM setup_code WHERE digest=? AND expires>?",
                (digest(item.code.get_secret_value()), int(time.time())),
            ).fetchone()
            if found:
                uid = create(db, item, "admin")
                db.execute("DELETE FROM setup_code")
                return issue(db, request, response, uid)
            db.execute("INSERT INTO failures VALUES(?,?)", attempt)
        raise HTTPException(401, "Kurulum kodu yanlış veya süresi dolmuş.")

    @app.post("/api/auth/login")
    def login(item: Login, request: Request, response: Response):
        with transaction(True) as db:
            attempt = throttle(db, request)
            user = db.execute(
                "SELECT * FROM users WHERE username=?", (item.username,)
            ).fetchone()
            if (
                valid(user["password_hash"] if user else DUMMY, item.password)
                and user
                and user["active"]
            ):
                return issue(db, request, response, user["id"])
            db.execute("INSERT INTO failures VALUES(?,?)", attempt)
        raise HTTPException(401, "Kullanıcı adı veya parola hatalı.")

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        with transaction(True) as db:
            db.execute(
                "DELETE FROM sessions WHERE digest=?",
                (digest(request.cookies.get(COOKIE, "")),),
            )
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.post("/api/auth/password")
    def change(item: ChangePassword, request: Request, response: Response):
        with transaction(True) as db:
            uid = identity(db, request)["id"]
            attempt = throttle(db, request)
            stored = db.execute(
                "SELECT password_hash FROM users WHERE id=?", (uid,)
            ).fetchone()[0]
            if valid(stored, item.current):
                db.execute(
                    "UPDATE users SET password_hash=? WHERE id=?",
                    (password_hash(item.password), uid),
                )
                db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
                return issue(db, request, response, uid)
            db.execute("INSERT INTO failures VALUES(?,?)", attempt)
        raise HTTPException(400, "Mevcut parola yanlış.")

    @app.get("/api/users")
    def users(request: Request):
        with transaction() as db:
            identity(db, request, "users")
            return [
                dict(r)
                for r in db.execute(
                    "SELECT id,username,role,active FROM users ORDER BY username"
                )
            ]

    @app.post("/api/users", status_code=201)
    def add(item: NewUser, request: Request):
        with transaction(True) as db:
            identity(db, request, "users")
            return {"id": create(db, item, item.role)}

    @app.put("/api/users/{uid}")
    def update(uid: int, item: EditUser, request: Request):
        with transaction(True) as db:
            actor = identity(db, request, "users")
            if actor["id"] == uid:
                raise HTTPException(
                    409, "Kendi yönetici hesabınızı buradan değiştiremezsiniz."
                )
            if (
                not 0 < uid < 2**63
                or not db.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone()
            ):
                raise HTTPException(404, "Kullanıcı bulunamadı.")
            db.execute(
                "UPDATE users SET active=?,role=? WHERE id=?",
                (item.active, item.role, uid),
            )
            if item.password is not None:
                db.execute(
                    "UPDATE users SET password_hash=? WHERE id=?",
                    (password_hash(item.password), uid),
                )
            db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            return {"ok": True}


if __name__ == "__main__":
    import sys

    if "--demo" in sys.argv:
        import demo

        app = demo.app
    else:
        import app
    app.initialize()
    try:
        with app.transaction(True) as db:
            code = new_code(db)
        print(code)
    except ValueError as exc:
        raise SystemExit(str(exc))
