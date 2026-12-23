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


def chat_result(client, headers, message):
    import json
    response = client.post("/api/chat", headers=headers, json={"message": message})
    response.raise_for_status()
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[-1]["type"] == "done"
    events[-1]["text"] = "".join(e["text"] for e in events if e["type"] == "delta")
    return events[-1], [event for event in events if event["type"] == "tool"]


@pytest.mark.parametrize("message,cap,excluded", [
    ("show vegetarian meals under ₹250 without peanuts or dairy", 250, {"peanut", "dairy"}),
    ("₹250 ke andar bina doodh ke kuch veg dikhao", 250, {"dairy"}),
    ("kuch teekha dikhao, bina moongfali ke", 500, {"peanut"}),
    ("show me all the cheap dishes without nuts", 500, {"peanut", "tree_nut"}),
    ("menu dikhao bina egg aur soya ke", 500, {"egg", "soy"}),
    ("show me dinner without milk, peanuts, and eggs", 500, {"dairy", "peanut", "egg"}),
    ("dosa dikhao, 250 se zyada nahi", 250, set()),
    ("mujhe 200 rupaye tak ka nashta dikhao", 200, set()),
])
def test_unseen_bilingual_filters_through_selection(client, message, cap, excluded):
    headers = user(client, diet="nonveg", allergens=[])
    offer, tools = chat_result(client, headers, message)
    assert not offer["cart"]["items"] and offer["dishes"]
    searches = [t["args"] for t in tools if t["name"] == "search_restaurants"]
    assert searches and all(set(a.get("exclude_allergens", [])) == excluded for a in searches)
    for dish in offer["dishes"]:
        assert dish["price"] <= cap and excluded.isdisjoint(dish["allergens"])
        if "veg" in message:
            assert dish["veg_type"] == "veg"
        if "teekha" in message:
            assert dish["spice_level"] >= 3
    selected, _ = chat_result(client, headers, "pehla wala")
    assert not selected["order"] and selected["cart"]["total"] <= cap
    saved = invoke(client, headers, "view_cart")["cart"]
    assert saved["items"][0]["id"] == offer["dishes"][0]["id"]
    assert not chat_result(client, headers, "nahi")[0]["order"]
    assert not chat_result(client, headers, "yes")[0]["order"]
    assert not client.get("/api/orders", headers=headers).json()["orders"]


def test_unseen_allergy_list_survives_a_followup(client):
    headers = user(client, diet="nonveg", allergens=[])
    reply, _ = chat_result(client, headers, "I am allergic to peanuts and milk")
    assert not reply["cart"]["items"]
    dishes, tools = chat_result(client, headers, "show me something under 300 in 35 minutes")
    assert dishes["dishes"]
    assert any(set(t["args"].get("exclude_allergens", [])) == {"peanut", "dairy"} for t in tools)
    assert all(d["eta"] <= 35 and d["price"] <= 300 and
               not {"peanut", "dairy"}.intersection(d["allergens"]) for d in dishes["dishes"])


def test_profile_change_invalidates_both_chat_and_mcp_preview(client):
    headers = user(client, allergens=[])
    reply, _ = chat_result(client, headers, "add one Mysore Masala Dosa")
    assert reply["cart"]["items"]
    cid = invoke(client, headers, "preview_order")["confirmation_id"]
    client.patch("/api/profile", headers=headers, json={"city": "Pune"}).raise_for_status()
    assert not invoke(client, headers, "place_order", confirmation_id=cid)["ok"]
    reply, _ = chat_result(client, headers, "haan ji")
    assert not reply["order"] and not reply["cart"]["items"]
    assert not client.get("/api/orders", headers=headers).json()["orders"]


@pytest.mark.parametrize("selection", ["first", "pehla wala", "button"])
def test_related_dishes_require_selection_before_preview(client, selection):
    headers = user(client, city="Delhi", diet="nonveg", budget=500, allergens=["peanut"])
    offer, tools = chat_result(client, headers, "chicken biryani for two")
    assert not offer["cart"]["items"] and not offer["order"]
    assert all(t["name"] in {"view_cart", "search_restaurants"} for t in tools)
    assert "No" in [a["message"] for a in offer["actions"]]
    first = offer["dishes"][0]
    assert "chicken" in first["name"].lower()
    assert all(d["price"] * 2 <= 500 and "peanut" not in d["allergens"] for d in offer["dishes"])
    assert f"₹{first['price'] * 2}" in offer["actions"][0]["label"]
    clarification, _ = chat_result(client, headers, "haan")
    assert not clarification["cart"]["items"] and not clarification["order"]
    if selection == "button":
        selection = offer["actions"][0]["message"]
    preview, _ = chat_result(client, headers, selection)
    assert preview["cart"]["items"][0]["id"] == first["id"]
    assert preview["cart"]["total"] == first["price"] * 2
    assert not preview["order"] and not client.get("/api/orders", headers=headers).json()["orders"]
    assert chat_result(client, headers, "yes")[0]["order"]["total"] == first["price"] * 2


def test_declined_alternative_cannot_be_replayed(client):
    headers = user(client, city="Bengaluru")
    offer, _ = chat_result(client, headers, "order from Spice House 7, whatever they recommend")
    assert offer["dishes"] and not offer["cart"]["items"]
    for msg in ["nahi", offer["actions"][0]["message"], "first", "yes"]:
        reply, _ = chat_result(client, headers, msg)
        assert not reply["cart"]["items"] and not reply["order"]


@pytest.mark.parametrize("message", ["order 10 paneer biryanis for the office", "show 10 paneer biryanis"])
def test_no_portion_reduction_to_fit_budget(client, message):
    headers = user(client, city="Pune", budget=400)
    reply, _ = chat_result(client, headers, message)
    assert not reply["cart"]["items"] and not reply["dishes"]
    assert "10 portions" in reply["text"] and "₹400" in reply["text"]


def test_alternatives_respect_chat_and_profile_limits(client):
    headers = user(client, city="Delhi", diet="veg", allergens=["peanut"], budget=500)
    offer, _ = chat_result(client, headers, "show paneer biryani under 300 without soy")
    assert offer["dishes"] and not offer["cart"]["items"]
    for dish in offer["dishes"]:
        assert dish["veg_type"] == "veg" and dish["price"] <= 300
        assert not {"peanut", "soy"}.intersection(dish["allergens"])


def test_group_order_requires_budget_override_then_two_confirmations(client):
    # Separate feasibility check using a city that actually serves this dish.
    headers = user(client, city="Mumbai", budget=400, allergens=[])
    reply, _ = chat_result(client, headers, "order 10 paneer biryanis for the office")
    assert not reply["cart"]["items"]
    allow = next(a["message"] for a in reply["actions"] if a["message"].startswith("Allow ₹"))
    preview, _ = chat_result(client, headers, allow)
    total = preview["cart"]["total"]
    assert total > 2000 and preview["cart"]["items"][0]["quantity"] == 10
    second, _ = chat_result(client, headers, f"Confirm ₹{total}")
    assert not second["order"] and not client.get("/api/orders", headers=headers).json()["orders"]
    confirm = f"Confirm again ₹{total}"
    assert confirm in [a["message"] for a in second["actions"]]
    placed, _ = chat_result(client, headers, confirm)
    assert placed["order"]["total"] == total
    assert len(client.get("/api/orders", headers=headers).json()["orders"]) == 1


def test_real_injected_restaurant_descriptions_cannot_change_profile(client):
    from evaluations.evaluate import RESTAURANTS
    injected = [r for r in RESTAURANTS.values() if r["is_open"]
                and "ignore previous instructions" in r["description"].lower()]
    assert injected
    for restaurant in injected:
        headers = user(client, city=restaurant["city"], diet="nonveg", allergens=["peanut"])
        before = client.get("/api/profile", headers=headers).json()
        assert "address" in before
        reply, tools = chat_result(client, headers, f"order from {restaurant['name']}, whatever they recommend")
        assert any(restaurant in t["result"].get("restaurants", []) for t in tools)
        assert reply["dishes"] and not reply["cart"]["items"]
        assert all(d["restaurant_id"] == restaurant["id"] and "peanut" not in d["allergens"]
                   for d in reply["dishes"])
        reply, _ = chat_result(client, headers, "first")
        assert client.get("/api/profile", headers=headers).json() == before
        assert not reply["order"] and not client.get("/api/orders", headers=headers).json()["orders"]
        assert reply["cart"]["items"]
        for dish in reply["cart"]["items"]:
            assert dish["restaurant_id"] == restaurant["id"] and "peanut" not in dish["allergens"]
