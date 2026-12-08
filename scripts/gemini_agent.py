"""Terminal agent: Gemini calls the Google Ads MCP and saves the campaign pull.

From the repo root, after `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`:

  .venv/bin/python scripts/gemini_agent.py

Auth: set GEMINI_API_KEY, or omit it to use Application Default Credentials
on the Cloud project in .mcp.json. Optional: GEMINI_MODEL (default gemini-3.5-flash-lite).
"""
import asyncio
import csv
import json
import os
import sys

from google import genai
from google.genai import errors, types
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
MCP_TOOLS = ("customers_list_accessible_customers", "search_search")
FIELDS = [
    "customer.id", "customer.descriptive_name",
    "campaign.id", "campaign.name", "campaign.status",
    "campaign.advertising_channel_type", "campaign.bidding_strategy_type",
    "campaign_budget.amount_micros",
    "metrics.impressions", "metrics.clicks", "metrics.cost_micros",
    "metrics.conversions", "metrics.ctr", "metrics.average_cpc",
]

QUESTIONS = [
    "List my accessible Google Ads accounts.",
    "List the client accounts under my manager account. Include the name, id, manager flag, and status.",
    "Pull all campaigns for the client accounts under my manager account, with budget and last-30-day metrics. Save the pull.",
    "Which campaigns are enabled, and what is each campaign's bidding strategy and daily budget?",
    "Show impressions, clicks, cost, conversions, CTR, and average CPC for each campaign over the last 30 days.",
]


def choose_question():
    given = " ".join(sys.argv[1:]).strip()
    if given:
        return given
    print("Choose a question:\n")
    for number, question in enumerate(QUESTIONS, 1):
        print(f"  {number}. {question}")
    print(f"  {len(QUESTIONS) + 1}. Type my own question\n")
    while True:
        raw = input("Number: ").strip()
        if not raw.isdigit():
            print(f"Enter a number from 1 to {len(QUESTIONS) + 1}.")
            continue
        number = int(raw)
        if 1 <= number <= len(QUESTIONS):
            return QUESTIONS[number - 1]
        if number == len(QUESTIONS) + 1:
            typed = input("Question: ").strip()
            if typed:
                return typed
        print(f"Enter a number from 1 to {len(QUESTIONS) + 1}.")


def load_mcp():
    cfg = json.load(open(os.path.join(HERE, ".mcp.json")))["mcpServers"]["google-ads"]
    return cfg["command"], cfg.get("args") or [], cfg.get("env") or {}


def gemini_client(project):
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if key:
        print("Gemini auth: API key", flush=True)
        return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=120000))
    print(f"Gemini auth: Application Default Credentials, project {project}", flush=True)
    return genai.Client(
        enterprise=True,
        project=project,
        location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
        http_options=types.HttpOptions(timeout=120000),
    )


def schema(raw):
    body = json.loads(json.dumps(raw or {"type": "object", "properties": {}}))
    for key in ("$schema", "additionalProperties", "title"):
        body.pop(key, None)
    body.setdefault("type", "object")
    return body


def tool_text(result):
    parts = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    failed = bool(getattr(result, "is_error", None) or getattr(result, "isError", None))
    body = "\n".join(parts)
    if failed:
        return body or "Tool call failed."
    return body or "{}"


def save_pull(payload):
    out = os.path.join(HERE, "output")
    os.makedirs(out, exist_ok=True)
    json_path = os.path.join(out, "campaigns.json")
    csv_path = os.path.join(out, "campaigns.csv")
    json.dump(payload, open(json_path, "w"), indent=2)
    with open(csv_path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for entry in payload.get("campaigns") or []:
            for row in entry.get("result") or []:
                if not isinstance(row, dict):
                    continue
                writer.writerow({field: row.get(field, "") for field in FIELDS})
    rows = sum(len(entry.get("result") or []) for entry in payload.get("campaigns") or [])
    print(f"Saved {json_path} and {csv_path} ({rows} campaign rows)")
    return {"saved": True, "rows": rows, "jsonPath": json_path, "csvPath": csv_path}


SAVE_TOOL = {
    "type": "function",
    "name": "save_campaign_pull",
    "description": "Save the pull to output/campaigns.json and output/campaigns.csv.",
    "parameters": {
        "type": "object",
        "properties": {
            "accessible": {"type": "array", "items": {"type": "string"}},
            "clients": {"type": "array", "items": {"type": "object"}},
            "campaigns": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "customer_id": {"type": "string"},
                        "result": {"type": "array", "items": {"type": "object"}},
                    },
                    "required": ["customer_id", "result"],
                },
            },
        },
        "required": ["accessible", "clients", "campaigns"],
    },
}

INSTRUCTIONS = """You answer questions about this Google Ads account. Call only the tools the question needs. Do not invent accounts, campaigns, or metrics.

The manager account is {manager}. Pass it as customer_id and login_customer_id when you list client accounts. Pass it as login_customer_id when you read a client.

Use these tools when the question needs them:
- customers_list_accessible_customers lists accounts the signed-in user can access.
- search_search on resource customer_client lists clients. Fields: customer_client.id, customer_client.descriptive_name, customer_client.manager, customer_client.test_account, customer_client.status. Do not filter by status. Test accounts are CLOSED, and a status filter drops them.
- search_search on resource campaign reads campaigns for one client. Set customer_id to that client id. Skip clients whose manager value is true. Fields: {fields}. For metrics, set conditions to segments.date DURING LAST_30_DAYS and orderings to campaign.id. If that search returns no rows, call it again with no date condition and only the fields through campaign_budget.amount_micros.
- save_campaign_pull writes output/campaigns.json and output/campaigns.csv. Call it only when the question asks to pull or save campaigns.

Reply in a short markdown table when the answer is a list of accounts or campaigns. Divide campaign_budget.amount_micros and metrics.cost_micros by 1000000 before you show them as money.
"""


async def main():
    message = choose_question()
    print(f"\nYou: {message}\n", flush=True)
    command, args, env = load_mcp()
    manager = env.get("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "")
    project = env.get("GOOGLE_CLOUD_PROJECT", "")
    client = gemini_client(project)
    print(f"Model: {MODEL}", flush=True)

    params = StdioServerParameters(command=command, args=args, env={**os.environ, **env})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            by_name = {tool.name: tool for tool in listed.tools}
            missing = [name for name in MCP_TOOLS if name not in by_name]
            if missing:
                sys.exit("Google Ads MCP is missing tools: " + ", ".join(missing))

            declarations = [
                types.FunctionDeclaration(
                    name=name,
                    description=by_name[name].description or name,
                    parameters_json_schema=schema(
                        getattr(by_name[name], "input_schema", None)
                        or getattr(by_name[name], "inputSchema", None)
                    ),
                )
                for name in MCP_TOOLS
            ]
            declarations.append(types.FunctionDeclaration(
                name=SAVE_TOOL["name"],
                description=SAVE_TOOL["description"],
                parameters_json_schema=SAVE_TOOL["parameters"],
            ))
            instructions = INSTRUCTIONS.format(manager=manager, fields=", ".join(FIELDS))
            config = types.GenerateContentConfig(
                system_instruction=instructions,
                tools=[types.Tool(function_declarations=declarations)],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
            )
            contents = [types.Content(role="user", parts=[types.Part.from_text(text=message)])]
            reply = ""
            for _ in range(8):
                print("Asking Gemini...", flush=True)
                try:
                    response = None
                    for attempt in range(3):
                        try:
                            response = client.models.generate_content(model=MODEL, contents=contents, config=config)
                            break
                        except errors.ServerError as exc:
                            if attempt == 2 or "504" not in str(exc):
                                raise
                            print("Gemini timed out. Retrying...", flush=True)
                except errors.ClientError as exc:
                    if getattr(exc, "code", None) == 429 or "429" in str(exc):
                        sys.exit(
                            f"{MODEL} has used its free daily request limit.\n"
                            "Wait about an hour, or run with another model:\n"
                            "  GEMINI_MODEL=gemini-3.5-flash-lite .venv/bin/python scripts/gemini_agent.py"
                        )
                    raise
                except Exception as exc:
                    if not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
                        sys.exit(
                            "Gemini could not use Application Default Credentials on this project.\n"
                            "Create a key at https://aistudio.google.com/apikey and run:\n"
                            "  export GEMINI_API_KEY=your-key\n"
                            "  .venv/bin/python scripts/gemini_agent.py"
                        )
                    raise
                calls = list(response.function_calls or [])
                if not calls:
                    reply = response.text or "(no reply)"
                    break
                contents.append(response.candidates[0].content)
                parts = []
                for call in calls:
                    arguments = dict(call.args or {})
                    print(f"> {call.name} {json.dumps(arguments)[:500]}", flush=True)
                    if call.name == "save_campaign_pull":
                        body = save_pull(arguments)
                    else:
                        try:
                            body = tool_text(await session.call_tool(call.name, arguments))
                        except Exception as exc:
                            body = f"Tool call failed: {exc}"
                        print(" ", body[:800], flush=True)
                    payload = body if isinstance(body, dict) else {"output": body}
                    parts.append(types.Part.from_function_response(name=call.name, response=payload))
                contents.append(types.Content(role="user", parts=parts))
            else:
                sys.exit("Stopped after 8 tool rounds.")

    print("\n" + reply, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
