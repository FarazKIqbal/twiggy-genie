"""Order invariants shared by every client. All state changes run under the diner lock."""

from datetime import date, datetime
import secrets
import time

from backend.catalog import IST, detail, dishes, menus, problem, restaurants, search

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def error(code, message, **fields):
    return dict(ok=False, error=code, message=message, **fields)


def today():
    return datetime.now(IST).date().toordinal()


def status(order):
    if order["status"] == "CANCELLED":
        return order
    elapsed = max(0, time.time() - order["placed_at"])
    return order | {"status": STAGES[min(int(elapsed // 30), 4)]}


def weekly(state, day):
    plans = state.get("plans", {})
    keys = [k for k in plans if int(k) <= day]
    return plans[max(keys, key=int)] if keys else None


def schedule(state, target):
    day = today()
    old = weekly(state, day)
    if old and not target:
        state.setdefault("previous_targets", {})[str(day)] = old
    plans = state.setdefault("plans", {})
    plans.pop(str(day + 1), None)
    when = day + 1 if old and target and old != target else day
    plans[str(when)] = target


def allowance(state, day):
    """Replay only weekly purchases. Empty days reduce debt, never generate credit."""
    amounts = {}
    active_targets = {}
    for o in state["orders"]:
        if o.get("weekly") and o["status"] != "CANCELLED":
            amounts[o["day"]] = amounts.get(o["day"], 0) + o["total"]
            active_targets[o["day"]] = o.get("weekly_target") or state.get(
                "previous_targets", {}
            ).get(str(o["day"]))
    debt = 0
    if amounts:
        for d in range(min(amounts), day):
            w = active_targets.get(d) or weekly(state, d)
            if w:
                debt = max(0, debt + amounts.get(d, 0) - w // 7)
    base = weekly(state, day) // 7
    return base, debt, amounts.get(day, 0)


def pricing(state, total):
    p = state["profile"]
    day = today()
    target = weekly(state, day)
    tomorrow = None
    if target:
        base, debt, spent = allowance(state, day)
        available = max(0, base - debt - spent)
        tomorrow = max(
            0,
            (weekly(state, day + 1) or target) // 7
            - max(0, debt + spent + total - base),
        )
        excess = max(0, spent + total - max(0, base - debt))
    else:
        base = available = p["budget"]
        excess = max(0, total - available)
    over = max(0, total - available)
    warning = ("strong" if 5 * excess >= base else "normal") if over else None
    return dict(
        total=total,
        budget=available,
        limit=available,
        over_by=over,
        remaining=available - total,
        warning=warning,
        tomorrow=tomorrow,
    )


def cart(state, items=None):
    items = state["items"] if items is None else items
    rows = [
        detail(dishes[i], state["profile"]) | {"quantity": n} for i, n in items.items()
    ]
    totals = pricing(state, sum(d["price"] * d["quantity"] for d in rows))
    return dict(
        items=rows,
        version=state["version"],
        restaurant_name=rows[0]["restaurant_name"] if rows else "",
        eta=max((d["eta"] for d in rows), default=0),
        **totals,
    )


def invalidate(state):
    state["version"] += 1
    state.pop("preview", None)
    state.pop("exception", None)
    state.pop("offer", None)


def validate(state, items, allow):
    for i in items:
        msg = problem(dishes[i], state["profile"])
        if msg:
            return error("ineligible", msg)
    c = cart(state, items)
    if c["over_by"]:
        key = [state["version"], items, c["budget"], c["total"], today()]
        if state.get("exception") != key:
            if not allow or state.get("offer") != key:
                state["offer"] = key
                msg = f"₹{c['total']} is ₹{c['over_by']} over your budget."
                if c["tomorrow"] is not None:
                    msg += f" Tomorrow you would have ₹{c['tomorrow']}."
                return error("over_budget", msg, **pricing(state, c["total"]))
            state["exception"] = key
    return None


def edit(state, dish_id, quantity, replace, allow_over_budget):
    if dish_id not in dishes:
        return error("not_found", "Unknown dish ID.")
    items = state["items"].copy()
    if not quantity:
        if dish_id not in items:
            return error("not_found", "This dish isn't in the cart.")
        del items[dish_id]
    else:
        if replace:
            items.clear()
        elif any(
            dishes[i]["restaurant_id"] != dishes[dish_id]["restaurant_id"]
            for i in items
        ):
            return error(
                "different_restaurant",
                "Confirm a restaurant switch before replacing your cart.",
            )
        items[dish_id] = quantity
    err = validate(state, items, allow_over_budget)
    if err:
        return err
    approved = state.get("exception")
    state["items"] = items
    invalidate(state)
    if approved and approved[1] == items:
        state["exception"] = [state["version"], *approved[1:]]
    return dict(ok=True, cart=cart(state))


def preview(state, allow_over_budget):
    if not state["items"]:
        return error("empty_cart", "Your cart is empty.")
    err = validate(state, state["items"], allow_over_budget)
    if err:
        return err
    c = cart(state)
    key = secrets.token_urlsafe(24)
    expires = int(time.time() + 300)
    state["preview"] = dict(
        id=key, version=c["version"], expires=expires, total=c["total"], day=today()
    )
    return dict(ok=True, cart=c, confirmation_id=key, expires_at=expires)


def place(state, confirmation_id, second_confirmation_id):
    pending = state.get("preview")
    if (
        not pending
        or pending["version"] != state["version"]
        or pending["day"] != today()
        or pending["id"] != confirmation_id
        or time.time() >= pending["expires"]
    ):
        return error("invalid_confirmation", "Review your current cart again.")
    err = validate(state, state["items"], False)
    if err:
        return err
    c = cart(state)
    if not c["items"] or c["total"] != pending["total"]:
        return error("invalid_confirmation", "The cart changed. Preview again.")
    if c["total"] > 2000:
        if not second_confirmation_id:
            token = pending.setdefault("second", secrets.token_urlsafe(24))
            return dict(
                ok=True,
                requires_second_confirmation=True,
                total=c["total"],
                second_confirmation_id=token,
            )
        if pending.get("second") != second_confirmation_id:
            return error("invalid_confirmation", "The second confirmation is invalid.")
    now = time.time()
    order = dict(
        id="TG-" + secrets.token_hex(6),
        status="PLACED",
        total=c["total"],
        items=c["items"],
        placed_at=now,
        created_at=datetime.fromtimestamp(now, IST).isoformat(),
        day=today(),
        weekly=bool(weekly(state, today())),
        weekly_target=weekly(state, today()),
        restaurant_name=c["restaurant_name"],
        eta=c["eta"],
        address=state["profile"].get("address", ""),
    )
    state["orders"].insert(0, order)
    state["items"] = {}
    invalidate(state)
    return dict(ok=True, order=order)


def call(state, name, args):
    if name == "search_restaurants":
        return search(state["profile"], args)
    if name == "get_menu":
        rid = args["restaurant_id"]
        if rid not in restaurants:
            return error("not_found", "Unknown restaurant.")
        return dict(
            ok=True,
            restaurant=restaurants[rid],
            dishes=[detail(d, state["profile"]) for d in menus[rid]],
        )
    if name == "view_cart":
        return dict(ok=True, cart=cart(state))
    if name == "add_to_cart":
        return edit(state, **args)
    if name == "preview_order":
        return preview(state, **args)
    if name == "place_order":
        return place(state, **args)
    if name in {"track_order", "cancel_order"}:
        for order in state["orders"]:
            if order["id"] != args["order_id"]:
                continue
            if name == "cancel_order":
                if status(order)["status"] not in {"PLACED", "ACCEPTED"}:
                    return error(
                        "not_cancellable",
                        "Only placed or accepted orders can be cancelled.",
                    )
                order["status"] = "CANCELLED"
                invalidate(state)
            return dict(ok=True, order=status(order))
        return error("not_found", "Order not found.")
    return error("unknown_tool", "Unknown tool.")
