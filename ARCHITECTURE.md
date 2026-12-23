# How Twiggy Genie places an order

The central design decision is to keep permission to order in the commerce service. Genie can misunderstand a message, a second browser tab can change the cart, and an MCP client can retry a request. Each path reaches the same checkout checks.

```text
React UI ── /api/chat ─────── Genie ────────────┐
React UI ── /api/tools/{name} ──────────────────┤
MCP client ── /mcp (Streamable HTTP) ───────────┤
                                                ▼
                                     FastMCP tool registry
                                                │
                                      commerce.call(state)
                                       /                 \
                              JSON catalogue      SQLite or PostgreSQL
```

## One diner per request

[main.py](backend/main.py) resolves the bearer token before a protected request and binds the diner ID to the request context. Tools accept no caller-supplied diner ID. Registration hashes passwords with Argon2. [store.py](backend/store.py) stores digests of random session tokens with a seven-day expiry. Each evaluation token starts with a separate account, empty cart and empty history.

The diner row holds a JSON document containing profile, cart, previews, chat memory, budget plans and orders. This keeps a checkout atomic with one row lock in PostgreSQL. Local SQLite serializes writes with `BEGIN IMMEDIATE`. The trade-off is that reading and rewriting the document grows more expensive with order history. A larger service could move orders into an indexed table and maintain a daily spending ledger.

## A turn can lose a race

[protocol.py](backend/protocol.py) registers eight FastMCP tools with validated arguments and structured responses. External MCP requests use the HTTP transport. Genie and the REST tool endpoint invoke the same SDK registry in process, avoiding an HTTP round trip per call.

Direct tool writes run in a database transaction. A chat turn instead takes a snapshot, runs tools on a private copy and compares the original to the locked row before committing. This keeps the database connection free during optional model inference. If another request changed the row, Genie discards its copy and asks the diner to review the cart.

The chat endpoint streams newline-delimited JSON. Tool events provide progress. Placement events wait for the commit. The server emits the completed reply in word-sized chunks followed by a final cart snapshot. The optional model call finishes before these text chunks begin.

## Finding an eligible meal

[catalog.py](backend/catalog.py) indexes the supplied JSON by stable IDs at import. Search filters by city, `is_open`, profile restrictions and requested criteria before ranking. Listed hours are descriptive. Menu lookup returns the full menu with eligibility flags. The server checks eligibility again on cart edits, preview and placement.

ETA adds preparation time to great-circle travel at 24 km/h, rounded up to whole travel minutes. Without coordinates the app uses the average restaurant location in the selected city. The cart takes the longest dish ETA. Time-aware ranking uses dish-name preferences by hour in India, so an explicit food query can still match outside its usual meal time.

[genie_intent.py](backend/genie_intent.py) extracts quantities, prices, dietary constraints and English or Hinglish food terms. [genie.py](backend/genie.py) uses conversation state to interpret edits. An ambiguous “make it two” needs a dish before a write. A clear edit changes the preview and requires fresh approval.

FastAPI first parses the request using temporary memory. Known menu phrases, filter-only searches, direct commands and quantity changes can stay local. A match in the vocabulary only identifies a search phrase. Authenticated tools still determine whether the dish can be ordered in this city.

For unresolved requests, Groq GPT-OSS 20B can propose one read-only `search_restaurants` or `view_cart` call within four seconds. A cart read uses the current turn's authenticated snapshot. A nonempty search phrase must occur in the message. The server derives quantities, limits, dietary exclusions and restaurant constraints separately. When exact matching fails, an inferred alternative requires explicit selection. Model text never authorizes writes.

HTTP 429 starts a short cooldown on that server instance. The client uses a numeric Retry-After value bounded to 1–60 seconds, defaulting to six seconds. During cooldown, eligible turns use local matching and still count as fallback. Independent Vercel instances do not share this timer. The final chat event records a fixed `groq_status` label without provider response bodies, keys or user identifiers.

Separately configured Cloudflare hints can receive search utterances on the legacy path. Neither model receives tool credentials, profile documents or restaurant descriptions.

## From cart to receipt

1. **Edit.** [commerce.py](backend/commerce.py) builds a candidate cart from one restaurant. Quantity is absolute. Zero removes a line. A restaurant switch requires replacement. A failed edit preserves the previous items. Successful edits advance the revision and clear old previews.
2. **Resolve budget.** An overage creates an offer bound to the revision, candidate items, available budget, total and Indian calendar day. Even a client sending approval on the first attempt must see the offer first. Accepting it allows that basket to proceed to review.
3. **Preview.** The server stores a random confirmation ID with the current revision, total, day and five-minute expiry. A new preview replaces the previous one. Profile updates invalidate it too.
4. **Place.** The server checks the preview, eligibility, budget and total again. Above ₹2,000 it first returns a second ID and leaves the cart intact. The next request must supply both IDs. On success the transaction records the order, empties the cart and invalidates the preview. Concurrent retries can create at most one order from that preview.
5. **Track.** Elapsed time moves the simulation through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` every 30 seconds. Only the first two stages permit cancellation. Deriving status on read avoids a background worker.

[test_isolation_and_replay](tests/test_core.py) races two placements against one preview. The same file tests the ₹2,000 boundary. [Chat tests](tests/test_genie.py) use a small substitute menu to check refusals, stale buttons and separate approvals for a substitution, budget exception or checkout.

## Spending across days

The default budget applies per order. In weekly mode the daily allowance is the weekly target divided by seven, rounded down to whole rupees. Only uncancelled weekly purchases count. Unused allowance expires. Excess carries forward and can reduce several days to zero. Changing an active weekly target takes effect the following day in India.

For example, ₹3,500 per week gives ₹500 a day. A ₹350 lunch leaves ₹150. A ₹250 dinner would take spending to ₹600, triggering the stronger warning at 20% over the daily allowance. If approved and placed, tomorrow starts at ₹400. Cancelling that dinner removes the deduction.

## Limits

- A third-party client controls its own interface. The server verifies the sequence of requests and matching IDs. It cannot verify that the client actually displayed the total or obtained human consent.
- Local language matching has a limited vocabulary. The [evaluation report](evaluations/results/eval-results.json) measures the supplied cases, including repeated prompts and unavailable foods. It does not establish reliability on arbitrary dialogue.
- Dish flags come from the dataset. Cross-contact, real stock, road traffic, payment and dispatch are outside the simulation.
- The public token endpoint creates persistent test accounts. A longer-running deployment would need abuse controls and a retention policy for test data.
