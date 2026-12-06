"""Accounts: argon2 password hashing, JWT in an httpOnly cookie, simple login rate limit."""
from __future__ import annotations

import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .config import backend_settings as cfg
from .db import User
from .events import log_event
from .schemas import UTCDateTime

_ph = PasswordHasher()
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# verified against when the email is unknown, so both cases take the same time
_DUMMY_HASH = _ph.hash("not-a-real-password")


# ------------------------------------------------------------------ schemas
class RegisterReq(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(min_length=1, max_length=120)
    doctor_gender: Literal["male", "female"]

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL.match(v):
            raise ValueError("not a valid email address")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name is required")
        return v


class LoginReq(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=200)


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    doctor_gender: Literal["male", "female"]
    created_at: UTCDateTime


class OkOut(BaseModel):
    ok: bool = True


def user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, name=u.name, doctor_gender=u.doctor_gender, created_at=u.created_at)


# ------------------------------------------------------------------ rate limit
class LoginLimiter:
    """At most N failed logins per (IP, email) and per IP within a time window. In memory, per process."""

    def __init__(self, max_failures: int, window_s: int):
        self.max, self.window = max_failures, window_s
        self._fails: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _keys(self, ip: str, email: str) -> list[str]:
        return [f"{ip}|{email}", f"{ip}|*"]

    def _prune(self, q: deque[float], now: float) -> None:
        while q and now - q[0] > self.window:
            q.popleft()

    def retry_after(self, ip: str, email: str) -> int:
        now = time.monotonic()
        with self._lock:
            worst = 0
            for k, limit in zip(self._keys(ip, email), (self.max, self.max * 4)):
                q = self._fails[k]
                self._prune(q, now)
                if len(q) >= limit:
                    worst = max(worst, int(self.window - (now - q[0])) + 1)
            return worst

    def fail(self, ip: str, email: str) -> None:
        now = time.monotonic()
        with self._lock:
            for k in self._keys(ip, email):
                self._fails[k].append(now)

    def success(self, ip: str, email: str) -> None:
        with self._lock:
            self._fails.pop(f"{ip}|{email}", None)


# ------------------------------------------------------------------ tokens / cookie
def make_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": user_id, "iat": now, "exp": now + timedelta(days=cfg.jwt_days)}, cfg.secret(), "HS256")


def set_login_cookie(resp: Response, user_id: str) -> None:
    resp.set_cookie(
        cfg.cookie_name, make_token(user_id), max_age=cfg.jwt_days * 86400, httponly=True,
        secure=cfg.cookie_secure, samesite="lax", path="/",
    )


def clear_login_cookie(resp: Response) -> None:
    resp.delete_cookie(cfg.cookie_name, path="/", httponly=True, secure=cfg.cookie_secure, samesite="lax")


def current_user(request: Request) -> User:
    """FastAPI dependency: the logged-in user, or 401."""
    token = request.cookies.get(cfg.cookie_name)
    if not token:
        raise HTTPException(401, "Not logged in")
    try:
        data = jwt.decode(token, cfg.secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Session expired, please log in again")
    with request.app.state.sf() as db:
        user = db.get(User, data.get("sub"))
    if user is None:
        raise HTTPException(401, "Not logged in")
    return user


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ------------------------------------------------------------------ routes
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201,
             responses={409: {"description": "Email already registered"}})
def register(req: RegisterReq, request: Request, response: Response):
    sf = request.app.state.sf
    user = User(email=req.email, password_hash=_ph.hash(req.password), name=req.name, doctor_gender=req.doctor_gender)
    try:
        with sf() as db, db.begin():
            db.add(user)
    except IntegrityError:
        raise HTTPException(409, "This email is already registered")
    set_login_cookie(response, user.id)
    log_event(sf, user.id, "auth", None, "register", {"email": req.email})
    return user_out(user)


@router.post("/login", response_model=UserOut,
             responses={401: {"description": "Wrong email or password"}, 429: {"description": "Too many attempts"}})
def login(req: LoginReq, request: Request, response: Response):
    sf, limiter = request.app.state.sf, request.app.state.login_limiter
    email, ip = req.email.strip().lower(), _ip(request)
    wait = limiter.retry_after(ip, email)
    if wait:
        raise HTTPException(429, f"Too many failed logins. Try again in {wait} seconds.",
                            headers={"Retry-After": str(wait)})
    with sf() as db:
        user = db.scalar(select(User).where(User.email == email))
    try:
        _ph.verify(user.password_hash if user else _DUMMY_HASH, req.password)
        ok = user is not None
    except (VerificationError, InvalidHashError):
        ok = False
    if not ok:
        limiter.fail(ip, email)
        log_event(sf, user.id if user else None, "auth", None, "login_failed", {"email": email}, 401)
        raise HTTPException(401, "Wrong email or password")
    limiter.success(ip, email)
    if _ph.check_needs_rehash(user.password_hash):
        with sf() as db, db.begin():
            db.get(User, user.id).password_hash = _ph.hash(req.password)
    set_login_cookie(response, user.id)
    log_event(sf, user.id, "auth", None, "login", {"email": email})
    return user_out(user)


@router.post("/logout", response_model=OkOut)
def logout(request: Request, response: Response):
    clear_login_cookie(response)
    return OkOut()


@router.get("/me", response_model=UserOut, responses={401: {"description": "Not logged in"}})
def me(user: User = Depends(current_user)):
    return user_out(user)
