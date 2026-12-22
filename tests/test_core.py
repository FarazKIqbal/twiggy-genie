import os
import tempfile
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

_temp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + _temp.name + "/test.db"
from backend.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def user(c, **patch):
    profile = dict(diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    response = c.post("/api/eval/token", json=profile | patch)
    return {"Authorization": "Bearer " + response.json()["token"]}


def invoke(c, h, name, **args):
    r = c.post("/api/tools/" + name, headers=h, json=args)
    assert r.status_code == 200, r.text
    return r.json()


def test_delhi_menu(client):
    import json
    h = user(client, city="Delhi", budget=300, allergens=[])

    def ask(message):
        response = client.post("/api/chat", headers=h, json={"message":message})
        events = [json.loads(line) for line in response.text.splitlines()]
        assert events[-1]["type"] == "done"
        assert events[-1]["cart"]["items"] == []
        return events[-1]["dishes"]

    first = ask("menu")
    assert len(first) == 3
    assert all(d["price"] <= 300 and d["veg_type"] == "veg" for d in first)
    assert {d["id"] for d in first}.isdisjoint(d["id"] for d in ask("Show more"))
    assert ask("menu dikhao")
    assert ask("show me the menu")
    assert not ask("unicorn menu")


def test_isolation_and_replay(client):
    c = client
    a, b = user(c), user(c)
    assert c.post("/mcp", json={}).status_code == 401
    assert (
        c.post("/mcp", headers={"Authorization": "Bearer bad"}, json={}).status_code
        == 401
    )
    assert not invoke(c, a, "add_to_cart", dish_id="D2103")["ok"]
    assert invoke(c, a, "add_to_cart", dish_id="D2114")["cart"]["total"] == 272
    assert invoke(c, b, "view_cart")["cart"]["items"] == []
    preview = invoke(c, a, "preview_order")["confirmation_id"]

    def place(h):
        return invoke(c, h, "place_order", confirmation_id=preview)

    assert not place(b)["ok"]
    with ThreadPoolExecutor(2) as pool:
        assert sum(r["ok"] for r in pool.map(place, [a, a])) == 1
    order = c.get("/api/orders", headers=a).json()["orders"][0]
    assert not invoke(c, b, "cancel_order", order_id=order["id"])["ok"]
    assert (
        invoke(c, a, "cancel_order", order_id=order["id"])["order"]["status"]
        == "CANCELLED"
    )


@pytest.mark.parametrize("quantity", [20, 21])
def test_large(client, quantity):
    c = client
    h = user(c, city="Pune", budget=2500)
    assert invoke(c, h, "add_to_cart", dish_id="D0559", quantity=quantity)["ok"]
    cid = invoke(c, h, "preview_order")["confirmation_id"]
    res = invoke(c, h, "place_order", confirmation_id=cid)
    if quantity == 21:
        assert res["requires_second_confirmation"]
        assert not c.get("/api/orders", headers=h).json()["orders"]
        res = invoke(
            c,
            h,
            "place_order",
            confirmation_id=cid,
            second_confirmation_id=res["second_confirmation_id"],
        )
    assert res["order"]["total"] == quantity * 100


def test_edit(client):
    c = client
    h = user(c, budget=300)
    invoke(c, h, "add_to_cart", dish_id="D2114")
    cid = invoke(c, h, "preview_order")["confirmation_id"]
    res = invoke(c, h, "add_to_cart", dish_id="D2114", quantity=2)
    assert res["warning"] == "strong" and res["over_by"] == 244
    assert invoke(c, h, "view_cart")["cart"]["total"] == 272
    assert (
        invoke(c, h, "add_to_cart", dish_id="D1511", quantity=2, replace=True)["cart"][
            "remaining"
        ]
        == 72
    )
    assert not invoke(c, h, "place_order", confirmation_id=cid)["ok"]


def test_login_profile_and_history(client):
    account = {"email": "test@example.org", "password": "local-test-only"}
    body = dict(account, city="Pune", diet="veg", address="Demo", budget=500)
    assert client.post("/api/signup", json=body).status_code == 200
    assert client.post("/api/signup", json=body).status_code == 409
    assert client.post("/api/login", json=dict(account, password="wrong-pass")).status_code == 401
    session = client.post("/api/login", json=account).json()
    h = {"Authorization": "Bearer " + session["token"]}
    assert client.patch("/api/profile", headers=h, json={"weekly_budget":3500}).status_code == 200
    assert client.get("/api/profile", headers=h).json()["weekly_budget"] == 3500
    assert invoke(client,h,"view_cart")["cart"]["budget"] == 500


def test_chat_approval(client, monkeypatch):
    import json
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    h = user(client,budget=300)
    def chat(message):
        response = client.post("/api/chat",headers=h,json={"message":message})
        assert "confirmation_id" not in response.text
        return json.loads(response.text.splitlines()[-1])
    assert chat("Add one Mysore Masala Dosa under ₹300")["cart"]["total"] == 272
    assert chat("Do kar do, budget same hai")["cart"]["total"] == 272
    assert chat("Swap for ₹228")["cart"]["total"] == 228
    assert client.get("/api/orders",headers=h).json()["orders"] == []
    assert chat("yes")["order"]["total"] == 228
    assert not chat("yes")["order"]
