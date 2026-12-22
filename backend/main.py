"""Twiggy HTTP application. Run with uvicorn backend.main:app."""

import asyncio
import copy
import json
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers

from backend import catalog
from backend import commerce
from backend import genie
from backend import store
from backend.protocol import conversation, invoke, mcp, principal

passwords = PasswordHasher()
log = logging.getLogger("twiggy")
transport = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    await run_in_threadpool(store.init)
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        store.engine.dispose()


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
app.router.routes.extend(transport.routes)
PUBLIC = {"/api/login", "/api/signup", "/api/eval/token", "/api/health"}


class Auth:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith(("/api/", "/mcp")):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin and urlsplit(origin).netloc != headers.get("host"):
            return await JSONResponse({"detail": "Origin denied"}, 403)(
                scope, receive, send
            )
        if path in PUBLIC:
            return await self.app(scope, receive, send)
        scheme, _, token = headers.get("authorization", "").partition(" ")
        uid = (
            await run_in_threadpool(store.identify, token)
            if scheme.lower() == "bearer"
            else None
        )
        if not uid:
            return await JSONResponse(
                {"detail": "Valid bearer token required"},
                401,
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
        key = principal.set(uid)
        try:
            await self.app(scope, receive, send)
        finally:
            principal.reset(key)


app.add_middleware(Auth)


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city: str
    diet: Literal["veg", "nonveg", "jain", "eggetarian"]
    allergens: list[str] = Field(default_factory=list, max_length=30)
    budget: int = Field(default=500, ge=0, le=1000000)
    address: str = Field(default="", max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    weekly_budget: int | None = Field(default=None, ge=7, le=7000000)

    @field_validator("city")
    @classmethod
    def check_city(cls, value):
        name = value.strip().title()
        if name not in catalog.cities:
            raise ValueError("Unsupported city")
        return name

    @field_validator("allergens")
    @classmethod
    def check_allergens(cls, values):
        return sorted({catalog.normal(x) for x in values if x.strip()})

    @model_validator(mode="after")
    def coordinates(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Provide both coordinates")
        return self


class Credentials(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)


class Signup(Profile, Credentials):
    pass


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "restaurants": len(catalog.restaurants),
        "dishes": len(catalog.dishes),
    }


@app.post("/api/eval/token")
def token(profile: Profile):
    data = profile.model_dump()
    data.update(weekly_budget=None, email=None)
    return {"token": store.create(data)}


@app.post("/api/signup")
def signup(body: Signup):
    data = body.model_dump(exclude={"password"})
    data.update(email=body.email.lower(), weekly_budget=None)
    try:
        return {
            "token": store.create(data, passwords.hash(body.password)),
            "profile": data,
        }
    except IntegrityError:
        raise HTTPException(409, "Email already registered")


@app.post("/api/login")
def login(body: Credentials):
    with store.engine.begin() as db:
        u = store.users
        row = (
            db.execute(select(u).where(u.c.email == body.email.lower()))
            .mappings()
            .first()
        )
        if row:
            try:
                passwords.verify(row["password_hash"], body.password)
                return {
                    "token": store.issue(db, row["id"]),
                    "profile": row["state"]["profile"],
                }
            except VerifyMismatchError:
                pass
    raise HTTPException(401, "Invalid email or password")


def snapshot(uid):
    with store.transaction(uid, False) as state:
        return state


@app.get("/api/profile")
def profile():
    return snapshot(principal.get())["profile"]


@app.patch("/api/profile")
def update(patch: dict):
    with store.transaction(principal.get()) as state:
        before = state["profile"]
        fields = {k: v for k, v in before.items() if k != "email"}
        if patch.get("city", before["city"]) != before["city"]:
            fields.update(lat=None, lng=None)
        try:
            current = Profile.model_validate(fields | patch).model_dump()
        except ValidationError as exc:
            raise HTTPException(422, exc.errors()[0]["msg"])
        current["email"] = before.get("email")
        if current["weekly_budget"] != before.get("weekly_budget"):
            commerce.schedule(state, current["weekly_budget"])
        state["profile"] = current
        state["memory"] = {}
        state["items"] = {
            k: n
            for k, n in state["items"].items()
            if not catalog.problem(catalog.dishes[k], current)
        }
        commerce.invalidate(state)
        return current


@app.get("/api/orders")
def orders():
    return {"orders": [commerce.status(o) for o in snapshot(principal.get())["orders"]]}


@app.post("/api/tools/{name}")
async def tools(name: str, args: dict):
    return await invoke(name, args)


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=1500)
    tool_call: object = None


def commit_turn(uid, original, updated):
    # Never hold a DB connection during model inference. A concurrent change wins.
    with store.transaction(uid) as current:
        if current != original:
            return False
        current.update(updated)
        return True


def safe(data):
    return {
        k: v
        for k, v in data.items()
        if k not in {"confirmation_id", "second_confirmation_id"}
    }


async def stream(uid, message, tool_call=None):
    events = asyncio.Queue()

    async def agent():
        original = await run_in_threadpool(snapshot, uid)
        state = copy.deepcopy(original)
        key = conversation.set(state)
        try:

            async def tool(name, args):
                result = await invoke(name, args)
                if name != "place_order":
                    await events.put(
                        dict(
                            type="tool", name=name, args=safe(args), result=safe(result)
                        )
                    )
                else:
                    placements.append(
                        dict(type="tool", name=name, args={}, result=safe(result))
                    )
                return result

            placements = []
            output = await genie.respond(
                message, state["memory"], state["profile"], tool, tool_call
            )
            if not await run_in_threadpool(commit_turn, uid, original, state):
                await events.put(
                    dict(
                        type="error",
                        message="Your cart changed. Review it and try again.",
                    )
                )
                return
            for event in placements:
                await events.put(event)
            for piece in re.findall(r"\S+\s*", output.pop("text")):
                await events.put(dict(type="delta", text=piece))
                await asyncio.sleep(0)
            await events.put(dict(type="done", cart=commerce.cart(state), **output))
        finally:
            conversation.reset(key)

    async def produce():
        try:
            await agent()
        except Exception:
            log.exception("Chat turn failed")
            await events.put(
                dict(
                    type="error",
                    message="Something went wrong. Review your cart before retrying.",
                )
            )
        finally:
            await events.put(None)

    task = asyncio.create_task(produce())
    try:
        while (event := await events.get()) is not None:
            yield json.dumps(event, ensure_ascii=False) + "\n"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@app.post("/api/chat")
async def chat(body: Message):
    return StreamingResponse(
        stream(principal.get(), body.message, body.tool_call),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
