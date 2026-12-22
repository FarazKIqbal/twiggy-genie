"""Immutable menu snapshot, deterministic eligibility checks and estimated delivery."""

import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).parents[1] / "dataset" / "twiggy_genie_v1"


def load(name):
    rows = json.loads((ROOT / (name + ".json")).read_text(encoding="utf8"))
    return {row["id"]: row for row in rows}


restaurants = load("restaurants")
dishes = load("dishes")
menus = defaultdict(list)
for dish in dishes.values():
    menus[dish["restaurant_id"]].append(dish)
cities = {r["city"] for r in restaurants.values()}
centres = {}
for city in cities:
    group = [r for r in restaurants.values() if r["city"] == city]
    centres[city] = tuple(sum(r[k] for r in group) / len(group) for k in ("lat", "lng"))


def travel(r, p):
    lat, lng = centres[p["city"]]
    if p.get("lat") is not None and p.get("lng") is not None:
        lat, lng = p["lat"], p["lng"]
    dy, dx = math.radians(lat - r["lat"]), math.radians(lng - r["lng"])
    a = (
        math.sin(dy / 2) ** 2
        + math.cos(math.radians(lat))
        * math.cos(math.radians(r["lat"]))
        * math.sin(dx / 2) ** 2
    )
    km = 12742 * math.asin(math.sqrt(min(1, a)))
    return math.ceil(km * 60 / 24)


def diet_ok(d, diet):
    typ = d["veg_type"]
    return {
        "veg": typ == "veg",
        "jain": typ == "veg" and d["jain_friendly"],
        "nonveg": True,
        "eggetarian": typ in {"veg", "egg"},
        "": True,
    }.get(diet, False)


def normal(value):
    key = value.lower().strip().replace(" ", "_").replace("-", "_")
    return {
        "milk": "dairy",
        "peanuts": "peanut",
        "eggs": "egg",
        "tree_nuts": "tree_nut",
        "soya": "soy",
        "nuts": "nut",
    }.get(key, key)


def conflict(d, excluded):
    allergens = set(d["allergens"])
    banned = {normal(x) for x in excluded}
    if "nut" in banned:
        banned.update({"tree_nut", "peanut"})
    return sorted(allergens & banned)


def problem(d, p):
    r = restaurants[d["restaurant_id"]]
    if r["city"] != p["city"]:
        return "Outside your delivery city."
    if not r["is_open"]:
        return "This restaurant is closed."
    if not diet_ok(d, p["diet"]):
        return "This dish conflicts with your diet."
    bad = conflict(d, p["allergens"])
    if bad:
        return "Listed allergen: " + ", ".join(bad)
    return None


def detail(d, p):
    r = restaurants[d["restaurant_id"]]
    return dict(
        d,
        restaurant_name=r["name"],
        eta=d["prep_minutes"] + travel(r, p),
        eligible=not problem(d, p),
    )


def rank(d, hour):
    if 5 <= hour < 11:
        preferred = ("dosa", "upma", "idli", "vada")
    elif 16 <= hour < 19:
        preferred = ("pav", "puri", "chaat", "bhaji")
    elif 11 <= hour < 16:
        preferred = ("thali", "biryani", "rice", "khichdi")
    else:
        preferred = ("pav bhaji", "paneer", "chole", "dal", "biryani")
    return int(any(term in d["name"].lower() for term in preferred))


def search(p, a):
    query = a["query"].strip().casefold()
    matches = []
    hour = datetime.now(IST).hour
    for r in restaurants.values():
        if r["city"] != p["city"] or not r["is_open"] or r["rating"] < a["min_rating"]:
            continue
        if a["cuisine"].casefold() not in r["cuisine"].casefold():
            continue
        for d in menus[r["id"]]:
            if query and not any(
                query in x.casefold()
                for x in (r["name"], d["name"], r["cuisine"], r["id"], d["id"])
            ):
                continue
            if (
                problem(d, p)
                or not diet_ok(d, a["diet"])
                or conflict(d, a["exclude_allergens"])
            ):
                continue
            if d["spice_level"] < a["min_spice"] or (
                a["max_price"] is not None and d["price"] > a["max_price"]
            ):
                continue
            item = detail(d, p)
            if a["max_eta"] is not None and item["eta"] > a["max_eta"]:
                continue
            matches.append(item)
    matches.sort(
        key=lambda d: (
            -rank(d, hour) if a["time_aware"] else 0,
            -d["rating"],
            d["eta"],
            d["price"],
        )
    )
    page = matches[: a["limit"]]
    ids = dict.fromkeys(d["restaurant_id"] for d in page)
    return dict(ok=True, dishes=page, restaurants=[restaurants[i] for i in ids])
