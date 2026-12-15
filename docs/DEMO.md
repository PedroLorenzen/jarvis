# Demo

Start the services using the [README](../README.md). Use Postman or the private Cliq bot if external delivery has been verified.

For `/assistant` and `/cliq/assistant`, set `X-Jarvis-Key` to the existing
`ZOHO_CLIQ_API_TOKEN` from the root `.env`. `/health` requires no token.

| Scenario | What to show |
| --- | --- |
| Expense policy | Ask about the deadline and receipt; check both facts and the source. |
| Knowledge update | Edit a fictional policy, run `ingest.py` again and ask about the changed rule. Restore the original document and re-ingest afterwards. |
| Unsupported question | Ask about pets at work. Explain that irrelevant retrieval is possible and abstention is not guaranteed. |
| Privacy | Show the mocked privacy regression report, not a real provider call with sensitive fixtures. |
| Evaluation | Compare model recall, latency and the before/after privacy results. |

Explain the two-service boundary, local embeddings and centralized outbound privacy check. Use [evaluation](EVALUATION.md) for measured results and limitations. Do not promise that every live answer will pass.
