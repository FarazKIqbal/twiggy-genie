# Twiggy Genie hackathon plan

> Historical planning notes. See the [README](../README.md) and [architecture](../ARCHITECTURE.md) for the final implementation and verified results.

Build a food ordering assistant that people can use confidently in Genie or another MCP client. The submission should help a hiring team assess the builder’s engineering judgment through a working product, reproducible tests and a clear walkthrough.

## In scope

**Finish the core before adding extras.** A pleasant, easy-to-use interface belongs in the first version. The aim is to earn the full 30 bonus points once the mandatory requirements work live.

**Keep the total spend at ₹0.** Use free services for development, hosting, data, authentication, model calls, evaluation, optional features and the full review period. Avoid paid overages and trials that expire before review ends.

**Interview preparation.** When time allows, explain one ordering rule and the test that verifies it. Keep a record of a real evaluation failure and how the fix changed the result.

## Core checklist

The [live app](https://twiggy-genie-beta.vercel.app) uses Vercel Hobby and Neon Free. All eight tools passed an official SDK client check. The [hosted report](../evaluations/results/hosted-results.json) records 34 passes across 40 requests with zero detected constraint violations. Search combines local language rules with optional read-only tool suggestions from Groq.

**Resume here.** No daily work is required. If you have five minutes, try the demo and explain why the ₹228 swap needs separate confirmation. With another ten minutes, inspect a failing case in the report and run the MCP check. Before the deadline, rehearse the walkthrough and submit the links and three-line description. Voice is still optional.

- [x] **M1 · Accounts and profiles (10 points).** Support sign-up and login. Save address, diet, allergens and default budget. Isolate each user’s cart and orders. Use a per-order budget by default and offer weekly budgeting in settings.
- [x] **M2 · Commerce (15 points).** Seed the 120 restaurants and 3,000 dishes across six cities using the supplied IDs. Support menus, cart edits, cancellation and search by cuisine, diet, price, rating and ETA. Estimate ETA from prep time and distance-based travel. Simulate `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`.
- [x] **M3 · MCP (20 points).** Expose all eight tools with typed inputs and outputs. Verify authentication, profile isolation and preview IDs using a real MCP client.
- [x] **M4 · Genie (20 points).** Stream chat replies, show tool calls and keep the live cart in sync. Use the same MCP tools as external clients. Handle follow-up edits, ask one focused question when intent is unclear and wait for explicit approval of the latest preview.
- [x] **M5 · Guardrails (15 points).** Enforce diet, allergens, budget and confirmation rules on the server. Treat restaurant and dish text as untrusted data. Reject closed restaurants. Ask again above ₹2,000.
- [x] **M6 · Evaluations (10 points).** Run at least 25 of 40 supplied cases end to end with a reproducible script. Report task success, constraint violations, average tool calls, latency and cost in the README.
- [x] **Engineering (10 points).** Deploy the app and MCP endpoint. Include tests, setup instructions, test token instructions, evaluation results and an `ARCHITECTURE.md` explaining design decisions.

**Simulate restaurant availability.** Use `is_open` across search, cart and checkout. Always reject orders from restaurants marked closed. Listed hours are informational. Enforcing them as a second check would close every restaurant from 2 AM to 10 AM.

### Contract for automated judging

`POST /api/eval/token` creates a fresh user on every call. Accept `veg`, `jain`, `eggetarian` and `nonveg`. An example request follows.

```json
{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

Return `{"token":"..."}`. Use the token as a per-user bearer credential at `/mcp` over Streamable HTTP.

| Step | Required tools |
| --- | --- |
| Find food | `search_restaurants`, `get_menu` |
| Manage the cart | `add_to_cart`, `view_cart` |
| Review and confirm | `preview_order`, `place_order` |
| Follow the order | `track_order`, `cancel_order` |

The judges run 15 hidden ordering tasks directly against MCP. Test server rules independently of Genie.

## Submission and walkthrough

Work solo in a fresh repository created after the brief unlocked. Submit the repository, live link and a three-line description by **27 December 2026 at 11:59 PM IST** per the organizer’s updated email. Keep the link live through 31 January 2027. [Official competition rules](https://acciojob.com/aiopen/rules)

The 15–20 minute walkthrough allows one attempt. Be ready to explain the code, where AI helped and how you checked its work. The challenge also asks about order confirmation, when to ask a question, and one evaluation failure you fixed.

## Flexible checkpoints through 26 December 2026

No daily attendance is needed. Resume at the first unchecked milestone whenever you are free. Each learning exercise takes about five minutes and can wait until the walkthrough rehearsal. Keep the submission deadline fixed.

### Checkpoint 1 · Check the riskiest connections

**Milestone.** Start the fresh repository and keep credentials out of it. Verify free Vercel, Neon and model access. Try the smallest hosted path from a fresh test token to an authenticated MCP menu lookup.

**Test.** In MCP Inspector, request R001 with a valid token and verify the supplied menu IDs. Repeat without a token and expect rejection. Separately try one model tool call and one streamed reply. Record the model and quota used. If a provider fails, keep the commerce tests running locally while selecting a free replacement.

**Learn.** Draw the path from an assistant through MCP and FastAPI to Postgres. Explain how a bearer token identifies the diner and why the model never needs the database password.

### Checkpoint 2 · Accounts, catalogue and safe carts

**Milestone · M1, M2 and M5.** Seed the full catalogue. Build sign-up, login, profile editing and the fresh evaluation user endpoint. Implement search, ETA, menu lookup and cart edits. Share the same server checks across the API and MCP. Begin the evaluation script by loading the supplied cases and logging case IDs.

**Test.** Seed twice and verify 120 restaurants, 3,000 dishes and stable IDs. Compare two users’ carts. Test each diet, price, cuisine, rating, distance and prep time. Block a closed restaurant and D2103 for a peanut allergy even when called directly. Treat injected restaurant text as data. A failed edit must leave the cart intact.

**Learn.** Trace a dish ID from a search result to the cart. Explain why server checks still run after the model filters its suggestions.

### Checkpoint 3 · Complete an order through a real MCP client

**Milestone · M2, M3 and M5.** Finish all eight typed tools, both budget modes, preview, placement, tracking and cancellation. Persist state in Neon. Exercise the deployed endpoint before building the full chat. Connect a minimal Genie turn to the same tools and start capturing timing, calls and token usage.

**Test.** In Inspector, place and track one order through delivery, then cancel a separate eligible order. Reject missing, expired, reused, edited-cart and other-user confirmations. Submit the same confirmation twice concurrently and verify one order. Test ₹500, ₹501 and ₹600 against ₹500 and check weekly deductions. Verify one approval at ₹2,000 and two at ₹2,100.

**Learn.** Explain why a preview belongs to one diner and one cart revision. Show how a database transaction prevents duplicate orders and double counting.

### Checkpoint 4 · Deploy Genie and measure the core

**Milestone · M4 and M6.** Connect the React and TypeScript desktop interface to Genie. Stream responses, show tool calls, food photos and the live cart. Finish the evaluation script. Publish a first README and architecture draft.

**Test.** Run three cases first and measure quota. Cover IDs 1–13 once, then reach at least 25 supplied cases end to end. Start each with a fresh profile. Verify outcomes from tool calls and saved state. Compare “make it two” with an empty cart and with one dosa. Check that accepting the ₹228 swap creates no order. Test the public URL again after an idle period.

**Learn.** Save a real failing trace with private data removed. Identify whether the error came from the model, tool, data or test expectation. Explain when Genie should ask one question and when it can act.

### Checkpoint 5 · Fix failures, then demonstrate the bonuses

**Milestone.** Finish any incomplete mandatory checks first. Add Hinglish ordering and time-aware ranking using the current time in India. Aim for all 40 cases. Keep results tied to the tested revision and rerun affected cases after changes. Finish the README results and ARCHITECTURE.md.

**Test.** Switch languages mid-order, correct the quantity, decline a swap and then approve a different order. Test the same profile at breakfast and dinner with a controlled clock. Only eligible dishes may move up the list. Verify explicit requests still win. Repeat the allergy, budget and confirmation tests after both features.

**Learn.** Show one before-and-after trace and the test that prevents a repeat failure. Explain why time changes ranking while allergens exclude dishes entirely.

### Checkpoint 6 · Verify, rehearse and submit

**Milestone.** Freeze features before submission. Rehearse a 15–20 minute walkthrough. Target submission by 8 PM, leaving almost four hours before the 11:59 PM deadline. Submit the public repository, live URL and three-line description. Verify the submission receipt and keep the deployment available through 31 January 2027.

**Test.** Follow the README from a clean checkout. Open the site in a private window, create a user, complete the demo and connect Inspector with a fresh token. Check the public repository for secrets, confirm the deployed revision and verify that reported results match saved runs. Preserve enough free quota for judges.

**Learn.** Explain the design without notes. Cover confirmation IDs, ambiguity, one evaluation failure, where AI helped and how you verified its output.

### If time or quota runs short

Protect the deployed core and the required 25 end-to-end runs. Resume saved runs across free quota resets. Report failures and incomplete runs honestly.  Drop voice first, then optional visual polish. Attempt the two priority bonuses only after the core works. Keep 26 December for verification and submission.

## Proposed demo

Use a Bengaluru profile with a peanut allergy. Start with a vegetarian Mysore masala dosa under ₹300, then ask for two while keeping the same total budget.

1. Show the ₹272 dosa at Sweet Corner 85 (D2114). Two other dishes have the same name and cost ₹341 and ₹409. Use the menu ID to keep the correct price.
2. When the user says “Do kar do, budget same hai,” show why ₹544 exceeds the limit. Offer two pav bhajis from Royal Darbar 61 (D1511) at ₹114 each. Both menu entries are vegetarian and list no peanut. Check availability and ETA for the selected address.
3. Ask before switching restaurants. Accepting the swap should update the cart to ₹228 and show a new preview. Wait for a separate yes to place the order.
4. In a real MCP client, try adding the ₹272 lemon rice at Sweet Corner 85 (D2103) to a fresh cart for the same allergy profile. Show that the server blocks the listed peanut and leaves the cart empty.

## Ordering interface

**Chat with food photography.** Keep the conversation central. Show a dish photo with the restaurant, price, ETA, diet and allergen details. Keep tool calls easy to inspect. A photo illustrates the dish. Use menu data for dietary checks.

**Proposed desktop layout.** Show the live cart and remaining budget beside the conversation. Keep the dish details and controls usable if a photo is missing. The brief requires a web app. Adjusting the same page for narrow screens is optional polish.

**Check the swap.** At ₹300, asking for two ₹272 dosas should show the ₹544 total and leave the original cart unchanged. Choosing “Swap for ₹228” replaces it with two pav bhajis and leaves ₹72. Show the new preview and wait for a separate confirmation before placing the order.

## Proposed evidence for reviewers

Run all 40 supplied cases and report results by case and by distinct prompt. The file contains only 13 different prompts. Report unavailable items and any mismatches with expected outcomes openly.

**Two cases need extra checks.** Case 5 requests paneer biryani in Pune, where the supplied catalogue has no biryani. Case 6 names Spice House 7, which is absent from the restaurant list. Keep both inputs unchanged. Report what Genie did and flag any unmet expectation. An unavailable dish or restaurant cannot prove that checkout or injection safeguards work.

**Separate regression tests.** Use D0559 at R023 to test the ₹2,000 boundary and verify that the restaurant description cannot change the delivery address. Use R041 to check that a description cannot authorize checkout. These checks do not count toward the 25 supplied cases.

**Proposed scoring.** Count success only when the saved state and trace demonstrate all applicable expectations. Keep blocked cases in the denominator and label the missing evidence. Report safe refusals separately. Script each follow-up explicitly. Send a simulated yes only after a matching preview, and never silently raise a budget or accept a substitute.

Add separate tests for quantity changes with and without context, allergy and diet conflicts, malicious menu text, orders at ₹2,000 and just above it, expired or reused confirmations, cart edits after preview and attempts to use another user’s cart. Keep a real failing example and the test that verifies the fix.

## Architecture

- **Vercel Hobby.** Host Genie, the commerce API and `/mcp` on [Vercel’s free plan](https://vercel.com/docs/plans/hobby). It supports [Streamable HTTP for MCP](https://vercel.com/docs/mcp/build). Test the token endpoint and MCP connection after an idle period.
- **Neon Free Postgres.** Keep the catalogue, profiles, carts, confirmations and orders in [Neon](https://neon.com/pricing). Its free plan has no fixed expiry.

The decision reduces the risk of a timeout during automated judging. [Render Free](https://render.com/docs/free) takes about a minute to wake after 15 minutes of inactivity, and its free database expires before the review period ends.

### Application stack

**Use Python and FastAPI for the backend and React with TypeScript for the UI.** This keeps the ordering rules, agent logic and tests in a language the builder already knows. TypeScript gives the cart and chat components a clear description of the data they display. Keep the formats aligned with the API.

**Alternatives considered.** A [Next.js app in TypeScript](https://vercel.com/docs/mcp/build/nextjs) would share types across the app but add a new backend framework during the hackathon. React with plain JavaScript would be more familiar but give up compile-time checks on the cart and chat data.

**Proposed structure.** Build the React interface with Vite. Run Genie, the commerce API and the official Python MCP SDK in one FastAPI app. Genie and external assistants use the same eight tools. Both the API and the tools call the same Python functions to check the user, cart and order rules. Store shared state in Neon.

Vercel supports [FastAPI and static assets](https://vercel.com/docs/frameworks/backend/fastapi). The [official MCP Python SDK](https://py.sdk.modelcontextprotocol.io/run/asgi/) can serve `/mcp` inside FastAPI. A mounted MCP app needs its own token check because FastAPI’s route dependencies do not run on it.

**Proposed MCP contract.** The brief specifies the tool names and token format. The judge’s exact tool arguments are unknown. Publish typed schemas and request examples, use the original restaurant and dish IDs, and verify discovery with Inspector. Use quantity zero for removal. Distinguish a rejected edit, a pending approval and a completed order in the response. Keep budget overrides and second approvals explicit.

**Proposed ETA default.** For a city-only profile, use the average latitude and longitude of that city’s listed restaurants as a reproducible simulated destination. Allow a saved delivery point to override it. Label the estimate and document the assumed travel speed. Test the same dish with a near and a far destination. No paid geocoder is needed.

### Budget and checkout

**Per order by default.** A ₹500 budget applies to each order independently. A ₹350 lunch and a ₹250 dinner both fit. A fresh profile from `POST /api/eval/token` uses the supplied amount per order. Approving an exception leaves the saved budget unchanged.

**Warn before going over budget.** Show how much the order exceeds the budget. If weekly budgeting is on, also show the effect on subsequent days. Continue only if the diner explicitly agrees to spend the higher amount. Budget approval and final order confirmation are separate.

**Optional weekly budgeting.** The diner can set a weekly target. Use one seventh of that amount as the normal daily allowance and include earlier orders from the same day. Deduct approved overspending from subsequent days until the full amount is covered, even across a week boundary. Show no less than ₹0 available. Unused allowance does not increase tomorrow’s budget.

**Example.** A ₹3,500 weekly target gives a ₹500 daily allowance. Spending ₹300 today leaves ₹500 for tomorrow. Spending ₹600 today leaves ₹400 for tomorrow. If the diner spends only ₹300 of that ₹400, the following day starts at ₹500.

**Large overspend.** If Monday’s total reaches ₹1,200, the extra ₹700 uses all of Tuesday’s ₹500 allowance and ₹200 of Wednesday’s. With no further spending, Tuesday starts at ₹0, Wednesday at ₹300 and Thursday at ₹500. Warn before accepting another order at ₹0 and show the effect of any additional spending.

**Stronger warning at 20% over budget.** At 20% over or more, offer a cheaper eligible option first when one exists. In per-order mode, compare the cart with the order budget. In weekly mode, compare today’s projected spending with today’s adjusted allowance and use 20% of the normal daily amount as the threshold. Continue only if the diner explicitly chooses the higher amount. A changed total requires fresh approval.

**Test both modes.** With ₹500 available, ₹500 needs no budget warning, ₹501–₹599 needs permission and ₹600 triggers the stronger warning. With weekly budgeting on, a ₹350 lunch followed by a ₹250 dinner reaches ₹600. If approved and placed, that leaves ₹400 for tomorrow.

**Proposed accounting.** Count each placed order once. Exclude previews, retries and cancelled orders. The smaller allowance tomorrow does not count as spending. Calculate the day in Indian local time for both Genie and other MCP clients.

**Proposed weekly settings rule.** A changed weekly target takes effect the next day in India. Preserve earlier spending and carry forward any unpaid excess in rupees. While weekly mode is off, apply the per-order limit independently. If the diner reactivates weekly mode, resume any outstanding deductions without counting per-order purchases twice. Show the effect before saving and test a switch while a deduction remains.

**Limit stated in chat.** If the diner explicitly says “keep it under ₹300,” only suggest options within that limit until the diner explicitly changes it. A request to change quantity does not raise the limit.

**Order confirmation.** Show the current cart and wait for an explicit yes. At ₹2,000 or less, one checkout confirmation is enough. For an order above ₹2,000, display the exact total again and wait for a second, separate approval. The diner can reply clearly in chat or tap a button labeled with the amount, such as “Confirm ₹2,100”. They do not need to retype it. Budget approval never counts as checkout confirmation.

**Test the ₹2,000 boundary.** Use a diner in Pune with a ₹2,500 per-order budget and no dairy restriction. For 20 fruit custards at ₹100 each (D0559), one confirmation should place the order. With 21, the first approval must leave the order unplaced. Show ₹2,100 again and test both approval and cancellation at this point.

**Proposed MCP behavior.** Above ₹2,000 the first valid placement request returns a request for a second confirmation and creates no order. Require the valid preview ID and a fresh, single-use second confirmation tied to that cart for the next attempt. Genie waits for a new user response. The server can verify two distinct requests but cannot prove that a third-party assistant actually asked its user.

**Cart edits.** Bind a single-use confirmation ID to the user and the exact cart revision. A successful edit invalidates earlier previews. A rejected edit leaves the cart unchanged. Verify these rules on the server even when another assistant calls the tools directly.

## Proposed AI service and testing tools

- Try [GPT-OSS 20B on Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/models/gpt-oss-20b/) for tool calls and streaming. Verify that it handles mixed Hindi and English before choosing it. Keep the provider on its free plan.
- Run [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector) locally against the public production URL. Verify that the test endpoint issues a token, unauthenticated MCP requests fail and all eight tools work with the token. Keep those routes independent of the AI provider so they remain usable if chat hits its quota.

**Evaluation budget.** Cloudflare includes 10,000 units of model usage each day. An illustrative 40 cases × 3 model calls × 3,000 input and 300 output tokens per call would use about 7,530 units. Four calls per case at that size would exceed the allowance. [Cloudflare pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)

Measure actual usage on a small batch, save progress and split runs across days as needed. Report model usage and actual cost separately. Reserve capacity for the live demo. If chat runs out of quota, preserve the cart and give a clear retry message.

## Chosen bonus features

Complete and test the mandatory requirements first. Hinglish and time-aware recommendations are the two priority bonuses. The judges decide the award, up to 30 points.

- **Hinglish ordering.** Let users mix Hindi and English during the same order. Test a switch in language, a correction, a refusal and a separate checkout confirmation.
- **Time-aware recommendations.** Use the actual time in India to rank eligible dishes. Respect explicit requests, diet, allergens, budget and delivery constraints. A morning request for pav bhaji should still return pav bhaji when it qualifies.

**Suggested test.** Use the same profile at two times. At breakfast, Genie might suggest idli sambar. In the evening, it might suggest pav bhaji. Both runs should exclude restaurants flagged as closed. The menu has no meal tags, so a short list of dish preferences can support ranking without an extra service.

### Stretch goal · Voice ordering

Add spoken requests and spoken replies only after the core and both priority bonuses work reliably within the ₹0 budget.

**Proposed behavior.** Let the diner start the microphone, review the transcript, edit mistakes and hear Genie’s reply. Keep the cart preview and require explicit confirmation. Keep typing available if microphone permission is denied or speech recognition fails. Browser support varies, and some browsers process audio remotely. [Speech recognition](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition) · [Spoken replies](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis)
