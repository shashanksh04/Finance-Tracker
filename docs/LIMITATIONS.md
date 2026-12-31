# Known limitations

Everything below is a real, current state of the system as of **v1.1.0**. Nothing here is
speculative. If you are evaluating whether a feature is safe to depend on, this is the file to
read first.

---

## 1. The entire AI layer is non-functional

**Severity: high. Affects the largest single block of the product.**

`OLLAMA_API_KEY` in the deployed `.env` is not a valid credential. Every call to Ollama Cloud
returns 401, which has the following effects:

| Feature | Symptom |
|---|---|
| `POST /api/copilot/chat` | 500 |
| `POST /api/copilot/chat/stream` | Answers with "Copilot can't answer right now" |
| `POST /api/copilot/simulate` | Degrades gracefully, returns a message instead |
| Automatic insight generation | Has produced **zero** insights, ever |
| Financial memory / RAG | Embeddings fail with 401; retrieval silently returns nothing |
| Goal-spending conflict alerts | Silently never fire |
| OCR LLM parser | Falls back to the regex parser, which works fine |

Three `memories` rows are stuck with no embedding and are retried by Celery beat **every 15
minutes, indefinitely** — there is no backoff and no dead-lettering. The chat service retries
embedding failures three times with a fixed 1s delay, so each failed request takes ~3s longer
than it should.

**To fix:** put a valid `OLLAMA_API_KEY` in `.env`, then restart **all three** supervisord
programs (uvicorn, celery worker, celery beat). Restarting only uvicorn is not enough — the
`EmbeddingService` instance caches the `Authorization` header at construction, so the worker and
beat keep the stale key until they are also restarted.

---

## 2. Sync push

`POST /api/sync/push` rejects the whole push with 404 or 422 if any record in it is missing a
required field, has a value of the wrong kind, or points at something the user does not own. A
client must fix that record before the rest of its changes go through. Nothing in this repo uses
the endpoint since the mobile app was removed.

---

## 3. Correctness gaps in the AI-facing data layer

None known.

---

## 4. Not implemented

- **Transfer extras.** Transfers work between two accounts in the same currency. There are no
  imported transfers and no exchange rates. A recurring card payment for the amount due posts on
  the same day each month, even when the calculated due date moves by a day or more. For later
  statements the forecast only knows card spending that is recurring or already entered. With a
  payment planned, it counts that payment and not the card's spending, so it is too hopeful if a
  fixed payment is less than you spend.
- **"Worth knowing" only sees monthly charges.** Weekly and yearly subscriptions aren't checked for price
  rises, and two charges a month from one name (two plans from one store, say) can't be told apart.
- **Where splits can be made.** On the transaction, scanned bill and recurring forms: not for imported or
  voice entries until they are saved, nor through the copilot. `/api/sync` cannot change a split, so
  changing the amount of a split transaction or recurring payment through it ends the split.
- **Card statements are calculated.** Interest and bank fees count only once entered as transactions,
  the minimum is a percentage estimate, and only the latest closed statement is kept.
- **Weekly budget period.** The endpoint accepts `weekly` and the UI offers it, but until v1.1.0
  it raised `NameError: name 'timedelta' is not defined`. **Fixed in v1.1.0.** No production user
  has a weekly budget, so the fix is unexercised against real data.

---

## 5. PaddleOCR cannot run on ARM64

**Severity: medium, but it is worked around.**

PaddleOCR 3.7's native inference segfaults on the deployment host (Cortex-A76, aarch64). A
segfault cannot be caught in-process, so a naive call would kill the worker. On 64-bit ARM Linux
PaddleOCR is therefore neither installed nor tried, and EasyOCR 1.7.2 is used. Elsewhere it is
probed in a subprocess first.

Consequences:
- `OCR_ENGINE=paddle` cannot work on this host. Use `auto` (the default).
- EasyOCR is materially slower than PaddleOCR. Receipt scans take seconds.

---

## 6. Engineering quality gaps

- **No CI.** The 44-test suite runs only when someone runs it. Nothing gates a push or deploy.
- **`npm run lint` does not work.** No ESLint config, no eslint dependency, and no
  `react-app` type script. The command is referenced but unusable. `npx tsc --noEmit` does work
  and is clean.
- **No frontend tests and no frontend test runner.**
- **61 unused imports** across the backend and frontend (measured with `pyflakes`), including two
  Postgres models in `copilot_service.py` that are imported and never referenced.
- **The JS bundle is 1.14 MB** (317 kB gzipped) and is not code-split. Vite warns about it on
  every build. It is a performance issue, not a correctness one.
- `mypy`/`ruff` are not configured.

---

## 7. Database

- **`pgvector` is not verified by any migration.** Migration `a3b8c9d0e1f2` checks for the
  extension, and if it is missing it prints a message and **exits successfully without creating
  the `vector` column**. The memory and RAG layer then fails at runtime while migrations report
  clean. Install the extension and `CREATE EXTENSION vector;` before relying on those features.
- **`deploy.sh` is not tested on a real Pi.** Its steps were run with stand-ins for the system tools.
- **Backups stay on the Pi.** They are not encrypted or copied anywhere else, and nothing in the app
  warns when one fails; `docker compose ps` does. See [OPERATIONS.md](OPERATIONS.md#backups).
- **`ix_transactions_merchant_trgm` is not a trigram index.** Despite the name, the model
  declares it as a plain b-tree index with no `gin_trgm_ops`, and nothing in the codebase
  references `pg_trgm` or `gin_trgm_ops`. There is no trigram search capability. The index itself
  was missing from every migration until v1.1.0.

---

## 8. Unverified areas

Stated plainly so they are not mistaken for working features:

- **iPhone notifications.** Encryption matches the published standard and the app side was tested in
  Chromium. In the iPhone simulator the app installs and asks for permission, but the simulator's own
  notification service does not stay running, so nothing has been delivered through Apple to a real iPhone. Alerts are created every
  12 hours counted from when the server started, so notifications can arrive at any hour.
- **Voice on the Raspberry Pi.** Speech has been tested end to end on a Mac with synthetic voices
  (24 short clips), not on the Pi and not with a person at a real microphone. If it is slow there,
  set `WHISPER_MODEL=tiny.en`, which mishears more.
- **Calendar, net-worth trend, and the AI decision simulator's happy paths** have been smoke
  tested but not verified against reference data.

---

## 9. Fixed in v1.1.0

For completeness, these were broken and are now fixed:

- Weekly budgets returned 500 (`timedelta` was used but never imported).
- The Bills page crashed on every visit — it stored the paginated envelope and called
  `.map()` on it. The identical bug had already been fixed on eight other pages; Bills was
  missed.
- Five indexes declared on models existed in no migration, so none were present in the
  production database.
- `create_goal` in the intent router matched the bare phrase "saving goal", which misrouted
  read-only questions like "how is my saving goal progressing?" to the multi-step handler.
- The 25-test suite could not be executed at all: no `pytest` dependency, no `pytest.ini`, and
  `asyncio` tests unmarked.
