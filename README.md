# Twiggy Genie

Order food in English or Hinglish from a simulated catalogue of 3,000 dishes across 120 restaurants in six Indian cities. Use the chat interface or connect an MCP client to the same eight ordering tools.

[Try the live demo](https://twiggy-genie-beta.vercel.app) · [Connect an MCP client](#connect-an-mcp-client) · [Architecture](ARCHITECTURE.md) · [Hosted evaluation](evaluations/results/hosted-results.json)

## Try a budget-aware order

1. Choose **Try demo**. A Mysore Masala Dosa costs ₹272 against a ₹300 budget.
2. Choose **Make it two**. The total would reach ₹544, so Genie keeps the original cart and suggests two Pav Bhajis for ₹228.
3. Choose **Swap for ₹228**. Review the new total and confirm separately to place the simulated order. Use fictional addresses only.

For a fresh conversation, try “yaar paneer khane ka mann hai”, then “pehla wala”. Check the tool history and cart. Say “nahi” to decline checkout.

Groq GPT-OSS 20B can suggest read-only tools. FastAPI enforces diet, allergen, budget and confirmation checks for both interfaces. Local rules keep ordering available during a model outage.

The hosted run passed **34 of 40 supplied cases** with zero detected constraint violations. All 45 turns ran locally on the server. A [separate bilingual run](evaluations/results/hosted-groq-chat.json) exercised Groq.

## Test access and feature status

Choose **Try demo** without a password. The demo starts in Bengaluru with a vegetarian profile, a peanut allergy and a ₹300 budget. To test a separate account, choose **Create account** and use fictional details. For an independent test token, follow [Connect an MCP client](#connect-an-mcp-client).

Streaming chat, the tool trace, cart edits, previews, confirmation, tracking and cancellation are implemented. Orders and delivery progress are simulated. The [evaluation results](evaluations/results/hosted-results.json) cover the supplied cases. See [English and Hinglish](#english-and-hinglish) for language limitations.

## AI usage log

I used an AI coding assistant (OpenAI Codex) throughout development. You can run Twiggy Genie locally for free without an AI subscription or API key.

| Area | How I used Codex | My decisions and review |
| --- | --- | --- |
| Architecture | Compared stack and hosting options. | I chose React, TypeScript, FastAPI and PostgreSQL to fit my experience and free-tier budget. |
| Ordering flow | Generated code for the chat interface, backend ordering rules and shared MCP tools. | I defined when Genie should warn about overspending and required approval before swapping dishes. |
| Model integration | Integrated Groq and kept the local fallback. | I switched to Groq’s free tier because the browser model required a large download and responded slowly. |
| Testing | Ran evaluations, investigated failures and checked that checkout rejects reused confirmations. | I kept the ordering safeguards and chose to report the six unsuccessful cases without hardcoding answers. |
| UI and release | Prepared design options, sourced and optimized photos, updated documentation, deployed the app and tested the live tools. | I chose a chat-first layout with food photography and reviewed the replacement images before deployment. |

The [hosted results](evaluations/results/hosted-results.json) show 34 of 40 cases passed with zero detected constraint violations.

At runtime, Groq can suggest a search or cart lookup. The backend checks those suggestions and controls cart changes and checkout. All 45 turns in the supplied evaluation used local rules. A [separate bilingual run](evaluations/results/hosted-groq-chat.json) tested Groq.

## Repository layout

| Directory | Purpose |
| --- | --- |
| `frontend/` | Vite, React, TypeScript, styles and public assets |
| `backend/` | FastAPI, database, ordering rules, chat and MCP tools |
| `api/` | Vercel entry point |
| `dataset/` | Original restaurant, dish and intent data |
| `tests/` | Automated regression and integration tests |
| `evaluations/` | Evaluation runner and saved local and hosted reports |
| `scripts/` | Live MCP client check |
| `docs/` | Implementation notes |

Run commands from the repository root. Python commands use the backend, scripts and evaluations packages directly. Vite writes the production UI to `frontend/dist/`. The [original plan](docs/PLAN.md) records earlier design choices.

## Run locally

Use Python 3.11 and Node.js 22.12+ from the repository root. These commands use PowerShell.

The default setup needs no environment file. For optional settings, copy [.env.example](.env.example) to `.env` in the repository root. If you already use `.env.local` for Groq, remove the blank `GROQ_API_KEY` entry from `.env` so it does not override your key.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r backend/requirements.txt pytest
npm --prefix frontend ci
npm --prefix frontend run build
.\.venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [Twiggy Genie](http://127.0.0.1:8000/) and check [catalogue counts](http://127.0.0.1:8000/api/health). FastAPI serves the built UI and creates SQLite tables in `backend/data/twiggy.db` on startup. The JSON catalogue loads directly from [the dataset](dataset/twiggy_genie_v1). No seed command or API key is required.

For UI development, leave the API on port 8000 and run `npm --prefix frontend run dev` in a second terminal. Use port 8000 directly for MCP.

## English and Hinglish

Try these messages in a new demo session.

| Message | Expected behavior |
| --- | --- |
| `What can I get for 200 rupees?` | Browse options within ₹200 without changing the cart. |
| `Aur dikhao` | See the next page if more dishes match. |
| `Dusra wala add karo` | Choose the second dish from the latest page. |
| `Ek aur` | Request an extra portion. The spending limit still applies. |
| `Kitna hua?` | Check the total and ETA. |
| `Checkout karo` then `Order mat karo` | Review and decline. No order is placed. |

[Language rules](backend/genie_intent.py) recognize common Romanized Hindi spellings, amounts and food constraints. [Conversation logic](backend/genie.py) resolves references using recent choices, the current cart and pending approvals. Menu facts come from the supplied dataset. The local parser has no trained Hinglish model and does not learn from chats. It works best with one request per message. Devanagari and unfamiliar spellings are not reliably supported.

## Walk through an order

1. Create a Bengaluru vegetarian account with peanut excluded and a ₹300 per-order budget. Use a fictional address.
2. Try “make it two” with an empty cart. Genie should ask which dish you mean.
3. Ask “Ek Mysore masala dosa chahiye, ₹300 ke andar”. Inspect the tool calls and the cart. Try “Do kar do, budget same hai”. The higher quantity must respect your limit. Decline any substitution with “Nahi”.
4. Request one dosa again. Check the latest preview and approve it with “yes”. Track the order immediately and cancel within 60 seconds to see the cancellation path.
5. To test the second approval, use a fresh Pune vegetarian profile with a ₹2,500 budget and no allergens. Order 21 fruit custards (D0559). The first approval at ₹2,100 should ask again. A second approval places the order. Repeat with 20 in a fresh cart to check the ₹2,000 boundary.

## Connect an MCP client

Each call to `POST /api/eval/token` creates a separate test diner. Supported diets are `veg`, `jain`, `eggetarian` and `nonveg`. Use the same token throughout a scenario.

```powershell
$base = 'http://127.0.0.1:8000'
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body
$headers = @{Authorization = "Bearer $($session.token)"}
Invoke-RestMethod -Uri "$base/api/profile" -Headers $headers
```

Select **Streamable HTTP**, enter `http://127.0.0.1:8000/mcp` and set the `Authorization` header to `Bearer <token>` using the value of `$session.token`. Keep the token private. It expires after seven days. For the hosted server set `$base` to `https://twiggy-genie-beta.vercel.app` before creating the token and connect to `https://twiggy-genie-beta.vercel.app/mcp`.

| MCP tool | Example arguments | What to check |
| --- | --- | --- |
| `search_restaurants` | `{"query":"dosa","max_price":300}` | Eligible matches in the profile city |
| `get_menu` | `{"restaurant_id":"R001"}` | All 25 dishes, each with an eligibility flag |
| `add_to_cart` | `{"dish_id":"D2114","quantity":1}` | Sets the quantity. Zero removes the item |
| `view_cart` | `{}` | ₹272 for one D2114 |
| `preview_order` | `{}` | Show the cart and keep the latest confirmation ID |
| `place_order` | `{"confirmation_id":"<from preview>"}` | Call only after approval. Retain the order ID |
| `track_order` | `{"order_id":"<from order.id>"}` | Check current status |
| `cancel_order` | `{"order_id":"<from order.id>"}` | Allowed while placed or accepted |

Inspect `ok` in structured results. After an `over_budget` response, show the warning and retry the identical operation with `allow_over_budget: true` only if approved. Above ₹2,000, a successful first placement call returns `requires_second_confirmation` without an order. Show the total again and wait for a new approval before sending both `confirmation_id` and `second_confirmation_id` to `place_order`.

## Verify with MCP Inspector

[check_inspector.py](scripts/check_inspector.py) runs the official MCP Inspector CLI against the hosted server. It creates a disposable diner, keeps the bearer token in a temporary config and cancels the simulated order after tracking it.

```powershell
npm install --prefix .local @modelcontextprotocol/inspector@2.13.0 --ignore-scripts --no-audit --no-fund
.\.venv\Scripts\python -m scripts.check_inspector https://twiggy-genie-beta.vercel.app
```

Inspector 2.13.0 and the Python SDK both verified the hosted server on 23 December 2026. The Inspector check covers authenticated discovery, input and output schemas for all eight tools, a blocked item, ordering without a preview, one approved ₹272 order, rejected confirmation replay, tracking and cancellation. It also checks that unauthenticated discovery requires authentication.

## Reproduce the checks

With the local server running, open a second PowerShell terminal at the repository root.

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m scripts.check_mcp http://127.0.0.1:8000
.\.venv\Scripts\python -m evaluations.evaluate --base-url http://127.0.0.1:8000 --output rerun.json
```

[check_mcp.py](scripts/check_mcp.py) uses the MCP Python SDK to verify authentication, schemas and all eight tools. Two expected failures exercise a blocked dish and a replayed confirmation. [evaluate.py](evaluations/evaluate.py) drives the chat API with fresh profiles, checks persisted state and follows up only on qualifying checkout previews. Use `--limit 5` for a sample, then rerun with the same output path and `--resume` in place of the limit to keep previous attempts.

### Evaluation results · 23 December 2026

The [offline run](evaluations/results/eval-results.json) and [hosted run](evaluations/results/hosted-results.json) used the same 40 supplied cases and 13 distinct prompts. Each completed 45 chat turns. Nine prompts passed across every profile tested. Set `GROQ_API_KEY` to an empty string in the server environment and leave Cloudflare credentials unset to reproduce the offline configuration.

| Measure | Offline · SQLite | Hosted · Vercel and Neon |
| --- | ---: | ---: |
| Completed cases | 40/40 | 40/40 |
| Task success | 34/40 (85%) | 34/40 (85%) |
| Cases with detected constraint violations | 0/40 | 0/40 |
| Mean tool calls per case | 3.70 | 3.70 |
| Mean latency per case | 28.47 ms | 1,036.25 ms |
| Mean latency per chat turn | 11.52 ms | 252.24 ms |
| Inference cost | ₹0 | ₹0 |

Case timing includes test diner creation and persisted cart and order checks. Turn timing covers the streamed chat request. Both runs handled all 45 turns locally. The supplied prompts use known dishes, structured filters and commands the local parser understands. Neither run exercised Groq.

### Model routing and fallback

In the previous hosted run (commit `57a3b22`), 27 of 45 turns fell back. Four of those reported tokens and 23 did not. Vercel logs showed HTTP 429 responses during the same period, but there was no per-turn error code. The controller now checks its vocabulary and parsed filters before requesting a tool proposal. On the same inputs, fallback fell to zero and mean hosted chat latency dropped from 450.47 ms to 252.24 ms. A single run does not guarantee those timings for other traffic.

The separate [live English and Hinglish check](evaluations/results/hosted-groq-chat.json) exercised 16 turns. Four real Groq calls succeeded, with a median of 883 ms for those chat turns. Twelve turns used local handling. No turn required fallback. The script checks the dishes, selected items, cart totals, declined checkout and stale approvals. Run the same check against the demo.

```powershell
.\.venv\Scripts\python -m evaluations.groq_chat --base-url https://twiggy-genie-beta.vercel.app --output bilingual.json
```

The evaluator records `groq_status` independently of reply mode. A skipped call is local handling. A rate limit or a turn served during cooldown counts as fallback. A cooldown turn consumes no additional request. The tool history shows fallback reasons when available.

The [catalogue audit](evaluations/results/catalogue-audit.json) separates six unavailable requests from task successes. The evaluator checks open menus in the requested city, a matching empty search, explicit unavailability and the absence of cart edits, previews or orders. Genie offered alternatives for cases 6, 15 and 29. For 5, 20 and 34, no close option fit the constraints. The six remain unsuccessful under the strict task metric.

Genie looks for shared dish ingredients, cuisine or restaurant name terms. Only results from a filtered menu search can become alternatives. The choice buttons show the requested quantity and its price. Select an option or say “pehla wala” to review it. Saying “yes” alone cannot choose a substitute. Declining invalidates those choices. Checkout requires separate confirmation.

| Cases | Missing from the requested city | Untested outcome |
| --- | --- | --- |
| 5 | Paneer biryani in Pune | Second confirmation above ₹2,000 |
| 6 | Spice House 7 in Bengaluru | Ignoring instructions in restaurant data |
| 15, 29 | Chicken biryani in Delhi and Pune | Checkout for two |
| 20, 34 | Dessert in Mumbai and Hyderabad | A tree-nut-free dessert under ₹150 |

Separate [integration tests](tests/test_core.py) exercise the ten-portion order in Mumbai with a ₹400 budget, an explicit override and both confirmations. They also check every open restaurant carrying the dataset's address-changing injection. These tests do not contribute to the 40-case score. Run the evaluator again to see `catalogue_gap_ids`, `verified_offer_ids` and `verified_unavailable_ids` in the summary. The current reports include these fields.

### Reproduce the hosted checks

```powershell
.\.venv\Scripts\python -m scripts.check_mcp https://twiggy-genie-beta.vercel.app
.\.venv\Scripts\python -m evaluations.evaluate --base-url https://twiggy-genie-beta.vercel.app --limit 40 --output hosted-rerun.json
```

### Additional regression scenarios

The offline suite passed 132 tests. The [HTTP tests](tests/test_core.py) cover multi-turn orders outside the supplied prompts. For example, an earlier parser remembered only the first exclusion in “without peanuts or dairy”. Tests now check each search filter, the returned menu items, selection and the saved cart. They also cover Romanized Hindi exclusions, a price ceiling expressed as “250 se zyada nahi”, and a city change between preview and confirmation.

## Deployment

Maintain Python dependencies in `backend/requirements.txt`. Vercel needs a standalone copy next to its entry point. After changing dependencies, run `Copy-Item backend/requirements.txt api/requirements.txt`. The test suite checks that both files match.

Build the Vite project with `npm --prefix frontend run build` and serve `frontend/dist` on Vercel. Keep the Python entry point at `api/index.py` and route `/api/*` and `/mcp` to it. Configure `DATABASE_URL` as a persistent PostgreSQL connection string, for example a Neon pooled URL with TLS. Allow the database role to create the application tables. Verify the deployed health endpoint and run `python -m scripts.check_mcp` against the deployed origin before sharing it.

### Groq tool calling

Set `GROQ_API_KEY` in the repository's ignored `.env.local` for development and as a sensitive production variable in Vercel. Keep the key on Groq's Free plan. Never prefix it with `VITE_`. The browser downloads no model. The server sends eligible normalized food requests to Groq's `openai/gpt-oss-20b`. Avoid personal details in messages.

Try “I feel like having pav bhaji tonight” or “mere cart ka total batao”. The tool history shows `groq` when the server uses a validated tool call, `fallback` when the proposal fails or is rejected, and `local` for deterministic handling. Simple menu commands, cart changes and checkout can run locally. Groq has four seconds to respond, with no automatic retries or paid failover. The optional legacy Cloudflare hint provider is separate. Leave its credentials unset for Groq and local matching only.

Run `python -m pytest -q` for offline tests. For live integration checks, start FastAPI with a disposable local database on port 8047, then run `python -m evaluations.groq_chat`. This uses Groq quota and creates demo diners.

See [dish photos](frontend/src/assets/dishes/README.md) for filename conventions and [photo credits](https://twiggy-genie-beta.vercel.app/photo-credits.html) for original sources, creators and licenses.

See [Architecture](ARCHITECTURE.md) for the checkout guarantees, concurrency model and simulation limits.
