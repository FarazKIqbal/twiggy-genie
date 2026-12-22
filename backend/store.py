"""One transactional document per diner. Catalog data is read-only and versioned with the app."""

import hashlib
import os
import secrets
import time
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import (
    JSON,
    Column,
    Float,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)
from sqlalchemy.pool import NullPool

load_dotenv()
url = os.getenv("DATABASE_URL")
if not url and os.getenv("VERCEL"):
    raise RuntimeError(
        "Configure DATABASE_URL with a persistent database before deploying."
    )
if not url:
    data_dir = Path(__file__).resolve().parent / "data"
    data_dir.mkdir(exist_ok=True)
    url = "sqlite:///" + (data_dir / "twiggy.db").as_posix()
if url.startswith(("postgres://", "postgresql://")):
    url = "postgresql+psycopg://" + url.split("://", 1)[1]
local = url.startswith("sqlite")
engine = create_engine(
    url, **({"connect_args": {"timeout": 15}} if local else {"poolclass": NullPool})
)
meta = MetaData()
users = Table(
    "twiggy_diners",
    meta,
    Column("id", String(64), primary_key=True),
    Column("email", String(254), unique=True),
    Column("password_hash", String(255)),
    Column("state", JSON, nullable=False),
)
sessions = Table(
    "twiggy_sessions",
    meta,
    Column("digest", String(64), primary_key=True),
    Column("uid", String(64), nullable=False, index=True),
    Column("expires", Float, nullable=False),
)


def init():
    with engine.begin() as db:
        if not local:
            db.exec_driver_sql("SELECT pg_advisory_xact_lock(86752144)")
        meta.create_all(db)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(db, uid):
    token = secrets.token_urlsafe(32)
    db.execute(
        sessions.insert().values(
            digest=digest(token), uid=uid, expires=time.time() + 7 * 86400
        )
    )
    return token


def create(profile, password_hash=None):
    uid = secrets.token_hex(16)
    state = {"profile": profile, "items": {}, "version": 0, "orders": [], "memory": {}}
    with engine.begin() as db:
        db.execute(
            users.insert().values(
                id=uid,
                email=profile.get("email"),
                password_hash=password_hash,
                state=state,
            )
        )
        return issue(db, uid)


def identify(token):
    if not token or len(token) > 200:
        return None
    with engine.connect() as db:
        return db.scalar(
            select(sessions.c.uid).where(
                sessions.c.digest == digest(token), sessions.c.expires > time.time()
            )
        )


@contextmanager
def transaction(uid, write=True):
    with engine.begin() as db:
        if local and write:
            db.exec_driver_sql("BEGIN IMMEDIATE")
        q = select(users.c.state).where(users.c.id == uid)
        state = db.execute(q.with_for_update() if write else q).scalar_one()
        yield state
        if write:
            db.execute(users.update().where(users.c.id == uid).values(state=state))
