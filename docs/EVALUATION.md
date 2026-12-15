# Evaluation and tests

JARVIS measures retrieval, answer quality and privacy separately. All evaluation content is Danish. Automated tests use mocked external provider calls; live answer evaluation is a separate, paid opt-in. Use fictional data only.

## 1. Full test run

Run from the repository root with PostgreSQL and Ollama running:

```powershell
$run = Get-Date -Format 'yyyyMMdd-HHmmss'

Push-Location apps/jarvis-ai
& ./.venv/Scripts/python.exe -m pytest -q
& ./.venv/Scripts/python.exe -m pip check
& ./.venv/Scripts/python.exe -m evaluation.evaluate --mode local --output "evaluation/regression/local-$run.json"
Pop-Location

Push-Location apps/jarvis-core
npm run build
npm run typecheck
npm test
npm run test:e2e
npm run lint
npm run format:check
Pop-Location
```

The local evaluation measures retrieval without live provider calls. Use a fresh report filename on every run. Check each command's result: PowerShell 5.1 does not stop automatically on a nonzero native exit code. Evaluation failures are measured findings, not necessarily execution errors.

Some integration tests are skipped unless the local database and Ollama are enabled. Skipped tests are not passes.

### Real local integration tests

Start PostgreSQL and Ollama and build Core first. Set `JARVIS_TEST_DATABASE_URL` privately to a local, disposable test database URL. The test fixture creates and removes isolated schemas; do not use a production database. The test database needs the pgvector extension and the application schema (including `public.documents`) for the HTTP integration checks.

From `apps/jarvis-ai`, in the terminal where the test URL is set:

```powershell
$env:JARVIS_TEST_OLLAMA = '1'
& ./.venv/Scripts/python.exe -m pytest -q
Remove-Item Env:JARVIS_TEST_OLLAMA -ErrorAction SilentlyContinue
Remove-Item Env:JARVIS_TEST_DATABASE_URL -ErrorAction SilentlyContinue
```

The local integration suite covers real SQL, embeddings, knowledge updates and Core-to-AI HTTP calls. External provider requests remain mocked.

## 2. Focused tests for the demo

Run from `apps/jarvis-ai`:

```powershell
# All 50 annotated Danish privacy cases
& ./.venv/Scripts/python.exe -m pytest -v tests/test_quality_regression.py -k danish_sensitive_variations

# Privacy enforcement and Anthropic transport
& ./.venv/Scripts/python.exe -m pytest -v tests/test_privacy.py tests/test_anthropic.py

# Evaluation metrics and regression safeguards
& ./.venv/Scripts/python.exe -m pytest -v tests/test_evaluation.py tests/test_danish_benchmark.py tests/test_quality_regression.py
```

| Test file | What it verifies |
| --- | --- |
| `test_quality_regression.py` | Annotated privacy cases, frozen inputs, native embedding dimensions, fail-closed behavior, RAM preflight and evidence preservation |
| `test_privacy.py`, `test_anthropic.py` | Redaction at the provider boundary, blocked requests, sanitized failures, response and source checks |
| `test_api.py`, `test_clients.py` | Input validation, RAG flow, empty retrieval, model contract and upstream errors |
| `test_database.py`, `test_ingest.py`, `test_local_services.py` | Ingestion, upsert, similarity search and knowledge updates |
| `test_http.py` | Real local HTTP pipeline with isolated database and mocked provider |
| `test_evaluation.py`, `test_danish_benchmark.py` | Metrics, threshold selection, live opt-in and memory accounting |
| `test_config.py` | Configuration isolation and precedence |

Core tests are in `apps/jarvis-core/src/*.spec.ts` and `apps/jarvis-core/test/`. They cover request validation, assistant forwarding, upstream failures, authentication and Cliq response formatting.

## 3. Run evaluation

From `apps/jarvis-ai`, with the local services configured. Use a fresh output filename for every run.

```powershell
$run = Get-Date -Format 'yyyyMMdd-HHmmss'

# Real retrieval, no real provider calls
& ./.venv/Scripts/python.exe -m evaluation.evaluate --mode local --output "evaluation/regression/local-$run.json"

# Original annotated privacy dataset, mocked provider
& ./.venv/Scripts/python.exe -m evaluation.privacy_evaluate --output "evaluation/regression/privacy-$run.json"

# Four embedding profiles, isolated schemas; allow sufficient free RAM
& ./.venv/Scripts/python.exe -m evaluation.regression.benchmark --output "evaluation/regression/models-$run.json"
```

The benchmark may unload candidate models. Run it outside a live demo, with adequate free RAM. It does not change the active model or thresholds. The 50-case pytest command above covers both the original and new privacy datasets without overwriting baseline reports.

Optional live evaluation (costs money; sensitive fixtures stay mocked):

```powershell
& ./.venv/Scripts/python.exe -m evaluation.evaluate --mode live --allow-live-llm --split heldout --output "evaluation/regression/live-$run.json"
```

A failing evaluation reports a measured problem. Do not relax criteria to make it pass.

## 4. Measured results

Historical results reported on December 15, 2026. They are not a fresh run of the current code.

### Retrieval

Eight fictional documents, 25 original questions (16 development, 9 held-out), and 18 new frozen questions. The new set was authored after earlier aggregate results were known; it is not external blinded validation. Thresholds stayed fixed during regression.

| Model / dimensions | Threshold | Precision@3 | Recall | MRR | Unsupported rejected | Mean query ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nomic / 768 | 0.65 | 41.0% | 96.2% | 0.962 | 2/3 | 96 |
| EmbeddingGemma / 768 | 0.40 | 41.0% | 92.3% | 0.923 | 3/3 | 97 |
| Qwen 0.6B / 768 | 0.50 | 41.0% | 96.2% | 1.000 | 3/3 | 327 |
| Qwen 0.6B / 1024 | 0.50 | 35.9% | 88.5% | 0.923 | 3/3 | 339 |

New set: 13 relevance questions, three unsupported and two ambiguous. All profiles passed the short RAM benchmark. Nomic remains the active default; native Qwen was not separately threshold-tuned.

Precision@3 measures relevant results divided by three. Recall measures expected sources found. MRR rewards the first relevant result. Unsupported rejection here means no context retrieved. Similarity is not confidence.

### Answer quality

Historical live run: 16/20 answer checks passed (80%), with 84.4% required-fact coverage. A later paired experiment held retrieval context fixed:

| Metric | Before | After |
| --- | ---: | ---: |
| Answer pass rate | 75% | 80% |
| Required-fact coverage | 84.4% | 87.5% |
| Unsupported answers handled | 1/2 | 2/2 |

These are generation diagnostics, not fresh end-to-end retrieval scores. Phrase checks can miss valid paraphrases. H02/H07 still have retrieval gaps; D10 and other flagged cases need semantic review.

### Privacy

| Metric | Original baseline | After improvements |
| --- | ---: | ---: |
| False positives | 3 | 0 |
| False negatives | 4 | 0 |
| Annotated cases | 24 | 50 |

All 50 cases passed with zero measured leakage of annotated original values at the mocked Anthropic transport. No sensitive fixture reached a real provider. This is not a guarantee of anonymization.

163 distinct Python tests were reported verified across full and focused runs. A local live demonstration returned HTTP 200 and both expected facts in 1.364 seconds. External Zoho delivery was not verified in these results.

## Evidence

Raw reports: `apps/jarvis-ai/evaluation/reports/` and `apps/jarvis-ai/evaluation/regression/`. Start with `evaluation/regression/summary.json` relative to the AI app. Preserve the baseline files; do not overwrite or delete them to rerun an experiment.
