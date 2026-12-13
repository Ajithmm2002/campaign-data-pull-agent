# Google Ads MCP: agent pulls campaign data

Claude Code connects to Google's official **Google Ads MCP server**
([googleads/google-ads-mcp](https://github.com/googleads/google-ads-mcp), v0.0.6) and pulls campaign data from a Google Ads test account.

## What's here

| Path | Purpose |
|---|---|
| `.mcp.json` | The MCP config Claude Code loads in this folder (google-ads server over stdio) |
| `.mcp.example.json` | The same config with placeholders, for reuse |
| `scripts/adc_login.py` | One-time Google OAuth sign-in (Ads + Cloud scopes) that writes Application Default Credentials |
| `scripts/gemini_agent.py` | Terminal agent. Gemini calls the Google Ads MCP and saves the pull |
| `google_ads_agent/` | Google ADK agent. Open it in `adk web` |
| `scripts/pull_campaigns.py` | Runs the same pull with fixed tool calls, no model |
| `output/campaigns.csv`, `output/campaigns.json` | Pulled data |

## Setup

1. **Install the server.**
   ```bash
   pipx install google-ads-mcp
   ```
2. **Set up Google Cloud.** Create a project and enable the **Google Ads API** (`googleads.googleapis.com`). Enabling it gives test access. Then:
   - Create an **OAuth client ID** of type **Desktop app**, download it and save it as `client_secret.json` in this folder. It's in `.gitignore`.
   - Under **OAuth consent screen → Audience → Test users**, add the Google account that has Google Ads access.
3. **Sign in once.** Use the MCP server's Python, which has the SSL certificates it needs.
   ```bash
   PY=~/.local/pipx/venvs/google-ads-mcp/bin/python
   export SSL_CERT_FILE="$($PY -c 'import certifi;print(certifi.where())')"
   $PY scripts/adc_login.py url
   ```
   - Open the printed link, sign in and allow both scopes.
   - The browser then fails to load a `http://localhost:8085/?state=...&code=...` page. That's expected. Copy that URL and run:
   ```bash
   $PY scripts/adc_login.py exchange '<that URL>'
   ```
   This writes `~/.config/gcloud/application_default_credentials.json`. Running `gcloud auth application-default login --scopes=https://www.googleapis.com/auth/adwords,https://www.googleapis.com/auth/cloud-platform --client-id-file=client_secret.json` does the same thing.
4. **Configure the server.** Copy `.mcp.example.json` to `.mcp.json` and fill in your project ID and manager (MCC) ID. No developer token is needed: Google retired them on 2026-09-09.
5. **Install Python deps.**
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
6. **Run in Google ADK (browser UI).** Create a Gemini key at https://aistudio.google.com/apikey, then:
   ```bash
   cp google_ads_agent/.env.example google_ads_agent/.env
   # put the key in google_ads_agent/.env as GOOGLE_API_KEY=...
   .venv/bin/adk web
   ```
   Open http://127.0.0.1:8000, select **google_ads_agent**, and ask for campaigns.
7. **Or run the terminal agent.**
   ```bash
   export GEMINI_API_KEY=your-key
   .venv/bin/python scripts/gemini_agent.py
   ```
   Set `GEMINI_MODEL` to pick another Gemini model. The default is `gemini-3.5-flash-lite`.

## Tools the agent uses

- `customers_list_accessible_customers`: lists the accounts the signed-in user can access.
- `search_search` on `customer_client`: lists the client accounts under the manager.
- `search_search` on `campaign`: campaign name, status, channel, bidding, budget, impressions, clicks, cost, conversions, CTR and CPC.

## Result (test account)

| Account | Campaign | Status | Type | Bidding | Budget | Impr / Clicks / Cost (30 days) |
|---|---|---|---|---|---|---|
| Test Client 180-800-0050 | Search-1 (24602730371) | ENABLED | SEARCH | MAXIMIZE_CONVERSIONS | 100 | 0 / 0 / 0 |

Test accounts never serve ads, so the metrics are always zero.
