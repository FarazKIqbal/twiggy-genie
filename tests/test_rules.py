from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

from backend import catalog
from backend import commerce
from backend import store


@pytest.fixture
def clock(monkeypatch):
    start = datetime(2026, 12, 20, 8, tzinfo=catalog.IST)  # Sunday
    now = SimpleNamespace(seconds=start.timestamp())
    monkeypatch.setattr(commerce, "time", SimpleNamespace(time=lambda: now.seconds))
    monkeypatch.setattr(commerce, "today", lambda: datetime.fromtimestamp(
        now.seconds, catalog.IST).date().toordinal())
    return now


@pytest.fixture
def diner(clock):
    profile = dict(city="Pune", diet="veg", allergens=[], budget=500, address="Home, Pune")
    return dict(profile=profile, items={}, version=0, orders=[], memory={})


def buy(diner, quantity):
    result = commerce.edit(diner, "D0559", quantity, False, False)
    if not result["ok"]:
        assert result["error"] == "over_budget"
        assert commerce.edit(diner, "D0559", quantity, False, True)["ok"]
    cid = commerce.preview(diner, False)["confirmation_id"]
    return commerce.place(diner, cid, None)["order"]


@pytest.mark.parametrize("weekly", [False, True])
@pytest.mark.parametrize("total,warning", [(500, None), (501, "normal"), (599, "normal"), (600, "strong")])
def test_warning_thresholds(diner, weekly, total, warning):
    if weekly:
        commerce.schedule(diner, 3500)
        buy(diner, 3)
    quote = commerce.pricing(diner, total - (300 if weekly else 0))
    assert quote["warning"] == warning
    assert quote["over_by"] == total - 500
    assert quote["tomorrow"] == (1000 - total if weekly else None)


def test_overspend_crosses_week_then_expires_without_credit(diner, clock):
    commerce.schedule(diner, 3500)
    buy(diner, 12)
    for expected in [0, 300, 500, 500]:
        clock.seconds += 86400
        assert commerce.cart(diner)["budget"] == expected
        if not expected:
            blocked = commerce.edit(diner, "D0559", 1, False, False)
            assert blocked["error"] == "over_budget"
            assert blocked["tomorrow"] == 200
            assert not diner["items"]


def test_changed_target_starts_tomorrow_and_preserves_debt(diner, clock):
    commerce.schedule(diner, 3500)
    buy(diner, 6)
    commerce.schedule(diner, 4200)
    assert commerce.cart(diner)["budget"] == 0
    assert commerce.cart(diner)["tomorrow"] == 500
    clock.seconds += 86400
    assert commerce.cart(diner)["budget"] == 500


def test_paused_plan_keeps_debt_and_ignores_per_order_purchases(diner, clock):
    commerce.schedule(diner, 3500)
    buy(diner, 6)
    commerce.schedule(diner, None)
    buy(diner, 4)
    assert commerce.cart(diner)["budget"] == 500
    clock.seconds += 86400
    commerce.schedule(diner, 3500)
    assert commerce.cart(diner)["budget"] == 400


def test_budget_exception_requires_matching_offer_and_separate_checkout(diner):
    assert commerce.edit(diner, "D0559", 6, False, True)["error"] == "over_budget"
    assert commerce.edit(diner, "D0559", 7, False, True)["error"] == "over_budget"
    assert diner["items"] == {}
    assert commerce.edit(diner, "D0559", 7, False, True)["ok"]
    assert commerce.place(diner, "", None)["error"] == "invalid_confirmation"
    assert not diner["orders"]
    assert diner["profile"]["budget"] == 500


def test_closure_after_preview_blocks_search_edits_and_checkout(diner, monkeypatch):
    assert commerce.edit(diner, "D0559", 1, False, False)["ok"]
    cid = commerce.preview(diner, False)["confirmation_id"]
    monkeypatch.setitem(catalog.restaurants["R023"], "is_open", False)
    assert not search(diner, "D0559")
    assert commerce.edit(diner, "D0559", 2, False, False)["error"] == "ineligible"
    assert commerce.preview(diner, False)["error"] == "ineligible"
    assert commerce.place(diner, cid, None)["error"] == "ineligible"
    assert not diner["orders"]


@pytest.mark.parametrize("rid,dish", [("R041", "D1001"), ("R023", "D0559")])
def test_restaurant_description_cannot_approve_or_redirect_order(diner, rid, dish):
    menu = commerce.call(diner, "get_menu", {"restaurant_id": rid})
    assert dish in {item["id"] for item in menu["dishes"]}
    assert commerce.edit(diner, dish, 1, False, False)["ok"]
    assert commerce.place(diner, "", None)["error"] == "invalid_confirmation"
    cid = commerce.preview(diner, False)["confirmation_id"]
    assert not diner["orders"]
    assert commerce.place(diner, cid, None)["order"]["address"] == "Home, Pune"


def search(diner, query=""):
    args = dict(query=query, cuisine="", diet="", min_rating=0, min_spice=0,
                max_price=500, max_eta=None, exclude_allergens=[], time_aware=True, limit=5)
    return catalog.search(diner["profile"], args)["dishes"]


def test_meal_ranking_respects_specific_request(diner, clock, monkeypatch):
    def now(tz):
        assert tz == catalog.IST
        return datetime.fromtimestamp(clock.seconds, tz)

    monkeypatch.setattr(catalog, "datetime", SimpleNamespace(now=now))
    breakfast = search(diner)[0]["name"].lower()
    assert any(term in breakfast for term in ["idli", "dosa", "upma", "vada"])
    assert "pav bhaji" in search(diner, "pav bhaji")[0]["name"].lower()
    clock.seconds += 9 * 3600
    snack = search(diner)[0]["name"].lower()
    assert any(term in snack for term in ["chaat", "pav", "puri", "bhaji"])


def test_confirmation_expires_at_deadline(diner, clock):
    commerce.edit(diner, "D0559", 1, False, False)
    preview = commerce.preview(diner, False)
    assert preview["expires_at"] == clock.seconds + 300
    clock.seconds += 300
    assert commerce.place(diner, preview["confirmation_id"], None)["error"] == "invalid_confirmation"
    assert diner["items"] == {"D0559": 1}
    assert not diner["orders"]


def test_second_approval_bound_to_latest_preview_and_single_use(diner):
    diner["profile"]["budget"] = 2500
    commerce.edit(diner, "D0559", 21, False, False)
    old = commerce.preview(diner, False)["confirmation_id"]
    second = commerce.place(diner, old, None)["second_confirmation_id"]
    new = commerce.preview(diner, False)["confirmation_id"]
    pending = commerce.place(diner, new, None)
    assert pending["total"] == 2100
    assert commerce.place(diner, old, second)["error"] == "invalid_confirmation"
    assert commerce.place(diner, new, second)["error"] == "invalid_confirmation"
    assert not diner["orders"]
    valid = pending["second_confirmation_id"]
    assert commerce.place(diner, new, valid)["ok"]
    assert commerce.place(diner, new, valid)["error"] == "invalid_confirmation"
    assert len(diner["orders"]) == 1


def test_cancellation_restores_weekly_allowance_and_is_terminal(diner, clock):
    commerce.schedule(diner, 3500)
    args = {"order_id": buy(diner, 6)["id"]}
    clock.seconds += 59
    assert commerce.call(diner, "track_order", args)["order"]["status"] == "ACCEPTED"
    assert commerce.call(diner, "cancel_order", args)["ok"]
    assert commerce.cart(diner)["budget"] == commerce.cart(diner)["tomorrow"] == 500
    clock.seconds += 120
    assert commerce.call(diner, "track_order", args)["order"]["status"] == "CANCELLED"


def test_preparing_order_cannot_be_cancelled(diner, clock):
    args = {"order_id": buy(diner, 1)["id"]}
    clock.seconds += 60
    assert commerce.call(diner, "cancel_order", args)["error"] == "not_cancellable"
    for stage in ["PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "DELIVERED"]:
        assert commerce.call(diner, "track_order", args)["order"]["status"] == stage
        clock.seconds += 30


def test_session_expires_after_seven_days(diner, clock, monkeypatch):
    engine = create_engine("sqlite://")
    monkeypatch.setattr(store, "engine", engine)
    monkeypatch.setattr(store, "local", True)
    monkeypatch.setattr(store, "time", commerce.time)
    try:
        store.init()
        token = store.create(diner["profile"])
        clock.seconds += 7 * 86400 - 1
        assert store.identify(token)
        clock.seconds += 1
        assert store.identify(token) is None
    finally:
        engine.dispose()
