"""Rank related menu items. Only authenticated search results can become offers."""
import re
from collections import defaultdict

from backend import catalog


def words(name):
    return set(re.findall(r"[a-z]{3,}", name.lower().split(" (")[0])) - {"veg", "non"}


# Learn associations from the supplied menus across cities, never from descriptions.
CUISINES = defaultdict(set)
for dish in catalog.dishes.values():
    cuisine = catalog.restaurants[dish["restaurant_id"]]["cuisine"].lower()
    for term in words(dish["name"]):
        CUISINES[term].add(cuisine)


async def related(tool, query, restaurant, filters, max_price, profile, cart):
    terms = words(query).intersection(CUISINES)
    cuisines = set.intersection(*(CUISINES[t] for t in terms)) if terms else set()
    # Search specific ingredients first so the general top-50 cutoff doesn't
    # hide less popular matches. Never offer a random meal for an unknown food.
    searches = sorted(terms, key=lambda t: (len(CUISINES[t]), t))[:3]
    if restaurant and query:
        searches.insert(0, query)
    if not query and restaurant:
        searches = [restaurant.split()[0], ""]
    if not searches or max_price <= 0:
        return []
    if len(cuisines) == 1:
        searches.append(next(iter(cuisines)))
    candidates = {}
    existing = {d["id"] for d in cart["items"]}
    for term in dict.fromkeys(searches):
        result = await tool("search_restaurants", dict(filters, query=term, max_price=max_price, limit=50))
        if not result["ok"]:
            continue
        types = {r.get("id"): r.get("cuisine", "").lower() for r in result.get("restaurants", [])}
        for item in result["dishes"]:
            name = item["name"].lower().split(" (")[0]
            place = item["restaurant_name"].lower()
            if not query and not words(place).intersection(words(restaurant)):
                continue
            if (item["id"] in existing or item["price"] > max_price
                    or not catalog.diet_ok(item, profile["diet"])
                    or not catalog.diet_ok(item, filters.get("diet", ""))
                    or catalog.conflict(item, profile["allergens"] + filters.get("exclude_allergens", []))):
                continue
            overlap = len(words(name) & terms)
            same_cuisine = types.get(item["restaurant_id"]) in cuisines
            if query and not (query in name or overlap or same_cuisine):
                continue
            score = (bool(query and query in name), overlap, same_cuisine,
                     len(words(place) & words(restaurant)), place == (cart["restaurant_name"] or "").lower(),
                     item["rating"], -item["price"])
            key = name if query else place
            if key not in candidates or score > candidates[key][0]:
                candidates[key] = score, item
    ranked = sorted(candidates.values(), key=lambda pair: pair[0], reverse=True)
    return [item for _, item in ranked[:3]]
