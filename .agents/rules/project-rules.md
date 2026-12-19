# Project Rules — Mirpur Deal Radar

## 1. Tech Stack & Constraints
- **Python:** 3.12+
- **HTTP Client:** `httpx` (async or sync with explicit 15s timeout and realistic browser `User-Agent`). Do NOT use Playwright/Selenium in v1 unless a store strictly blocks `httpx` AND the user explicitly approves it.
- **Validation:** `pydantic` v2 for all data models.
- **Testing:** `pytest` + `pytest-cov`.
- **Frontend:** Vanilla HTML + Tailwind CDN + Alpine.js CDN in `docs/`. No Node.js, no Webpack/Vite, no React build step.

## 2. Core Architectural Rules
1. **Fail-Isolated Adapters:** Every store scraper inherits from `scrapers.base.BaseAdapter`. If one store fails (HTTP 403, timeout, schema change), catch the exception, log it, mark `status="failed"` in `StoreSummary`, and continue running the remaining stores. A single broken store MUST NEVER fail the entire pipeline.
2. **Polite Rate Limiting:** Enforce a minimum 1.5–2.5 second randomized delay between HTTP requests to the same domain. Maximum 2 retries with exponential backoff on 5xx/timeout errors. Never retry on 403/404.
3. **Fixture-First Development:** NEVER write scrapers by guessing live HTML/JSON structures. Always parse against real JSON/HTML fixtures stored in `tests/fixtures/`. If a fixture for a store does not exist yet, stub the adapter with `NotImplementedError` and ask the user to capture the DevTools payload.
4. **Zero Live Network Calls in Tests:** `pytest` MUST run 100% offline using local fixtures and mocked `httpx` responses.
5. **No Secrets in Code:** Read `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` strictly from environment variables.

## 3. Repository Layout
```text
mirpur-deal-radar/
├── SPEC.md
├── pyproject.toml
├── config/
│   ├── stores.json
│   └── staples.json
├── src/
│   ├── models.py
│   ├── cli.py                 # Entrypoint: `python -m src.cli run`
│   ├── scrapers/
│   │   ├── base.py
│   │   ├── chaldal.py
│   │   ├── shwapno.py
│   │   ├── meenabazar.py
│   │   └── agora.py
│   └── engine/
│       ├── normalizer.py
│       ├── scorer.py
│       └── notifier.py
├── tests/
│   ├── fixtures/
│   ├── test_normalizer.py
│   ├── test_scorer.py
│   └── test_adapters.py
├── docs/
│   ├── index.html
│   ├── manifest.json
│   └── data/
│       └── deals.json
└── .github/
    └── workflows/
        └── weekly_scrape.yml