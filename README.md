# llm-judge-feed-watcher

A self-hosted watcher for RSS/Atom feeds and pages you own. It stores every change it sees and asks a **local** Ollama model whether the change matters for *your* stated goal, keeping the label, the reason, the confidence, the model, the prompt version and the raw output. Nothing is ever dropped because the judge called it noise.

Built with AI assistance.

## What it does

- Watches RSS/Atom feeds (per entry, not per document) and HTML pages that you own or have permission to check.
- A deterministic pre-filter removes whitespace, markup, timestamp, counter, relative-time and reordering churn before any LLM runs. Those changes are still stored, marked `prefiltered`, with the reason.
- A local Ollama judge labels the remaining diffs `significant` or `noise` against the source's goal, with a reason and a confidence. Output is validated against a pydantic schema, repaired once on failure, and otherwise marked `judge_failed`. If Ollama is down, changes stay `pending_judge` and are retried with backoff.
- Alert rules are plain data (label, min confidence, keywords, numeric-change threshold, hybrid mode). Alerts land in a dashboard feed and, optionally, an HMAC-signed webhook that goes through the same SSRF guard as fetching.
- A Next.js dashboard shows one strip chart per source with a draggable threshold, a margin-note detail view, a filterable history table, corrections and an eval page.
- `POST /replay` re-judges stored diffs with another model or prompt version and keeps the old verdicts as history.

Screenshot: none is committed yet. Run the demo below and open the dashboard to see it.

## Quickstart

Requirements: Python 3.12, Node 22 or newer, and optionally [Ollama](https://ollama.com) for the real judge. The demo works with no internet and no Ollama.

```bash
pip install -r requirements.txt
cd web && npm install && cd ..
make dev
```

`make dev` seeds a local demo (a scripted feed and page served from 127.0.0.1, three scripted check rounds, judged by a small keyword stand-in), then starts the demo server, the API on `http://127.0.0.1:8000` and the dashboard on `http://127.0.0.1:3000` (the API also accepts `http://localhost:3000` as an origin). On Windows without `make`, run `scripts/dev.ps1` in PowerShell, which does the same. Seeded sources are labelled **demo data** in the UI and are not results of anything.

To use a real model instead of the stand-in:

```bash
ollama pull llama3.1:8b
rm -f watcher.db   # seeding skips sources that already exist, so reset first (stop make dev)
cd backend
WATCHER_DB_PATH=../watcher.db python -m watcher.seed --judge ollama
```

On PowerShell: `Remove-Item watcher.db -ErrorAction SilentlyContinue; cd backend; $env:WATCHER_DB_PATH = "../watcher.db"; python -m watcher.seed --judge ollama`. Without `WATCHER_DB_PATH=../watcher.db` the seed writes to `backend/watcher.db`, which `make dev` does not serve.

Settings come from environment variables; see [.env.example](.env.example). The defaults are a 15 minute minimum interval per host, a 2 MiB response cap, 5 redirects, and an empty SSRF allowlist. To watch a host on your own LAN, add it to `WATCHER_SSRF_ALLOWLIST`.

Tests and checks (no network, no Ollama):

```bash
python -m pytest -q
make web-test
npm run check:states
python -m eval.check_results
make docs-check
```

(`npm run` scripts are run from `web/`.)

## Architecture

```text
 RSS/Atom feed or owned page
          |
   fetcher.py  -- http/https only, DNS resolved and checked on every redirect hop,
          |       robots.txt (protego), size cap, conditional GET, per-host interval + backoff
          v
   feeds.py / pages.py -- per-entry diff, normalization, deterministic pre-filter
          |
          +--> status prefiltered (stored, shown, never judged)
          v
   judge.py (Ollama, schema-validated) --> verdict rows (history) + audit fields on the change
          |
          v
   rules.py (pure function of change + rules) --> alerts --> dashboard feed / signed webhook
          |
   SQLite (WAL) <--- FastAPI (api.py) <--- Next.js dashboard (web/)
```

One asyncio scheduler loop starts in the FastAPI lifespan. Database writes happen on the event loop, so there is a single writer. The backend lives in `backend/watcher/`, the dashboard in `web/`, the evaluation in `eval/`.

## Beyond the original

The inspiration is [Open Monitor](https://github.com/Dhananjay-JSR/open-monitor), a self-hosted web monitor with an LLM judge. Going only by its Show HN description, it checks pages and has an LLM decide whether a change matters. This project keeps that idea and adds:

- **Suppress never, label always.** Every diff is stored with label, reason, confidence, model, prompt version and raw output. Noise stays visible and filterable.
- **Replay.** Change the model, prompt version or goal and re-judge stored diffs; earlier verdicts stay as history rows instead of being overwritten.
- **Deterministic pre-filter and per-entry feed diffing**, so most churn never reaches a slow local model.
- **Hybrid alert rules.** Keyword or numeric-change matches can alert even when the judge says noise, and the alert records which rule fired and why.
- **A threshold you can drag.** The chart shows how many alerts a min-confidence rule would have produced on past data (the same counting logic is tested against the backend), and saves it as a rule.
- **Corrections that become eval data.** Mark a verdict wrong and export it as a labeled row in the eval format.
- **A reproducible accuracy harness** with baselines, Wilson intervals, per-category confusion matrices and goal-flip pairs (see Evaluation).
- **Network safety by default.** DNS is resolved and private, loopback, link-local and metadata ranges are refused unless allowlisted, redirects are re-validated, robots.txt and a per-host minimum interval are enforced.

Fair comparison: [changedetection.io](https://github.com/dgtlmoon/changedetection.io) is a mature, widely used change-detection tool. From its public documentation it supports far more than this project does (for example browser-rendered pages and many notification integrations). I have not run either tool side by side, so this project does not claim to beat them on features. It is a smaller tool focused on judged significance, auditability and a measured judge.

## Evaluation

The judge is evaluated offline on `eval/data/diffs.jsonl`: 50 labeled before/after pairs, each with a goal (10 dev rows for prompt and threshold tuning, 40 held-out rows for reporting). At least 40% are hard cases (typos inside prices and dates, boilerplate rewrites, counter and related-post churn, reordering, markup-only edits, number changes, negation flips) and five goal-flip pairs apply the same edit to two goals with opposite labels. Validate the file with `python -m eval.schema`.

Provenance, stated plainly: all 50 pairs are author-written snapshots, not mined revisions; the labels are one person's judgment. See [eval/DATA_LICENSE.md](eval/DATA_LICENSE.md). `eval/tools/mine_wikipedia.py` can fetch real Wikipedia revision pairs for hand-labeling, and the schema requires revision IDs for any such record.

Metrics, on the `significant` class: precision, recall and F1 with Wilson 95% intervals, the false-alert rate on noise, a confusion matrix per category, and 3-run agreement at temperature 0. Baselines: always-significant, a changed-character-ratio threshold tuned on dev rows only, and normalize-then-flag-any-change. The harness uses the production normalization and prompt.

Run it (needs Ollama running and the model pulled; tag availability is not verified, so run only what pulls successfully, at least two models for a comparison):

```bash
ollama pull llama3.1:8b
python -m eval.run --model llama3.1:8b --split heldout --runs 3
python -m eval.run --model llama3.1:8b --split dev --spot-check
```

Results are written to `eval/results/<model>-<promptversion>.json` and summarised in [eval/RESULTS.md](eval/RESULTS.md); the dashboard `/eval` page shows the same file. The held-out split should be run once per final prompt version (the harness refuses to overwrite without `--force`). If Ollama is not reachable it exits with a message and writes nothing.

**Results (one model, indicative).** One run exists: `llama3.2` with prompt v1 on Ollama 0.23.3, held-out split, n=40, 3 runs per item. Brackets are Wilson 95% intervals, copied from [eval/results/llama3.2-v1.json](eval/results/llama3.2-v1.json).

| Method | Precision | Recall | F1 | False-alert rate |
|---|---|---|---|---|
| LLM judge (llama3.2) | 0.655 [0.473, 0.801] | 1.000 [0.832, 1.000] | 0.792 | 0.476 [0.283, 0.676] |
| always significant | 0.475 [0.329, 0.625] | 1.000 [0.832, 1.000] | 0.644 | 1.000 [0.845, 1.000] |
| char-ratio threshold (t=0.350, tuned on dev) | 0.594 [0.423, 0.745] | 1.000 [0.832, 1.000] | 0.745 | 0.619 [0.409, 0.792] |
| normalize, flag any change | 0.594 [0.423, 0.745] | 1.000 [0.832, 1.000] | 0.745 | 0.619 [0.409, 0.792] |

The judge missed no significant change (recall 1.000) but raised false alerts on 10 of 21 noise items (0.476), and its F1 is only modestly above the baselines. Agreement across the 3 runs was 1.000 with 0 judge failures. These numbers are on author-written pairs, so they say little about real feeds. No second model has been run, so there is no model comparison yet. CI fails if `eval/RESULTS.md` mentions a model without a matching results file.

To add your own labeled diffs, append JSON lines in the same schema (see `eval/schema.py`), or export your corrections from the History page. Keep ids unique and keep the dev/held-out counts the dataset test expects, or extend that test deliberately.

## Limitations

- v1 handles RSS/Atom feeds and pages you own or have permission to check. There is no JavaScript rendering, no link following and no search monitors. Page sources require an ownership acknowledgement.
- robots.txt and a minimum per-host interval (15 minutes by default) are enforced, and so are the size, redirect and timeout limits.
- n=40 held-out is indicative only, and the labels are one person's judgment.
- A small local model can be inconsistent and can miss real changes. That is why noise is never hidden and why hybrid rules exist as a deterministic backstop.
- Structured output from Ollama requires a local model that supports it; no hosted API is used.
- Single user, no auth. Bind to localhost (the defaults do) and do not expose the API.
- DNS is checked before each request, but the HTTP client resolves again when it connects, so a DNS-rebinding race is not fully closed.
- Judge accuracy has been measured for one small model on synthetic pairs only (see Evaluation); there is no two-model comparison and no real-data result. The pytest suite and Node tests run offline in CI; this README does not report a local test run.
- The seeded demo judge is a keyword rule, not an LLM. Its labels say nothing about model quality.

## License

MIT, see [LICENSE](LICENSE). The shared counting fixture is [shared/threshold_vectors.json](shared/threshold_vectors.json).
