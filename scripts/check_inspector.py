"""Exercise the official Inspector CLI with a temporary simulated diner."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import httpx


def check(base):
    root = Path(__file__).resolve().parents[1]
    inspector = root / ".local/node_modules/@modelcontextprotocol/inspector/clients/launcher/build/index.js"
    if not inspector.exists():
        raise SystemExit("Install MCP Inspector under .local as described in README.md")
    profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=300)
    with TemporaryDirectory() as folder:
        config = Path(folder) / "inspector.json"
        server = dict(type="http", url=base + "/mcp")

        def run(method, *args, unauthorized=False):
            config.write_text(json.dumps({"mcpServers": {"twiggy": server}}), encoding="utf8")
            process = subprocess.run(
                ["node", str(inspector), "--cli", "--config", str(config), "--server", "twiggy",
                 "--method", method, *args], capture_output=True, encoding="utf8", timeout=45)
            if unauthorized:
                assert process.returncode and "auth_required" in process.stderr + process.stdout
                print("Unauthenticated request rejected")
                return
            if process.returncode:
                raise RuntimeError(f"Inspector failed during {method}, exit {process.returncode}")
            return json.loads(process.stdout)

        def call(name, expected=True, **args):
            params = ["--tool-name", name]
            if args:
                params.extend(["--tool-arg", *(f"{k}={json.dumps(v)}" for k, v in args.items())])
            result = run("tools/call", *params)["structuredContent"]
            assert result["ok"] is expected, name
            print(name, "accepted" if expected else "rejected as expected")
            return result

        run("tools/list", unauthorized=True)
        response = httpx.post(base + "/api/eval/token", json=profile, timeout=30)
        server["headers"] = {"Authorization": "Bearer " + response.raise_for_status().json()["token"]}
        tools = run("tools/list")["tools"]
        assert len(tools) == 8 and all(t["inputSchema"] and t["outputSchema"] for t in tools)
        print("Eight input and output schemas verified")
        assert call("search_restaurants", query="dosa", max_price=300)["dishes"]
        assert len(call("get_menu", restaurant_id="R001")["dishes"]) == 25
        call("add_to_cart", False, dish_id="D2103")
        assert not call("view_cart")["cart"]["items"]
        call("add_to_cart", dish_id="D2114", quantity=1)
        call("place_order", False, confirmation_id="no-preview")
        preview = call("preview_order")
        assert preview["cart"]["total"] == 272
        cid = preview["confirmation_id"]
        order = call("place_order", confirmation_id=cid)["order"]
        assert order["total"] == 272
        call("place_order", False, confirmation_id=cid)
        assert call("track_order", order_id=order["id"])["order"]["id"] == order["id"]
        assert call("cancel_order", order_id=order["id"])["order"]["status"] == "CANCELLED"


if __name__ == "__main__":
    check(sys.argv[1].rstrip("/"))
