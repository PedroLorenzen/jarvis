# Zoho Cliq setup

The bot sends a question to Core and uses the synchronous response as its reply.
Core's [Cliq controller](../apps/jarvis-core/src/cliq.controller.ts) handles the
request; configure the Connection in Zoho as described below.
Set `ZOHO_CLIQ_API_TOKEN` in the repository root `.env` to a private 64-character
hexadecimal token, then restart Core. Only Core imports this setting.

## API contract

```http
POST /cliq/assistant
Content-Type: application/json
X-Jarvis-Key: <same token as ZOHO_CLIQ_API_TOKEN>

{"message":"Hvad er fristen for udlægsafregning?"}
```

HTTP 200 returns `{"text":"<Danish answer>\nKilder: <sources>"}`. Display `text`
as the bot reply. The body must contain only `message`, a nonblank string of at
most 2,000 characters. Invalid bodies return 400; missing or incorrect credentials
return 401; missing or malformed server configuration returns 503. Upstream
failures return a generic 502; timeouts return 504. Core waits up to 35 seconds.

`POST /assistant` uses the same header and token guard. `GET /health` is public
and returns only `{"status":"ok"}`.

## Zoho Flow Builder (no Deluge)

Add an **Action Blocks → Webhook** block to the bot's conversation flow.
In that block's **Connections** field, click **Add** and create an **API Key**
connection. Configure authentication as the `X-Jarvis-Key` header with the same
token from the root `.env`. Save, refresh the connections list and select it.
Connections created in Bots & Tools are unavailable in Flow Builder; create this
connection inside Flow Builder. See [Zoho's Flow Builder Connections guide](https://www.zoho.com/cliq/help/platform/flow-builder/blocks/webhook-blocks/connections.html).

| Webhook setting | Value |
| --- | --- |
| Method | `POST` |
| URL | `https://<approved-host>/cliq/assistant` |
| Content-Type header | `application/json` |
| Body | JSON containing only `message`, mapped to the incoming Danish question |
| Request timeout | 40 seconds |
| Response | Map the returned `text` field to a flow variable and display it in the next message block |

Use **Preview** to test, then save and publish the flow. Restart the conversation
after publishing to test the current version. See [Zoho's Webhook Block guide](https://www.zoho.com/cliq/help/platform/flow-builder/blocks/webhook-blocks.html).

The token is the only Cliq setting required by JARVIS. No bot name, bot ID, chat ID
or OAuth credentials are needed. Keep credentials out of URLs and source code.
Expose only this authenticated route through an approved HTTPS proxy; keep the
other application routes, AI service, database and Ollama private. Test the API
request above before verifying a real Cliq conversation. Use synthetic
questions for the demonstration; sensitive fixtures stay in mocked tests.
