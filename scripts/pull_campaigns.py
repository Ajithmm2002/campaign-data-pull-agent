"""Pull Google Ads campaign data through the Google Ads MCP server (stdio).

Run:  ~/.local/pipx/venvs/google-ads-mcp/bin/python scripts/pull_campaigns.py
Writes output/campaigns.json and output/campaigns.csv.
"""
import asyncio, csv, json, os
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(HERE, ".mcp.json")))["mcpServers"]["google-ads"]
MANAGER = CFG["env"]["GOOGLE_ADS_LOGIN_CUSTOMER_ID"]

CAMPAIGN_FIELDS = [
    "customer.id", "customer.descriptive_name",
    "campaign.id", "campaign.name", "campaign.status",
    "campaign.advertising_channel_type", "campaign.bidding_strategy_type",
    "campaign_budget.amount_micros",
    "metrics.impressions", "metrics.clicks", "metrics.cost_micros",
    "metrics.conversions", "metrics.ctr", "metrics.average_cpc",
]


def text(res):
    out = "".join(c.text for c in res.content if hasattr(c, "text"))
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return out


async def main():
    params = StdioServerParameters(command=CFG["command"], args=CFG["args"],
                                   env={**os.environ, **CFG["env"]})
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            print("> customers_list_accessible_customers")
            accessible = text(await s.call_tool("customers_list_accessible_customers", {}))
            print("  ", accessible)

            print(f"> search_search customer_client under manager {MANAGER}")
            clients = text(await s.call_tool("search_search", {
                "customer_id": MANAGER, "login_customer_id": MANAGER,
                "resource": "customer_client",
                "fields": ["customer_client.id", "customer_client.descriptive_name",
                           "customer_client.manager", "customer_client.test_account",
                           "customer_client.status"],
            }))
            print("  ", json.dumps(clients)[:800])

            ids = []
            rows = clients if isinstance(clients, list) else (clients or {}).get("results", [])
            for row in rows:
                cc = row.get("customer_client", row) if isinstance(row, dict) else {}
                cid = str(cc.get("id", cc.get("customer_client.id", "")))
                is_mgr = cc.get("manager", cc.get("customer_client.manager"))
                if cid and not is_mgr:
                    ids.append(cid)
            if not ids:
                ids = ["1808000050"]

            campaigns = []
            for cid in ids:
                print(f"> search_search campaign for customer {cid} (last 30 days)")
                res = text(await s.call_tool("search_search", {
                    "customer_id": cid, "login_customer_id": MANAGER,
                    "resource": "campaign", "fields": CAMPAIGN_FIELDS,
                    "conditions": ["segments.date DURING LAST_30_DAYS"],
                    "orderings": ["campaign.id"],
                }))
                print("  ", json.dumps(res)[:1500])
                if not (isinstance(res, list) and res):
                    # Campaigns with no stats in the window are dropped by the date filter; retry without it.
                    res = text(await s.call_tool("search_search", {
                        "customer_id": cid, "login_customer_id": MANAGER,
                        "resource": "campaign", "fields": CAMPAIGN_FIELDS[:8],
                    }))
                    print("   (no date filter)", json.dumps(res)[:1500])
                campaigns.append({"customer_id": cid, "result": res})

    json.dump({"accessible": accessible, "clients": clients, "campaigns": campaigns},
              open(os.path.join(HERE, "output", "campaigns.json"), "w"), indent=2)

    flat = []
    for c in campaigns:
        res = c["result"] if isinstance(c["result"], list) else []
        for row in res:
            def g(path):
                v = row
                for p in path.split("."):
                    v = v.get(p) if isinstance(v, dict) else None
                return v if v is not None else row.get(path) if isinstance(row, dict) else None
            flat.append({f: g(f) for f in CAMPAIGN_FIELDS})
    with open(os.path.join(HERE, "output", "campaigns.csv"), "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=CAMPAIGN_FIELDS)
        wr.writeheader()
        wr.writerows(flat)
    print(f"Saved campaigns.json and campaigns.csv ({len(flat)} campaign rows)")


asyncio.run(main())
