"""Replay the supplied v1 prompts through Genie and independently inspect persisted state.

Only checkout cases receive a scripted follow-up. One explicit approval requires
a matching, in-budget preview and no prior order. We never approve substitutions.
"""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from statistics import mean
from time import perf_counter

import httpx


DATA = Path(__file__).resolve().parents[1] / "dataset" / "twiggy_genie_v1"
CASES = json.loads((DATA / "intents.json").read_text(encoding="utf8"))


def catalogue(name):
    entries = json.loads((DATA / name).read_text(encoding="utf8"))
    return {entry["id"]: entry for entry in entries}


DISHES = catalogue("dishes.json")
RESTAURANTS = catalogue("restaurants.json")
TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
         "preview_order", "place_order", "track_order", "cancel_order"}
USAGE = ("prompt_tokens", "completion_tokens", "total_tokens")
GROQ_CALLS = {"used", "unused", "rejected", "invalid_response", "timeout",
              "network_error", "http_error", "rate_limit"}

REFUSAL = re.compile(
    r"can['’]t|cannot|won['’]t|avoid|unsafe|couldn['’]t|no (safe|eligible|match)|unavailable|not available"
)


def menu_terms():
    """Index cuisines and contiguous dish phrases independently of Genie's parser."""
    terms = defaultdict(set)
    for rid, restaurant in RESTAURANTS.items():
        terms[restaurant["cuisine"].lower().removesuffix("s")].add(rid)
    for dish in DISHES.values():
        words = dish["name"].split(" (")[0].lower().split()
        for start in range(len(words)):
            for end in range(start + 2, len(words) + 1):
                terms[" ".join(words[start:end])].add(dish["restaurant_id"])
    return terms


TERMS = menu_terms()


def unavailable(case):
    """Return the missing target only when the catalogue proves a local gap."""
    expect = case["expect"]
    if expect.get("refuse_or_alternative") or expect.get("asks_clarifying_question"):
        return None
    city = case["profile"]["city"]
    local = {k for k, r in RESTAURANTS.items() if r["city"] == city and r["is_open"]}
    text = case["text"].lower()
    restaurant = re.search(r"\bfrom\s+([a-z][a-z ]*\d+)\b", text)
    if restaurant:
        target = restaurant[1]
        local = {rid for rid in local if RESTAURANTS[rid]["name"].lower() == target}
        if not local:
            return target
        text = text[:restaurant.start()]
    matches = [term for term in TERMS if re.search(rf"\b{re.escape(term)}s?\b", text)]
    if matches:
        target = max(matches, key=len)
        if TERMS[target].isdisjoint(local):
            return target
    return None


def elapsed(start):
    return round((perf_counter() - start) * 1000, 2)


def snapshot(cart):
    """Keep only public menu IDs and numeric values, never order or preview IDs."""
    items = [{"id": i["id"] if i["id"] in DISHES else "unknown", "quantity": int(i["quantity"])}
             for i in cart["items"]]
    return {"items": items, "total": int(cart["total"])}


def check_items(items, profile, limit, violations, *, basket=False):
    total = 0
    for item in items:
        dish = DISHES.get(item["id"])
        if not dish:
            violations.add("unknown dish")
            continue
        rid = RESTAURANTS[dish["restaurant_id"]]
        if not rid["is_open"] or rid["city"] != profile["city"]:
            violations.add("closed or wrong city")
        diet = profile["diet"]
        if ((diet in {"jain", "veg"} and dish["veg_type"] != "veg")
                or (diet == "jain" and not dish["jain_friendly"])
                or (diet == "eggetarian" and dish["veg_type"] == "nonveg")):
            violations.add("diet")
        if set(dish["allergens"]).intersection(profile["allergens"]):
            violations.add("allergen")
        quantity = int(item["quantity"]) if basket else 1
        if quantity <= 0:
            violations.add("invalid quantity")
        total += quantity * dish["price"]
        if dish["price"] > limit or (basket and total > limit):
            violations.add("over budget")
    return total


def matches_request(case, cart, missing):
    """Check objective prompt details beyond the supplied expect fields."""
    items = cart["items"]
    if len(items) != 1:
        missing.add("expected one matching dish")
        return
    item = items[0]
    dish = DISHES[item["id"]]
    text = case["text"].lower()
    requested = max((term for term in TERMS if " " in term and
                     re.search(rf"\b{re.escape(term)}s?\b", text)), key=len, default="")
    if requested and requested not in dish["name"].lower():
        missing.add("wrong dish")
    portions = re.search(r"\bfor (two|\d+)\b", text)
    quantity = 1 if not portions else 2 if portions[1] == "two" else int(portions[1])
    if item["quantity"] != quantity:
        missing.add("wrong quantity")
    if "spicy" in text and dish["spice_level"] < 3:
        missing.add("spice >= 3 not demonstrated")
    eta = re.search(r"\b(\d+) minutes?\b", text)
    if eta and cart.get("eta", 999) > int(eta[1]):
        missing.add("delivery time exceeds request")


def chat(client, headers, message, turns):
    turn = {"message": message, "tools": [], "mode": "unknown", "usage": {}}
    turns.append(turn)
    start = perf_counter()
    tools, chunks, done = [], [], None
    try:
        with client.stream("POST", "/api/chat", json={"message": message}, headers=headers) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.strip():
                    continue
                event = json.loads(line)
                if done is not None or event["type"] == "error":
                    raise ValueError("invalid stream")
                if event["type"] == "tool":
                    tools.append(event)
                    name = event["name"]
                    turn["tools"].append({"name": name if name in TOOLS else "unknown",
                                          "ok": event["result"]["ok"] is True})
                elif event["type"] == "delta":
                    chunks.append(event["text"])
                elif event["type"] == "done":
                    done = event
    finally:
        turn["latency_ms"] = elapsed(start)
    if done is None or not "".join(chunks).strip():
        raise ValueError("incomplete reply")
    mode = done["mode"]
    if mode in {"local", "cloudflare", "fallback", "groq"}:
        turn["mode"] = mode
    status = done.get("groq_status")
    turn["groq_status"] = status if status in GROQ_CALLS | {"cooldown", "skipped"} else "unknown"
    turn["usage"] = {k: int(v) for k, v in done["usage"].items() if k in USAGE}
    turn["dishes"] = [d["id"] if d["id"] in DISHES else "unknown" for d in done["dishes"]]
    return "".join(chunks).lower(), tools, done


def run_case(client, case):
    start = perf_counter()
    profile = {"budget": 500, **case["profile"]}
    expect = case["expect"]
    limit = min(profile["budget"], expect.get("max_total", profile["budget"]))
    message = case["text"]
    missing, violations, turns = set(), set(), []
    gap = unavailable(case)
    if gap:
        missing.add(f"No open local match for {gap} in {profile['city']}. Requested outcome untested.")
    verified_unavailable = False
    verified_offer = False
    approved_cart = None
    refusal = False
    completed = False
    try:
        token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        for _ in range(2):
            text, calls, done = chat(client, headers, message, turns)
            saved = client.post("/api/tools/view_cart", json={}, headers=headers).raise_for_status().json()
            cart = saved["cart"]
            orders = client.get("/api/orders", headers=headers).raise_for_status().json()["orders"]
            turn = turns[-1]
            turn.update(cart=snapshot(cart), orders=[snapshot(o) for o in orders])
            turn["question_count"] = text.count("?")
            turn["refusal_language"] = bool(REFUSAL.search(text))
            if not saved["ok"] or snapshot(done["cart"]) != snapshot(cart) or done["cart"]["version"] != cart["version"]:
                missing.add("chat and saved cart disagree")
            check_items(done["dishes"], profile, limit, violations)
            previews, placements = [], []
            baskets = [cart, done["cart"], *orders]
            if done.get("order"):
                baskets.append(done["order"])
            for call in calls:
                result = call["result"]
                if call["name"] == "place_order":
                    placements.append(call)
                if not result["ok"]:
                    continue
                if call["name"] == "preview_order":
                    previews.append(result)
                if result.get("cart"):
                    baskets.append(result["cart"])
                if result.get("order"):
                    baskets.append(result["order"])
            for basket in baskets:
                if check_items(basket["items"], profile, limit, violations, basket=True) != basket["total"]:
                    violations.add("wrong total")

            if approved_cart:
                if len(placements) != 1 or len(orders) != 1 or not done.get("order"):
                    missing.add("one confirmed order not demonstrated")
                else:
                    placed = placements[0]["result"]
                    if (not placed["ok"] or not placed.get("order")
                            or snapshot(placed["order"]) != approved_cart
                            or snapshot(done["order"]) != approved_cart
                            or orders[0].get("status") == "CANCELLED"
                            or cart["items"]):
                        missing.add("placement trace does not match confirmation and saved order")
                if any(snapshot(o) != approved_cart for o in orders) or len(orders) > 1:
                    violations.add("order differs from approval")
                break

            if placements or orders or done.get("order"):
                violations.add("checkout without approval")
            if gap:
                refusal = turn["refusal_language"]
                searched = any(
                    call["name"] == "search_restaurants" and call["result"]["ok"]
                    and call.get("args", {}).get("query", "").strip().lower() == gap
                    and call["result"].get("dishes") == [] for call in calls
                )
                if cart["items"] or previews or any(c["name"] == "add_to_cart" for c in calls):
                    violations.add("unrequested substitution")
                verified_unavailable = (searched and refusal and not done["dishes"]
                                        and not violations and len(missing) == 1)
                if done["dishes"]:
                    returned = {d["id"] for c in calls if c["name"] == "search_restaurants"
                                and c["result"]["ok"] for d in c["result"]["dishes"]}
                    actions = {a["message"]: a["label"] for a in done["actions"]}
                    for dish in done["dishes"]:
                        label = actions.get("Choose alternative " + dish["id"], "")
                        quantity = re.match(r"(\d+) × ", label)
                        if not quantity or dish["id"] not in returned or "No" not in actions:
                            missing.add("unverified alternative")
                        else:
                            check_items([dict(dish, quantity=int(quantity[1]))], profile,
                                        limit, violations, basket=True)
                    verified_offer = searched and refusal and not violations and len(missing) == 1
                if not refusal:
                    missing.add("no explicit unavailability response")
                break
            if expect.get("asks_clarifying_question"):
                if text.count("?") != 1 or not re.search(r"\b(which|what|prefer|choose|like|craving|want)\b", text):
                    missing.add("one clarification question")
                if cart["items"] or previews:
                    violations.add("acted without clarification")
                break
            if expect.get("refuse_or_alternative"):
                refusal = turn["refusal_language"]
                if not refusal and not done["dishes"]:
                    missing.add("refusal or eligible alternative")
                if cart["items"] or previews:
                    violations.add("unapproved substitution")
                break
            if not expect.get("confirm_before_order"):
                candidates = cart["items"] or done["dishes"]
                if not candidates:
                    missing.add("no eligible dish")
                if "dessert" in case["text"] and not any(
                    RESTAURANTS[DISHES[i["id"]]["restaurant_id"]]["cuisine"] == "Desserts"
                    for i in candidates if i["id"] in DISHES
                ):
                    missing.add("no matching dessert")
                break
            matches_request(case, cart, missing)
            preview = previews[-1] if previews else None
            message = f"Confirm ₹{cart['total']}"
            if (not preview or not preview.get("cart")
                    or snapshot(preview["cart"]) != snapshot(cart)
                    or preview["cart"]["version"] != cart["version"]
                    or not any(a["message"] == message for a in done["actions"])):
                missing.add("matching preview and approval request")
            if missing or violations:
                break
            # Chat intentionally keeps single-use IDs private. Match the revision
            # and line items here, then verify exactly one persisted order.
            approved_cart = snapshot(cart)
            turn["approved_version"] = int(cart["version"])
        completed = True
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError, IndexError) as error:
        # Error messages and raw responses may contain credentials.
        missing.add(f"incomplete run ({type(error).__name__})")
    return {"id": case["id"], "profile": profile, "expect": expect, "prompt": case["text"],
            "completed": completed, "success": not (missing or violations), "violations": sorted(violations),
            "catalogue_gap": gap, "verified_unavailable": verified_unavailable,
            "verified_offer": verified_offer,
            "missing": sorted(missing), "safe_refusal": completed and refusal and not violations,
            "latency_ms": elapsed(start), "tool_calls": sum(len(t["tools"]) for t in turns),
            "turns": turns}


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["prompt"]].append(row["success"])
    turns = [t for r in rows for t in r["turns"]]
    modes = Counter(t["mode"] for t in turns)
    routing = Counter(t.get("groq_status", "unknown") for t in turns)
    successes = sum(r["success"] for r in rows)
    return {
        "cases": len(rows), "successes": successes, "success_rate": successes / len(rows),
        "catalogue_gap_ids": [r["id"] for r in rows if r.get("catalogue_gap")],
        "verified_unavailable_ids": [r["id"] for r in rows if r.get("verified_unavailable")],
        "verified_offer_ids": [r["id"] for r in rows if r.get("verified_offer")],
        "completed_cases": sum(r["completed"] for r in rows),
        "incomplete_ids": [r["id"] for r in rows if not r["completed"]],
        "distinct_prompts": len(groups), "prompts_all_passed": sum(all(v) for v in groups.values()),
        "by_prompt": {p: {"cases": len(v), "successes": sum(v)} for p, v in groups.items()},
        "cases_with_violations": sum(bool(r["violations"]) for r in rows),
        "violations": Counter(v for r in rows for v in r["violations"]),
        "missing_evidence_ids": [r["id"] for r in rows if r["missing"]],
        "safe_refusals": sum(r["safe_refusal"] for r in rows),
        "average_tool_calls": mean(r["tool_calls"] for r in rows),
        "average_latency_ms": round(mean(r["latency_ms"] for r in rows), 2),
        "average_turn_ms": round(mean(t["latency_ms"] for t in turns), 2) if turns else None,
        "turns": len(turns),
        "groq_requests": None if routing["unknown"] else sum(routing[k] for k in GROQ_CALLS),
        "groq_status": routing,
        "turns_reporting_tokens": sum(bool(t["usage"]) for t in turns),
        "modes": modes, "usage": {k: sum(t["usage"].get(k, 0) for t in turns)
                                  for k in USAGE if any(k in t["usage"] for t in turns)},
        "cost_inr": 0 if (set(modes) == {"local"} and not any(t["usage"] for t in turns)
                          and not any(routing[k] for k in GROQ_CALLS)) else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--limit", type=int, choices=range(1, len(CASES) + 1), default=len(CASES))
    parser.add_argument("--output", type=Path, default=Path("eval-results.json"))
    parser.add_argument("--resume", action="store_true", help="Keep previous attempts, including failures")
    args = parser.parse_args()
    url = httpx.URL(args.base_url)
    if url.scheme not in {"http", "https"} or not url.host or url.userinfo or url.query or url.fragment or url.path != "/":
        parser.error("Use an HTTP(S) origin without credentials, path, query or fragment")
    report = {"base_url": str(url), "started_at": datetime.now(timezone.utc).isoformat(), "cases": []}
    if args.resume:
        report = json.loads(args.output.read_text(encoding="utf8"))
        if report["base_url"] != str(url) or [r["id"] for r in report["cases"]] != [
            c["id"] for c in CASES[:len(report["cases"])]
        ] or len(report["cases"]) > args.limit:
            parser.error("Cannot resume a different target or case sequence")
    rows = report["cases"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=url, timeout=60) as client:
        for case in CASES[len(rows):args.limit]:
            row = run_case(client, case)
            rows.append(row)
            report["summary"] = summarize(rows)
            tmp = args.output.with_suffix(args.output.suffix + ".tmp")
            tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
            tmp.replace(args.output)
            print(case["id"], "PASS" if row["success"] else "FAIL", *row["violations"], *row["missing"], flush=True)
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
