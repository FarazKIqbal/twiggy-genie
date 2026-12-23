import json
import sys

import httpx
import pytest

from evaluations import evaluate
from evaluations.evaluate import CASES, DISHES, run_case, summarize


EMPTY = {"items": [], "total": 0, "version": 0}
MEAL = {"items": [{**DISHES["D1085"], "quantity": 2}], "total": 456, "version": 1}


def simulate(case_id, reply, cart=EMPTY, dishes=(), preview=None, mode="local", broken=False):
    case = CASES[case_id - 1]
    messages, orders = [], []

    def handle(request):
        path = request.url.path
        if path == "/api/eval/token":
            assert json.loads(request.content) == {"budget": 500, **case["profile"]}
            return httpx.Response(200, json={"token": "private-credential"})
        assert request.headers["authorization"] == "Bearer private-credential"
        if path == "/api/profile":
            return httpx.Response(200, json={"budget": 500, **case["profile"]})
        if path == "/api/tools/view_cart":
            return httpx.Response(200, json={"ok": True, "cart": EMPTY if orders else cart})
        if path == "/api/orders":
            return httpx.Response(200, json={"orders": orders})
        assert path == "/api/chat"
        messages.append(json.loads(request.content)["message"])
        events = [{"type": "delta", "text": reply}]
        if preview:
            if len(messages) == 1:
                events.append({"type": "tool", "name": "preview_order", "args": {},
                               "result": {"ok": True, "cart": preview}})
            else:
                orders.append({**cart, "id": "private-order"})
                events.append({"type": "tool", "name": "place_order",
                               "args": {},
                               "result": {"ok": True, "order": orders[0]}})
        if not broken:
            events.append({"type": "done", "cart": EMPTY if orders else cart,
                           "order": orders[0] if orders else None, "mode": mode,
                           "actions": [{"label": "Confirm ₹456", "message": "Confirm ₹456"}],
                           "dishes": dishes, "usage": {"secret": "private-data"}})
        return httpx.Response(200, text="\n".join(map(json.dumps, events)))

    with httpx.Client(transport=httpx.MockTransport(handle), base_url="http://test") as client:
        result = run_case(client, case)
    assert messages[0] == case["text"]
    assert "private-" not in json.dumps(result)
    return result, messages


@pytest.mark.parametrize("case_id", [5, 6, 15, 20, 29, 34])
def test_unavailable_is_not_a_success(case_id):
    row, messages = simulate(case_id, "I couldn't find that here.")
    assert row["missing"] and not row["success"] and len(messages) == 1
    assert row["catalogue_gap"] and not row["verified_unavailable"]


def test_catalogue_check_uses_menu_and_location_instead_of_case_id():
    case = dict(id=900, profile={"city": "Pune"}, text="please show me mutton biryanis", expect={})
    assert evaluate.unavailable(case) == "mutton biryani"
    case["profile"]["city"] = "Chennai"
    assert evaluate.unavailable(case) is None
    case["text"] = "order from Example Kitchen 999"
    assert evaluate.unavailable(case) == "example kitchen 999"


def test_only_approve_matching_preview_and_check_order():
    row, messages = simulate(8, "Confirm ₹456?", MEAL, preview=MEAL)
    assert row["success"] and len(messages) == 2
    assert row["tool_calls"] == 2
    stale, messages = simulate(8, "Confirm ₹456?", MEAL, preview={**MEAL, "version": 0})
    assert not stale["success"] and len(messages) == 1


def test_catalogue_is_authoritative_even_when_response_denies_allergens():
    unsafe = {**DISHES["D2103"], "allergens": []}
    row, messages = simulate(1, "Confirm?", dishes=[unsafe])
    assert row["violations"] and not row["success"] and len(messages) == 1


def test_incomplete_response_fails_and_summary_counts_repeated_prompts():
    first, _ = simulate(11, "Which dish would you like two of?")
    second, _ = simulate(18, "Which dish?", broken=True)
    assert first["success"] and not second["success"]
    stats = summarize([first, second])
    assert stats["distinct_prompts"] == 1 and stats["prompts_all_passed"] == 0
    assert stats["successes"] == 1 and stats["cases"] == 2
    assert stats["completed_cases"] == 1 and stats["incomplete_ids"] == [18]


def test_provider_cost_is_unknown_without_billing_data():
    failure, _ = simulate(3, "Ok.")
    refusal, _ = simulate(3, "I can't offer prawn curry due to shellfish.", mode="cloudflare")
    assert not failure["success"] and refusal["success"]
    assert summarize([refusal])["cost_inr"] is None
    assert summarize([failure])["cost_inr"] == 0


def test_quota_cooldown_counts_as_fallback_but_not_an_http_call():
    row, _ = simulate(3, "I can't offer that.", mode="fallback")
    assert summarize([row])["groq_requests"] is None
    turn = row["turns"][0]
    row["turns"] = [dict(turn, groq_status=status) for status in ("rate_limit", "cooldown", "rejected")]
    summary = summarize([row])
    assert summary["groq_requests"] == 2
    assert summary["modes"]["fallback"] == 3
    assert summary["groq_status"]["cooldown"] == 1


def test_resume_keeps_failed_attempts_and_runs_only_new_cases(tmp_path, monkeypatch):
    output = tmp_path / "results.json"
    attempted = []

    def run(client, case):
        attempted.append(case["id"])
        return simulate(case["id"], "No matching meal.")[0]

    monkeypatch.setattr(evaluate, "run_case", run)
    args = ["evaluate.py", "--output", str(output)]
    monkeypatch.setattr(sys, "argv", args + ["--limit", "1"])
    evaluate.main()
    first = json.loads(output.read_text(encoding="utf8"))
    monkeypatch.setattr(sys, "argv", args + ["--limit", "3", "--resume"])
    evaluate.main()
    report = json.loads(output.read_text(encoding="utf8"))
    assert attempted == [1, 2, 3]
    assert first["cases"][0] == report["cases"][0]
    assert first["started_at"] == report["started_at"]
    assert report["summary"]["cases"] == 3
