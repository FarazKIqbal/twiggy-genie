"""Exercise every public MCP tool with a disposable test user."""

import asyncio
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def check(base):
    async with httpx.AsyncClient(base_url=base, timeout=45) as client:
        assert (await client.post("/mcp", json={})).status_code == 401
        res = await client.post(
            "/api/eval/token",
            json={
                "city": "Bengaluru",
                "diet": "veg",
                "budget": 300,
                "allergens": ["peanut"],
            },
        )
        client.headers["Authorization"] = (
            "Bearer " + res.raise_for_status().json()["token"]
        )
        async with streamable_http_client(base + "/mcp", http_client=client) as (
            read,
            write,
            _,
        ):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert len(tools) == 8 and all(t.outputSchema for t in tools)

                async def call(name, **args):
                    answer = await session.call_tool(name, args)
                    assert not answer.isError, str(answer.content)[:400]
                    print(name, answer.structuredContent["ok"])
                    return answer.structuredContent

                assert (await call("search_restaurants", query="dosa", max_price=300))[
                    "dishes"
                ]
                assert (
                    len((await call("get_menu", restaurant_id="R001"))["dishes"]) == 25
                )
                assert not (await call("add_to_cart", dish_id="D2103"))["ok"]
                assert (await call("view_cart"))["cart"]["total"] == 0
                await call("add_to_cart", dish_id="D2114")
                preview = await call("preview_order")
                cid = preview["confirmation_id"]
                order = (await call("place_order", confirmation_id=cid))["order"]
                assert order["total"] == 272
                assert not (await call("place_order", confirmation_id=cid))["ok"]
                assert (await call("track_order", order_id=order["id"]))["order"][
                    "id"
                ] == order["id"]
                assert (await call("cancel_order", order_id=order["id"]))["order"][
                    "status"
                ] == "CANCELLED"
                print("All eight MCP tools verified.")


def main():
    asyncio.run(
        check(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8012")
    )


if __name__ == "__main__":
    main()
