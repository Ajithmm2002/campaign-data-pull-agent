"""Google ADK agent that pulls Google Ads campaign data through MCP.

Run from the repo root:

  .venv/bin/adk web

Then open http://127.0.0.1:8000 and select google_ads_agent.
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
MCP_PATH = ROOT / ".mcp.json"
OUTPUT_DIR = ROOT / "output"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

FIELDS = [
    "customer.id",
    "customer.descriptive_name",
    "campaign.id",
    "campaign.name",
    "campaign.status",
    "campaign.advertising_channel_type",
    "campaign.bidding_strategy_type",
    "campaign_budget.amount_micros",
    "metrics.impressions",
    "metrics.clicks",
    "metrics.cost_micros",
    "metrics.conversions",
    "metrics.ctr",
    "metrics.average_cpc",
]


def _load_mcp() -> dict[str, Any]:
    return json.loads(MCP_PATH.read_text())["mcpServers"]["google-ads"]


def save_campaign_pull(
    accessible: list[str],
    clients: list[dict[str, Any]],
    campaigns: list[dict[str, Any]],
) -> dict[str, Any]:
    """Save a Google Ads campaign pull to output/campaigns.json and output/campaigns.csv."""
    payload = {
        "accessible": accessible,
        "clients": clients,
        "campaigns": campaigns,
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUTPUT_DIR / "campaigns.json"
    csv_path = OUTPUT_DIR / "campaigns.csv"
    json_path.write_text(json.dumps(payload, indent=2) + "\n")

    with csv_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for entry in campaigns or []:
            for row in entry.get("result") or []:
                if isinstance(row, dict):
                    writer.writerow({field: row.get(field, "") for field in FIELDS})

    rows = sum(len(entry.get("result") or []) for entry in campaigns or [])
    return {
        "saved": True,
        "rows": rows,
        "jsonPath": str(json_path),
        "csvPath": str(csv_path),
    }


_mcp = _load_mcp()
_manager = str(_mcp.get("env", {}).get("GOOGLE_ADS_LOGIN_CUSTOMER_ID", ""))
_command = _mcp["command"]
_args = list(_mcp.get("args") or [])
_env = {**os.environ, **{str(k): str(v) for k, v in (_mcp.get("env") or {}).items()}}

INSTRUCTION = f"""You answer questions about this Google Ads account. Call only the tools the question needs. Do not invent accounts, campaigns, or metrics.

The manager account is {_manager}. Pass it as customer_id and login_customer_id when you list client accounts. Pass it as login_customer_id when you read a client.

For a full campaign pull, call exactly these tools, in order, and stop:
1. One search_search on resource customer_client. Fields: customer_client.id, customer_client.descriptive_name, customer_client.manager, customer_client.test_account, customer_client.status. Do not filter by status. Do not call customers_list_accessible_customers unless the user only asks for accessible accounts.
2. One search_search on resource campaign for each non-manager client. Set customer_id to that client id and login_customer_id to the manager. Fields: {", ".join(FIELDS)}. Conditions: segments.date DURING LAST_30_DAYS. Orderings: campaign.id. Only if that returns no rows, call campaign search one more time with no date condition and only the fields through campaign_budget.amount_micros.
3. One save_campaign_pull with accessible, clients, and campaigns.

Do not repeat a successful search. Do not invent extra searches.

Final reply format:
- One short sentence.
- Then one GitHub-flavored markdown table only.
- Columns exactly: Client ID | Client Name | Campaign ID | Campaign Name | Status | Budget | Impr | Clicks | Cost | Conversions | CTR | Avg CPC
- Align every row to those columns. Put one blank space around each pipe.
- Budget and Cost: divide micros by 1000000 and show like $100.00 or $0.00.
- No extra headings, no numbered lists, no tool narration.

Suggested questions a user may ask:
1. List my accessible Google Ads accounts.
2. List the client accounts under my manager account. Include the name, id, manager flag, and status.
3. Pull all campaigns for the client accounts under my manager account, with budget and last-30-day metrics. Save the pull.
4. Which campaigns are enabled, and what is each campaign's bidding strategy and daily budget?
5. Show impressions, clicks, cost, conversions, CTR, and average CPC for each campaign over the last 30 days.
"""

root_agent = LlmAgent(
    name="google_ads_agent",
    model=MODEL,
    description="Pulls Google Ads accounts and campaigns through the Google Ads MCP and can save the result.",
    instruction=INSTRUCTION,
    tools=[
        McpToolset(
            connection_params=StdioConnectionParams(
                server_params=StdioServerParameters(
                    command=_command,
                    args=_args,
                    env=_env,
                ),
                timeout=60,
            ),
            tool_filter=[
                "customers_list_accessible_customers",
                "search_search",
            ],
        ),
        save_campaign_pull,
    ],
)
