# Open Counter

**Make any small business Alexa+-ready in 10 minutes.**

Open Counter is a hackathon-ready full-stack demo: no-code business onboarding, tenant-specific MCP-style endpoints, catalog search, availability checks, two-step order/booking confirmation, idempotency, an owner order dashboard, and a live agent simulator.

## Features

- Modern responsive HTML/CSS/JavaScript interface served by Flask.
- Seeded demo businesses: Sunrise Bakery and Glam & Style Salon.
- Create a new business using the onboarding form. It gets its own endpoint: `/b/<slug>/mcp`.
- MCP JSON-RPC methods: `initialize`, `tools/list`, `tools/call`, `ping`; tools include `get_business_info`, `search_catalog`, `check_availability`, `propose_order`, `propose_booking`, `confirm`, `get_status`, and `cancel`.
- Customer proposal flow requires an explicit Yes/No before committing.
- Idempotency key avoids duplicate proposals on exact retries.
- Owner dashboard supports approve/reject actions.
- Optional Gemini response phrasing through `GEMINI_API_KEY`. The default demo agent works without an API key.
- SQLite database is created automatically.

## Run in VS Code (Windows)

1. Install Python 3.10+ and VS Code.
2. Extract this ZIP and open the `open_counter_project` folder in VS Code.
3. Open Terminal → New Terminal.
4. Create a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` for the following commands.
5. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```
6. Optional Gemini setup: copy `.env.example` to `.env`, then put your own Gemini API key in `GEMINI_API_KEY`. Do not commit `.env` to GitHub. The site still runs without a key.
7. Start the app:

   ```powershell
   python app.py
   ```
8. Open **http://127.0.0.1:5000**.

## Demo walkthrough

1. Scroll to **Businesses** and choose Sunrise Bakery.
2. In the simulator enter: `I need 12 gluten-free cupcakes Saturday at 4pm, under $40.`
3. Show the live tool trace: business info → catalog search → availability → proposal.
4. Click **Yes, confirm** to commit, or **No, cancel** to cancel.
5. Scroll to Owner Control Center and refresh the orders table.
6. Try Glam & Style Salon and ask for a haircut.
7. Use **Launch your storefront** to create a third tenant. The new MCP endpoint appears in the flash message and is `/b/<generated-slug>/mcp`.

## MCP endpoint smoke test

Open this URL in your browser to see basic endpoint metadata:

`http://127.0.0.1:5000/b/sunrise-bakery/mcp`

Example initialize request with PowerShell:

```powershell
$body = @{
  jsonrpc = "2.0"; id = 1; method = "initialize"
  params = @{
    protocolVersion = "2025-11-25"
    capabilities = @{}
    clientInfo = @{ name = "Open Counter Demo Client"; version = "1.0.0" }
  }
} | ConvertTo-Json -Depth 8
Invoke-RestMethod -Uri "http://127.0.0.1:5000/b/sunrise-bakery/mcp" -Method Post -ContentType "application/json" -Body $body
```

To list tools, POST `{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}`. To call a tool, use `method:"tools/call"` and params containing `name` and `arguments`.

## Optional: expose a remote endpoint

Alexa+ integration requires a publicly reachable HTTPS endpoint and account/authentication setup. For a temporary demo, use a secure tunnel such as cloudflared. Do not expose this development server publicly without adding authentication, HTTPS, origin validation, rate limiting, robust error handling, and production database configuration.

## Important scope notes

This is a functional hackathon prototype, not a certified Alexa+ integration. The MCP route is a lightweight JSON-RPC implementation for demonstrating the flow; validate protocol compatibility with MCP Inspector and the current Alexa+ onboarding requirements before claiming production compliance. Alexa+ MCP access is currently limited to select partners/regions. No real payment is taken and no real appointment is booked. The browser voice-input control is represented by a text-first simulator in this build to avoid browser-specific speech permission issues; you can add Web Speech API input as a next enhancement.

## AWS / Open Source challenge

- AWS extension path: deploy the Flask service/container and database to AWS; use Amazon Bedrock for the agent and evaluate Amazon Bedrock AgentCore for hosting the MCP server.
- Open Source: this project is MIT-licensed. See `LICENSE`.

## Suggested 90-second demo script

“Local businesses should not need an engineering team to participate in conversational commerce. Open Counter turns a short onboarding form into a tenant-specific MCP endpoint. Here, a customer asks for twelve gluten-free cupcakes under forty dollars. The agent searches the catalog, checks a slot, and proposes an order. It does not commit anything until the customer confirms. The owner dashboard provides visibility and approval controls. The same workflow supports a bakery and a salon, proving this is a reusable platform rather than a one-off chatbot.”
