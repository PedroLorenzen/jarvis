# JARVIS

A local-first AI assistant for Danish company knowledge. Ask questions and get answers with source references.

This PoC uses fictional data only and is not production-ready.

## Stack

NestJS / TypeScript · FastAPI / Python · PostgreSQL / pgvector · Ollama · Presidio · Anthropic

| Service    |  Port |
| ---------- | ----: |
| Core       |  3000 |
| AI         |  8000 |
| PostgreSQL |  5433 |
| Ollama     | 11434 |

## 1. Install

Requires Node.js 24, npm 12, Python 3.14, Docker Desktop and Ollama. Run commands from the repository root unless stated otherwise.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
npm --prefix apps/jarvis-core ci
py -3.14 -m venv apps/jarvis-ai/.venv
& apps/jarvis-ai/.venv/Scripts/python.exe -m pip install -r apps/jarvis-ai/requirements-lock.txt
ollama pull nomic-embed-text:v1.5
```

Configure the root `.env` using `.env.example`. Do not create app-level `.env` files.

| Setting                                | Purpose                                 |
| -------------------------------------- | --------------------------------------- |
| `POSTGRES_PASSWORD`, `DATABASE_URL`    | Same database password; local port 5433 |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Answer generation; `claude-haiku-5-5`   |
| `CORE_PORT`, `AI_SERVICE_URL`          | 3000 and `http://127.0.0.1:8000`        |
| `ZOHO_CLIQ_API_TOKEN`                  | 64-character hexadecimal API token      |

Use a URL-safe database password or percent-encode it in the connection URL. Keep retrieval defaults. Restart services after configuration changes. Never commit `.env`. Real provider calls require billing.

## 2. Start database and ingest knowledge

Keep Docker Desktop and Ollama running.

```powershell
docker compose --env-file .env -f infrastructure/compose.yaml up -d --wait
docker compose --env-file .env -f infrastructure/compose.yaml ps
ollama list
ollama ps
Push-Location apps/jarvis-ai
& ./.venv/Scripts/python.exe ingest.py
Pop-Location
```

Repeat ingestion after updating the sample documents.

## 3. Start the applications

In a separate PowerShell terminal, starting from the repository root:

```powershell
cd apps/jarvis-ai
& ./.venv/Scripts/python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log
```

In another terminal, starting from the root:

```powershell
cd apps/jarvis-core
npm run start:dev
```

For a compiled Core, use `npm run build` followed by `npm run start:prod` instead.

## 4. Test locally

From the repository root:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:3000/health
```

Expected: `status: ok`. These are liveness checks only.

Load the API token without printing it:

```powershell
$token = ((Get-Content .env | Where-Object { $_ -match '^ZOHO_CLIQ_API_TOKEN=' }) -replace '^ZOHO_CLIQ_API_TOKEN=', '').Trim().Trim('"').Trim("'")
if ($token -notmatch '^[a-fA-F0-9]{64}$') { throw 'Invalid API token.' }
$headers = @{ 'X-Jarvis-Key' = $token }
$body = @{ message = 'Hvad er fristen for udlægsafregning, og hvilket bilag skal jeg vedlægge?' } | ConvertTo-Json
$bytes = [Text.Encoding]::UTF8.GetBytes($body)
$base = 'http://127.0.0.1:3000'
```

```powershell
Invoke-RestMethod -Uri "$base/assistant" -Method Post -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $bytes | ConvertTo-Json -Depth 6
(Invoke-RestMethod -Uri "$base/cliq/assistant" -Method Post -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $bytes).text
```

Expect 14 calendar days, a receipt and `expense-policy.md`. Wording may vary. These requests call Anthropic.

### Check authentication

Both endpoints must reject missing and invalid tokens before Core is exposed publicly.

```powershell
$wrong = '0' * 64
if ($wrong -eq $token) { $wrong = '1' * 64 }
foreach ($path in @('/assistant', '/cliq/assistant')) {
    foreach ($testHeaders in @(@{}, @{ 'X-Jarvis-Key' = $wrong })) {
        try {
            Invoke-WebRequest -Uri "$base$path" -Method Post -Headers $testHeaders -ContentType 'application/json' -Body '{"message":"Test"}' -UseBasicParsing -ErrorAction Stop | Out-Null
            throw "FAIL: $path accepted an unauthorized request."
        }
        catch {
            if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 401) {
                Write-Host "PASS: $path - HTTP 401"
            } else { throw }
        }
    }
}
```

Expected: four HTTP 401 responses.

## 5. Connect Zoho Cliq

After the authentication checks pass, expose Core only:

```powershell
ngrok http 3000 --inspect=false
```

If the same public domain is already forwarding to n8n on port 5678, stop that tunnel first. External n8n access through it will stop. Use the actual HTTPS forwarding URL in the Cliq Message Handler, with `/cliq/assistant` appended.

Repeat the API and authentication checks with `$base` set to the HTTPS forwarding URL. Keep AI, PostgreSQL and Ollama local.

See [Cliq setup](docs/CLIQ_SETUP.md) for the Custom Connection and Message Handler.

## 6. Run automated tests

From the repository root:

```powershell
npm --prefix apps/jarvis-core test
npm --prefix apps/jarvis-core run test:e2e
Push-Location apps/jarvis-ai
& ./.venv/Scripts/python.exe -m pytest -q
Pop-Location
```

Provider requests in automated tests are mocked. Real database and Ollama tests need explicit test settings. See [Evaluation](docs/EVALUATION.md) for full test commands, focused privacy tests, retrieval benchmarks and measured results.

## 7. Stop

Stop Core, AI and ngrok with Ctrl+C. From the root, stop PostgreSQL without deleting its data:

```powershell
docker compose --env-file .env -f infrastructure/compose.yaml stop
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Security](docs/SECURITY.md) and [data policy](docs/DATA_POLICY.md)
- [Evaluation and tests](docs/EVALUATION.md)
- [Cliq setup](docs/CLIQ_SETUP.md) and [demo](docs/DEMO.md)
- [Roadmap](docs/ROADMAP.md) and [decisions](docs/adr/README.md)
