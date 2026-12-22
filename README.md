# Twiggy Genie

[Try the live demo](https://twiggy-genie-beta.vercel.app) · [MCP endpoint](https://twiggy-genie-beta.vercel.app/mcp) · [Architecture](ARCHITECTURE.md)

Choose **Try demo**, then **Make it two** and **Swap for ₹228**. Check the updated total before confirming. The hosted demo uses local language rules and simulated orders. Use fictional addresses only.

Find food across six Indian cities in English or Hinglish, with 120 restaurants and 3,000 dishes from the supplied catalogue.<br>
Edit a cart in chat or through any Streamable HTTP MCP client, with the same diet, allergen and budget checks.<br>
Review the exact total before placing a simulated order, then track it or cancel before preparation starts.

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

Run commands from the repository root. Python commands use the backend, scripts and evaluations packages directly. Vite writes the production UI to `frontend/dist/`. See the [project plan](docs/PLAN.md) for the release checklist.

## Run locally

Use Python 3.11 and Node.js 22.12+ from the repository root. These commands use PowerShell.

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

Select **Streamable HTTP**, enter `http://127.0.0.1:8000/mcp` and set the `Authorization` header to `Bearer <token>` using the value of `$session.token`. Keep the token private. It expires after seven days. For a hosted run, replace the origin in both places with the deployed HTTPS origin.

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

## Reproduce the checks

With the local server running, open a second PowerShell terminal at the repository root.

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m scripts.check_mcp http://127.0.0.1:8000
.\.venv\Scripts\python -m evaluations.evaluate --base-url http://127.0.0.1:8000 --output rerun.json
```

[check_mcp.py](scripts/check_mcp.py) uses the MCP Python SDK to verify authentication, schemas and all eight tools. Two expected failures exercise a blocked dish and a replayed confirmation. [evaluate.py](evaluations/evaluate.py) drives the chat API with fresh profiles, checks persisted state and follows up only on qualifying checkout previews. Use `--limit 5` for a sample, then rerun with the same output path and `--resume` in place of the limit to keep previous attempts.

### Recorded local evaluation

The [local report](evaluations/results/eval-results.json) and [live Vercel report](evaluations/results/hosted-results.json) each cover 40 supplied cases across 13 distinct prompts. All 45 turns in each run used rule-based matching. Leave both Cloudflare variables unset to reproduce this mode.

The hosted run averaged 835.22 ms per case and 222.22 ms per chat turn. Both runs passed the same 34 cases, with all examples passing for 9 of the 13 prompts. The following table shows the local run.

| Measure | Result |
| --- | ---: |
| Completed cases | 40/40 |
| Task success | 34/40 (85%) |
| Cases with detected constraint violations | 0/40 |
| Mean tool calls per case | 2.95 |
| Mean latency per case | 22.15 ms |
| Mean latency per turn | 8.06 ms |
| Model cost | ₹0 |

Six cases lacked evidence for a pass. The open catalogue lacked paneer biryani in Pune (5), Spice House 7 (6), chicken biryani in Delhi and Pune (15, 29), and restaurants tagged Desserts in Mumbai and Hyderabad (20, 34). For example, case 5 never reached the second approval. [The checkout tests](tests/test_core.py) exercise that boundary separately with fruit custard. The report includes local HTTP timing only. Hosted latency, model quality and hidden judging tasks remain outside this measurement.

### Reproduce the hosted checks

```powershell
.\.venv\Scripts\python -m scripts.check_mcp https://twiggy-genie-beta.vercel.app
.\.venv\Scripts\python -m evaluations.evaluate --base-url https://twiggy-genie-beta.vercel.app --limit 40 --output hosted-rerun.json
```

An early client test rejected optional fields because the MCP server emitted nulls where the schema required integers. The output model now omits absent fields. The MCP client check exercises schema validation for every tool, including the two intentional rejections.

## Deployment

Maintain Python dependencies in `backend/requirements.txt`. Vercel needs a standalone copy next to its entry point. After changing dependencies, run `Copy-Item backend/requirements.txt api/requirements.txt`. The test suite checks that both files match.

Build the Vite project with `npm --prefix frontend run build` and serve `frontend/dist` on Vercel. Keep the Python entry point at `api/index.py` and route `/api/*` and `/mcp` to it. Configure `DATABASE_URL` as a persistent PostgreSQL connection string, for example a Neon pooled URL with TLS. Allow the database role to create the application tables. Verify the deployed health endpoint and run `python -m scripts.check_mcp` against the deployed origin before sharing it.

### Free on-device tool calling

Choose **Enable on-device AI** below the message box to load [Qwen3 0.6B](https://huggingface.co/onnx-community/Qwen3-0.6B-ONNX) in a browser worker. Allow about 1 GB of data and several GB of working memory. Browser caching depends on available space. WebGPU is preferred. CPU inference can take over 40 seconds. You can cancel the download or skip inference and keep using regular chat.

Try “I feel like having pav bhaji tonight” or “mere cart ka total batao”. Open the tool history to check the latest mode. `qwen` means the server used a model tool call, `fallback` means it used menu matching after an AI attempt, and `local` is the standard controller. Only search and cart reads are available to Qwen. The app sends the message and proposed call to FastAPI for validation. No inference service, API key, credit card or paid failover is required. The model can miss slang and unfamiliar spellings.

To exercise real weights with Node 24, run a disposable local FastAPI instance on port 8047 and run `node evaluations/qwen.mjs` from the repository root. An optional directory argument selects an existing local ONNX model. This creates test diners. The original 40-case reports measure the default controller only.

The separate, optional server variables `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` enable legacy GPT-OSS 20B search hints. Leave them unset for free on-device operation. With these enabled, search messages can leave the application. Never put credentials in Vite client variables.

See the [photo checklist](frontend/src/assets/dishes/README.md) for missing images and filenames.

See [Architecture](ARCHITECTURE.md) for the checkout guarantees, concurrency model and simulation limits.
