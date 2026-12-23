"""Genie. Server-owned chat state is JSON persisted beside the user's cart."""
import re

from backend.alternatives import related
from backend.catalog import dishes as catalogue, restaurants
from backend.groq import propose
from backend.genie_intent import MILDER, browsing_request, normalize_request, parse, suggest_query


def action(label, message=None):
    return {"label": label, "message": message or label}


DECLINE = action("No thanks", "No")
REVIEW = action("Review cart")
YES = {"yes", "yes please", "yes confirm", "confirm", "place it", "place order",
       "place the order", "go ahead", "confirm order", "haan", "ha", "haan ji",
       "haan confirm", "haan kar do", "haan order kar do", "order kar do"}
NO = {"no", "no thanks", "no thank you", "cancel", "stop", "never mind", "don't", "not now",
      "nahi", "nahin", "nhi", "mat karo", "rehne do", "nahi rehne do", "no swap"}


def summary(cart):
    return ", ".join(f"{i['quantity']} × {i['name']}" for i in cart["items"])


# A vocabulary check only. Availability, prices and permissions always come
# from authenticated tools, including when the dish is missing in this city.
MENU_NAMES = frozenset(d["name"].lower().split(" (")[0] for d in catalogue.values()) | {
    r["cuisine"].lower() for r in restaurants.values()
}


def needs_model(text, request, city):
    # Parse into scratch memory so routing cannot alter saved restrictions.
    query, _, _, restaurant = parse(text if request is None else request, {}, city)
    if not query or restaurant or MILDER.search(text):
        return False
    return not any(query in name for name in MENU_NAMES)


def matches(result, query, restaurant):
    """Search also matches restaurant names. A dish request must match the food."""
    cuisines = {r.get("id"): r.get("cuisine", "").lower() for r in result.get("restaurants", [])}
    found = []
    for item in result.get("dishes", []):
        if restaurant and restaurant not in (item["restaurant_name"].lower(), item["restaurant_id"].lower()):
            continue
        if (query in item["name"].lower() or query == item["id"].lower()
                or query in cuisines.get(item["restaurant_id"], "")):
            found.append(item)
    return found


def suitable(dish, args):
    """Extra chat restrictions also apply to items added outside this conversation."""
    diet = args.get("diet")
    if diet == "jain" and not dish["jain_friendly"]:
        return False
    if diet in ("veg", "jain") and dish["veg_type"] != "veg":
        return False
    if diet == "eggetarian" and dish["veg_type"] == "nonveg":
        return False
    return not set(dish["allergens"]).intersection(args.get("exclude_allergens", ()))


class Turn:
    def __init__(self, memory, profile, tool):
        self.memory = memory
        self.profile = profile
        self.tool = tool
        self.mode = "local"
        self.groq_status = "skipped"
        self.usage = {}
        self.filters = {k: memory[k] for k in ("diet", "exclude_allergens") if k in memory}
        self.limit = memory.get("limit")

    def reply(self, text, dishes=None, actions=None, order=None):
        if self.mode == "fallback":
            text += " I used local menu matching for this request."
        status = self.groq_status
        if status == "proposed":
            status = {"groq": "used", "fallback": "rejected"}.get(self.mode, "unused")
        return dict(text=text, dishes=dishes or [], actions=actions or [], order=order, groq_status=status,
                    usage=self.usage, mode=self.mode)

    async def run(self, message):
        text = " ".join(message.lower().strip(" .!,\n").split())
        self.hinglish = bool(re.search(r"\b(ek|kar|hai|haan|nahi|kuch|chahiye|kya|mujhe|batao)\b", text))
        pending = self.memory.pop("pending", {})
        options = self.memory.pop("options", None)
        phrase = text.rstrip("?").strip()
        if phrase in {"hello", "hey", "hi", "hey genie", "hi genie", "namaste", "help"}:
            return self.reply("Hi! What would you like to eat? Try “show me dinner under ₹250” or “menu dikhao”.",
                              actions=[action("Menu"), action("Show cart")])
        if phrase in NO or re.search(r"\b(?:don't|do not|never) (?:order|place|add|remove|cancel|change)\b|"
                                     r"\bmat (?:karo|karna|kar|hatao|order)\b", phrase) or phrase in {"nahi yaar", "nhi yaar"}:
            if self.hinglish:
                return self.reply("Theek hai, cart wahi hai. Order place nahi hua.", actions=[REVIEW])
            return self.reply("Okay, I left your cart unchanged. No order placed.", actions=[REVIEW])
        if text in YES or re.fullmatch(r"(?:confirm(?: again)?|swap for|allow|switch for) ₹\d+", text):
            if options and "offer_version" in options:
                self.memory["options"] = options
                return self.reply("Which alternative would you like? Choose a dish or say “no thanks”.",
                                  actions=options["buttons"])
            if pending and (text == pending["button"].lower() or
                            text in YES and pending["kind"] != "budget" or
                            pending.get("swap", "").lower() == text):
                return await self.approve(pending, text)
            return self.reply("Please review your current cart before confirming.", actions=[REVIEW])
        if text in {"swap", "accept swap", "yes swap", "yes, swap it", "swap it", "yes swap it", "switch", "haan swap kar do",
                    "swap kar do", "haan, swap kar do"} and pending.get("swap"):
            return await self.approve(pending, pending["swap"].lower())
        if phrase in {"track order", "track my order", "where is my order", "order status",
                      "mera order kaha hai", "mera order kahan hai", "order track karo",
                      "order kaha hai", "order kahan hai"}:
            text = "track order"
        if text in {"track order", "cancel my order", "cancel order"}:
            oid = self.memory.get("last_order")
            if not oid:
                return self.reply("Open Orders to choose the order you mean.")
            name = "cancel_order" if text.startswith("cancel") else "track_order"
            result = await self.tool(name, {"order_id": oid})
            if not result["ok"]:
                return self.reply(result["message"])
            order = result["order"]
            return self.reply(f"Order {oid} is {order['status'].lower().replace('_', ' ')}.", order=order)

        result = await self.tool("view_cart", {})
        if not result["ok"]:
            return self.reply(result["message"])
        self.cart = result["cart"]
        if options and "menu" in options and phrase in {"more", "show more", "next", "aur dikhao", "aur options dikhao", "what else", "anything else"}:
            return await self.browse(**options["menu"])
        if phrase in {"review", "review cart", "review my cart", "checkout", "checkout karo",
                      "check out", "preview order", "cart review karo"}:
            return await self.preview(self.cart)
        if phrase in {"budget", "my budget", "how much can i spend", "mera budget kya hai", "budget kitna hai"}:
            cap = self.cart["budget"]
            if self.limit is not None:
                cap = min(cap, self.limit)
            return self.reply(f"Your limit is ₹{cap}. Your cart totals ₹{self.cart['total']}.")
        if phrase in {"cart", "show cart", "view cart", "show my cart", "what's in my cart",
                      "what is in my cart", "cart dikhao", "mera cart dikhao", "cart mein kya hai",
                      "kitna hua", "total", "how much", "how much is it", "how long will it take",
                      "kitna time lagega", "delivery time", "eta"}:
            if not self.cart["items"]:
                return self.reply("Your cart is empty. What would you like?")
            return self.reply(f"{summary(self.cart)} comes to ₹{self.cart['total']}. "
                              f"Estimated delivery in {self.cart['eta']} minutes.", actions=[REVIEW])
        if text in {"clear cart", "clear my cart", "empty cart", "empty my cart", "remove everything",
                    "cart khali karo", "cart khaali karo", "cart clear karo"}:
            for item in sorted(self.cart["items"], key=lambda d: d["price"] * d["quantity"], reverse=True):
                result = await self.tool("add_to_cart", {"dish_id":item["id"], "quantity":0})
                if not result["ok"]:
                    return self.reply(result["message"])
            return self.reply("Your cart is empty.", actions=[action("Menu")])

        ordinal = re.fullmatch(r"(pehla|pahla|dusra|doosra|teesra|tisra|first|second|third) "
                               r"(?:wala|waala)(?: (?:add )?(?:karo|kar do|lelo))?", text)
        if ordinal:
            text = {"pehla":"first", "pahla":"first", "dusra":"second", "doosra":"second",
                    "teesra":"third", "tisra":"third"}.get(ordinal[1], ordinal[1])

        selection = re.fullmatch(r"(?:(?:add|choose|pick|i'll take) )?(?:the )?(first|second|third|last)(?: one)?(?: please)?", text)
        if selection and not options:
            return self.reply("Which dish do you mean?", actions=[action("Menu")])
        if selection and options:
            index = {"first": 0, "second": 1, "third": 2, "last": -1}[selection[1]]
            if index >= len(options["ids"]):
                self.memory["options"] = options
                return self.reply("Which of the listed dishes would you like?")
            text = f"add {options['count']} {options['ids'][index].lower()}"
            if "offer_version" in options:
                text = "choose alternative " + options["ids"][index].lower()

        if text.startswith("choose alternative "):
            code = text.removeprefix("choose alternative ").upper()
            if (not options or options.get("offer_version") != self.cart["version"]
                    or code not in options["ids"]):
                return self.reply("That offer has expired. Please ask for fresh options.", actions=[REVIEW])
            count = options["count"]
            cap = self.available_budget() - self.cart["total"]
            result = await self.tool("search_restaurants", dict(options["filters"], query=code,
                                     max_price=max(0, cap // count), limit=50))
            dish = next((d for d in result.get("dishes", []) if d["id"] == code), None)
            if (not result["ok"] or not dish or dish["price"] != options["prices"][code]
                    or dish["price"] * count > cap):
                return self.reply("That option no longer fits your filters or budget. Your cart is unchanged.")
            return await self.edit(dish, count)

        text = normalize_request(text)
        request = browsing_request(text)
        # Model output is untrusted. Never turn a proposed action into a
        # command, or pass arbitrary tool names or filters through to MCP.
        hint = None
        tool_call = None
        if needs_model(text, request, self.profile["city"]):
            tool_call, self.usage, self.groq_status = await propose(text)
        if tool_call is not None:
            self.mode = "fallback"
            if isinstance(tool_call, dict) and tool_call.keys() == {"name", "arguments"}:
                arguments = tool_call["arguments"]
                if (tool_call["name"] == "view_cart" and arguments == {}
                        and re.search(r"\b(cart|basket|total)\b", text)
                        and not re.search(r"\b(add|remove|delete|hatao)\b", text)):
                    self.mode = "groq"
                    # view_cart already ran for this turn.
                    return self.cart_total()
                if (tool_call["name"] == "search_restaurants" and isinstance(arguments, dict)
                        and arguments.keys() == {"query"} and isinstance(arguments["query"], str)
                        and re.fullmatch(r"(?:[a-zA-Z][a-zA-Z -]{0,49})?", arguments["query"])):
                    candidate = arguments["query"].strip().lower()
                    if not candidate or re.search(rf"\b{re.escape(candidate)}s?\b", text):
                        hint = candidate
                        self.mode = "local"
        if phrase in {"what's in my basket", "how much is in my basket", "mere cart ka total batao",
                      "cart ka total batao", "what's my cart total"}:
            return self.cart_total()
        if request is not None:
            query, count, filters, restaurant = parse(request, self.memory, self.profile["city"])
            self.limit = self.memory.get("limit")
            return await self.browse(query, restaurant, filters, count=count or 1, hint=hint,
                                     cheap=bool(re.search(r"\b(sasta|cheap|cheapest)\b", text)))
        text = re.sub(r"\b(?:cart se )?hata do\b", "remove", text)
        text = re.sub(r"\brakho\b", "", text)
        milder = MILDER.search(text)
        if milder:
            text = re.sub(r"\b(?:swap|replace|switch|out)\b", "", MILDER.sub("", text))
        query, count, self.filters, restaurant = parse(text, self.memory, self.profile["city"])
        self.limit = self.memory.get("limit")
        if count is not None and not 1 <= count <= 99:
            return self.reply("Please choose a quantity from 1 to 99, or say “remove”.")
        if milder:
            return await self.offer_milder(query, count, restaurant)
        removing = re.search(r"\b(remove|delete|hatao)\b", text)
        increment = re.search(r"\b(?:one more|ek aur|aur ek|\d+ more)\b", text)
        if removing or increment or not query and not restaurant and count is not None:
            items = [d for d in self.cart["items"] if not query or query in d["name"].lower()]
            if len(items) != 1:
                return self.reply("Which dish do you mean?")
            quantity = count or 1
            if removing:
                quantity = max(0, items[0]["quantity"] - count) if count else 0
            elif increment:
                quantity += items[0]["quantity"]
            return await self.edit(items[0], quantity)
        if not query and not restaurant and not re.search(
                r"\b(breakfast|lunch|dinner|snack|suggest|recommend|eat|light|nashta|khau|khaun|batao|"
                r"food|meal|spicy|hot|teekha|tikha|veg|vegetarian|eggetarian|jain|nonveg)\b", text):
            if re.search(r"\b(?:allergic|without|avoid|no)\b", text) and self.filters.get("exclude_allergens"):
                return self.reply("I’ll exclude dishes listing " + ", ".join(self.filters["exclude_allergens"]) +
                                  " for this order. What would you like?", actions=[action("Menu")])
            if self.limit is not None and "budget" in text:
                return self.reply(f"I’ll keep this order within ₹{self.limit}. Your saved budget is unchanged.",
                                  actions=[REVIEW])
            return self.reply("What dish or cuisine are you in the mood for?")

        return await self.find(text, query, count or 1, restaurant, hint)

    def cart_total(self):
        contents = summary(self.cart) or "Your cart is empty"
        return self.reply(f"{contents}. Total ₹{self.cart['total']}.",
                          actions=[REVIEW] if self.cart["items"] else [action("Menu")])

    def available_budget(self):
        cap = self.cart["budget"]
        return min(cap, self.limit) if self.limit is not None else cap

    async def alternatives(self, query, restaurant, filters, count, reason):
        remaining = max(0, self.available_budget() - self.cart["total"])
        choices = await related(self.tool, query, restaurant, filters, remaining // count,
                                self.profile, self.cart)
        if not choices:
            portions = f"{count} portions" if count > 1 else "one portion"
            return self.reply(f"{reason} No similar options fit ₹{remaining} for {portions}. "
                              "Would you like to browse the menu?", actions=[action("Menu"), DECLINE])
        description = "options from other restaurants" if restaurant and not query else "similar dishes"
        return self.offer_choices(choices, count, filters, f"{reason} Here are {description}.")

    def offer_choices(self, choices, count, filters, prompt):
        buttons = [action(f"{count} × {d['name']} · ₹{count*d['price']}",
                          f"Choose alternative {d['id']}") for d in choices] + [DECLINE]
        self.memory["options"] = dict(ids=[d["id"] for d in choices], count=count,
                                      prices={d["id"]: d["price"] for d in choices},
                                      offer_version=self.cart["version"], filters=filters, buttons=buttons)
        question = "Kaunsa chahiye?" if self.hinglish else "Which would you like?"
        return self.reply(f"{prompt} Your cart is unchanged. {question}", choices, buttons)

    async def browse(self, query, restaurant, filters, offset=0, count=1, cheap=False, hint=None):
        if not 1 <= count <= 99:
            return self.reply("How many portions would you like? Choose 1 to 99.")
        cap = self.cart["budget"]
        if self.limit is not None:
            cap = min(cap, self.limit)
        if hint == query and not restaurant:
            self.mode = "groq"
            query = hint
        result = await self.tool("search_restaurants", dict(
            filters, query=restaurant or query, max_price=cap//count, time_aware=not query, limit=50))
        if not result["ok"]:
            return self.reply(result["message"])
        dishes = matches(result, query, restaurant)
        if not dishes and hint and hint != query and query and not restaurant:
            self.mode = "groq"
            alternative = await self.browse(hint, "", filters, count=count, cheap=cheap)
            if alternative["dishes"]:
                alternative["text"] = "I couldn’t match that exactly. " + alternative["text"]
            return alternative
        if cheap:
            dishes.sort(key=lambda d: d["price"])
        page = dishes[offset:offset+3]
        city = self.profile["city"]
        if not page:
            if not offset and (query or restaurant):
                target = f" at {restaurant}" if restaurant else ""
                return await self.alternatives(query, restaurant, filters, count,
                    f"No matching dishes{target} in {city} within ₹{cap}.")
            return self.reply(f"No matching dishes in {city} within ₹{cap}. Try another cuisine or dish.")
        reply = self.options(page, count, f"Here are some options in {city} within ₹{cap}. Which would you like?")
        if offset + 3 < len(dishes):
            self.memory["options"]["menu"] = dict(query=query, restaurant=restaurant,
                                                   filters=filters, offset=offset+3, count=count, cheap=cheap)
            reply["actions"].append(action("Show more"))
        return reply

    async def offer_milder(self, query, count, restaurant):
        items = self.cart["items"]
        if not items:
            return self.reply("Your cart is empty. Which dish would you like a milder version of?")
        if len(items) != 1:
            return self.reply("I can only swap a dish when it’s the only item in your cart. "
                              "I’ve kept all your dishes.", actions=[REVIEW])
        current = items[0]
        if query and query not in current["name"].lower() and query != current["id"].lower():
            return self.reply(f"I only see {current['name']} in your cart. Which dish should I swap?")
        quantity = count or current["quantity"]
        cap = self.cart["budget"]
        if self.limit is not None:
            cap = min(cap, self.limit)
        result = await self.tool("search_restaurants", dict(self.filters, query=restaurant,
                                 max_price=cap // quantity, limit=50))
        if not result["ok"]:
            return self.reply(result["message"])
        choices = [d for d in matches(result, "", restaurant)
                   if d["spice_level"] < current["spice_level"] and suitable(d, self.filters)
                   and d["price"] * quantity <= cap]
        if not choices:
            return self.reply(f"I couldn’t find a milder option within ₹{cap}. Your cart is unchanged.",
                              actions=[REVIEW])
        dish = max(choices, key=lambda d: (d["restaurant_id"] == current["restaurant_id"],
                                           bool(query and query in d["name"].lower()), d["rating"]))
        total = quantity * dish["price"]
        button = f"Swap for ₹{total}"
        self.memory["pending"] = dict(kind="swap", version=self.cart["version"], button=button,
                                      swap=button, alternative=dict(dish=dish, quantity=quantity, replace=True))
        return self.reply(f"Swap {summary(self.cart)} for {quantity} × {dish['name']} from "
                          f"{dish['restaurant_name']} for ₹{total}? Spice drops from "
                          f"{current['spice_level']}/5 to {dish['spice_level']}/5.",
                          [dish], [action(button), DECLINE])

    async def find(self, text, query, count, restaurant, model_hint=None):
        allergies = set(self.profile["allergens"]) | set(self.filters.get("exclude_allergens", []))
        for ingredient, words in {"shellfish": "prawn|shrimp|crab", "egg": "egg", "peanut": "peanut"}.items():
            if ingredient in allergies and re.search(rf"\b({words})s?\b", query):
                return await self.alternatives(query, restaurant, self.filters, count,
                    f"I can’t add {query} because of your {ingredient} allergy.")
        hint = model_hint
        if self.mode == "local" and model_hint is None:
            hint, self.mode, self.usage = await suggest_query(text)
        args = dict(self.filters, query=restaurant or query, limit=50, time_aware=not query)
        available = self.cart["budget"]
        if self.limit is not None:
            available = min(available, self.limit)
        if available >= count:
            args["max_price"] = available // count
        result = await self.tool("search_restaurants", args)
        if not result["ok"]:
            return self.reply(result["message"])
        dishes = matches(result, query, restaurant)
        # Surface actual over-budget prices for specific requests without offering
        # to raise a chat ceiling. Saved budgets require their own consent.
        if not dishes and (query or restaurant) and "max_price" in args:
            args = {k: v for k, v in args.items() if k != "max_price"}
            result = await self.tool("search_restaurants", args)
            dishes = matches(result, query, restaurant)
        if not dishes and not restaurant and hint and hint != query:
            # An inferred substitution can only be offered for explicit selection.
            remaining = available - self.cart["total"]
            if remaining >= count:
                if model_hint:
                    self.mode = "groq"
                alt = await self.tool("search_restaurants", dict(args, query=hint, max_price=remaining//count))
                choices = matches(alt, hint, "")[:3] if model_hint else alt.get("dishes", [])[:3]
                if choices:
                    return self.offer_choices(choices, count, self.filters, "I couldn’t match that exactly.")
        if not dishes:
            target = query or "a dish"
            if restaurant:
                target += f" from {restaurant}"
            reason = f" excluding {', '.join(sorted(allergies))}" if allergies else ""
            return await self.alternatives(query, restaurant, self.filters, count,
                f"I couldn’t find {target} in {self.profile['city']}{reason} with your current filters.")
        if "light" in text:
            dishes = sorted(dishes, key=lambda d: not re.search("salad|idli|upma|khichdi|sprouts", d["name"].lower()))
        return await self.edit(dishes[0], count)

    def options(self, choices, count, prompt):
        self.memory["options"] = dict(ids=[d["id"] for d in choices], count=count)
        return self.reply(prompt, choices, [action(f"{count} × {d['name']}", f"Add {count} {d['id']}")
                                            for d in choices])

    async def edit(self, dish, quantity, replace=False, allow=False):
        if quantity and not suitable(dish, self.filters):
            return self.reply("This dish conflicts with your dietary restrictions.")
        current = self.cart
        other = [i for i in current["items"] if i["id"] != dish["id"]]
        switch = bool(other and other[0]["restaurant_id"] != dish["restaurant_id"])
        total = dish["price"] * quantity
        if not replace and not switch:
            total += sum(i["price"] * i["quantity"] for i in other)
        edit = dict(dish=dish, quantity=quantity, replace=replace)
        if quantity and self.limit is not None and total > self.limit:
            return await self.warning(total, self.limit, edit)
        if switch and not replace:
            button = f"Switch for ₹{total}"
            self.memory["pending"] = dict(kind="switch", version=current["version"], button=button,
                                          edit=dict(edit, replace=True))
            return self.reply(f"Replace your whole cart with {quantity} × {dish['name']} from "
                              f"{dish['restaurant_name']} for ₹{total}?", [dish], [action(button), DECLINE])
        result = await self.tool("add_to_cart", dict(dish_id=dish["id"], quantity=quantity,
                                                     replace=replace, allow_over_budget=allow))
        if result.get("error") == "over_budget":
            return await self.warning(result["total"], result["limit"], edit, result)
        if not result["ok"]:
            return self.reply(result["message"])
        return await self.preview(result["cart"], allow)

    async def warning(self, total, limit, edit=None, problem=None):
        text = f"₹{total} is ₹{total-limit} over your ₹{limit} limit. Your cart hasn’t changed."
        if self.hinglish:
            text = f"₹{total} banenge, ₹{limit} ke budget se ₹{total-limit} zyada. Cart abhi wahi hai."
        if problem and problem.get("warning") == "strong":
            text = "High spend warning. " + text
        pending = dict(version=self.cart["version"], edit=edit)
        buttons = []
        choices = []
        if problem and problem.get("tomorrow") is not None:
            text += f" That would leave ₹{problem['tomorrow']} for tomorrow."
        quantity = edit["quantity"] if edit else 1
        cap = min(limit, self.cart["budget"])
        if cap >= quantity > 0:
            alternatives = await self.tool("search_restaurants", dict(self.filters, max_price=cap//quantity, limit=30))
            choices = alternatives.get("dishes", [])
            if choices:
                # Prefer a savoury replacement for a savoury dish.
                spicy = bool(edit and edit["dish"]["spice_level"])
                dish = max(choices, key=lambda d: (bool(d["spice_level"]) == spicy, d["rating"], -d["price"]))
                price = dish["price"] * quantity
                button = f"Swap for ₹{price}"
                pending.update(kind="swap", button=button, swap=button,
                               alternative=dict(dish=dish, quantity=quantity, replace=True))
                text += (f" Replace the whole cart with {quantity} × {dish['name']} "
                         f"from {dish['restaurant_name']} for ₹{price}?")
                buttons.append(action(button))
                choices = [dish]
        if problem:
            button = f"Allow ₹{total}"
            pending.update(kind="budget", button=button)
            text += f" Choose “{button}” to approve the higher amount for this cart only."
            buttons.append(action(button))
        if buttons:
            self.memory["pending"] = pending
            buttons.append(DECLINE)
        return self.reply(text, choices, buttons)

    async def preview(self, cart, allow=False):
        if not cart["items"]:
            return self.reply("Your cart is empty. What would you like?")
        if any(not suitable(item, self.filters) for item in cart["items"]):
            return self.reply("Please remove items that conflict with your dietary restrictions.")
        self.cart = cart
        if self.limit is not None and cart["total"] > self.limit:
            return await self.warning(cart["total"], self.limit)
        result = await self.tool("preview_order", {"allow_over_budget": allow})
        if result.get("error") == "over_budget":
            return await self.warning(result["total"], result["limit"], problem=result)
        if not result["ok"]:
            return self.reply(result["message"])
        cart = result["cart"]
        total = cart["total"]
        button = f"Confirm ₹{total}"
        self.memory["pending"] = dict(kind="checkout", button=button,
                                      ids={"confirmation_id": result["confirmation_id"]})
        remaining = f" ₹{self.limit-total} left in your budget." if self.limit is not None else ""
        question = "Order place kar doon?" if self.hinglish else "Place this order?"
        return self.reply(f"{summary(cart)} from {cart['restaurant_name']} comes to ₹{total}."
                          f"{remaining} Estimated delivery in {cart['eta']} minutes. {question}",
                          cart["items"], [action(button), DECLINE])

    async def approve(self, pending, text):
        if pending["kind"] != "checkout":
            result = await self.tool("view_cart", {})
            if not result["ok"] or result["cart"]["version"] != pending["version"]:
                return self.reply("Your cart changed. Please review it again.", actions=[REVIEW])
            self.cart = result["cart"]
            if pending.get("swap", "").lower() == text or pending["kind"] == "swap":
                return await self.edit(**pending["alternative"])
            if pending["edit"]:
                return await self.edit(**pending["edit"], allow=pending["kind"] == "budget")
            return await self.preview(self.cart, allow=True)
        result = await self.tool("place_order", pending["ids"])
        if not result["ok"]:
            return self.reply(result["message"], actions=[REVIEW])
        if result.get("requires_second_confirmation"):
            total = result["total"]
            button = f"Confirm again ₹{total}"
            pending["ids"] = dict(pending["ids"], second_confirmation_id=result["second_confirmation_id"])
            pending["button"] = button
            self.memory["pending"] = pending
            return self.reply(f"₹{total} is above ₹2,000. Please confirm ₹{total} a second time "
                              "to place this order.", actions=[action(button), DECLINE])
        order = result["order"]
        self.memory.clear()
        self.memory["last_order"] = order["id"]
        return self.reply(f"Order {order['id']} placed for ₹{order['total']}. "
                          f"Estimated delivery in {order['eta']} minutes.",
                          actions=[action("Track order")], order=order)


async def respond(message: str, memory: dict, profile: dict, tool) -> dict:
    return await Turn(memory, profile, tool).run(message)
