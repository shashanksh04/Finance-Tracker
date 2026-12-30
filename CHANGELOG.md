# Changelog

All notable changes to Finance Tracker. Versions follow SemVer.

The three `1.0.1` / `1.0.2` / `1.0.3`-style fix batches below were deployed to production but
were never given release notes at the time; they are recorded here for the first time.

---

## [Unreleased]

### Security

- **New accounts are blocked by default.** Anyone who found the site could create one. Set
  `ALLOW_SIGN_UPS=true` to allow it. Existing accounts keep working, and a new install can still create
  its first account.
- **Web server logs were public in the Docker image.** nginx wrote them into the folder it serves, so
  anyone could open `/nginx-access.log` and see visitors' IP addresses and page requests.
- **`deploy.sh`** no longer serves uploaded files without a sign-in, uses a database password that is
  public in this repository, or replaces `SECRET_KEY` on every run. It now also finishes: it always
  stopped before setting up nginx. It installs pgvector and starts the background worker and scheduler.

### Added

- **Native iPhone app** — a SwiftUI app in `ios/` for transactions, splits, transfers, accounts, card
  statements and recurring payments. It uses the existing API. See [ios/README.md](ios/README.md).
- **Nightly backups** — a `backup` service saves the database and uploaded files, keeping the newest 14
  in `./backups`. `backup.sh restore` puts one back. See `docs/OPERATIONS.md`.
- **Transfers** — move money between two of your accounts from the transaction form, or with
  **Pay card** / **Pay loan** on the Accounts page. A transfer is one record with a source and a
  destination, so it never counts as income or spending. Both accounts must use the same currency.
  An existing expense can be turned into a transfer. Adds `transactions.to_account_id` (migration
  `b8d9e0f1a2b3`).
- **Split transactions** — tap **Split** next to a transaction's category to divide it between
  several. Budgets, analysis, the dashboard and the copilot count each category's share; the account
  balance still changes once. Adds the `transaction_splits` table (migration `f2b3c4d5e6a7`).
  Scanned bills can be split before they are saved. A recurring payment can be split too, and each
  payment it posts is split the same way (migration `a3c4d5e6f7b8`).
- **Recurring transfers** — choose **Transfer** on the recurring form to repeat a savings or card
  payment. It posts as a transfer, so it never counts as spending. It pauses if the two
  currencies stop matching, and is removed with either account. Adds
  `recurring_transactions.to_account_id` (migration `b4d5e6f7a8c9`).
- **Recurring card payments can pay the amount due** — tick **Pay the statement's amount due**. The
  amount is worked out on the day, less anything already paid, and a month with nothing due is
  skipped. The cash flow forecast estimates later statements (migration `c5e6f7a8b9d0`).
- **Categories for recurring payments** — the form now has a category; before, it could not be set there.
- **Card statements** — set a card's statement day and credit limit to see the amount due, due date,
  minimum payment and credit left. **Pay card** offers the amount due, the minimum or the full
  balance. **Edit statement** replaces the calculated figures with the bank's own. A new alert warns
  a week before a card payment is due. Adds columns to `accounts` (migration `e1a2b3c4d5f6`).
- **iPhone app** — add Finance to the Home Screen from Safari and it opens full screen with its own
  icon. **Settings → Notifications** turns on notifications for bills, budgets and goals (iOS 16.4 or
  later, over https). Signing out turns them off for that device. Adds the `push_subscriptions` table
  (migration `d0f1a2b3c4d5`); no extra keys to set up.
- **Budget rollover** — the saved setting now works. Money left at the end of a period is added to
  the next one and builds up from the budget's start date; overspending is not carried. The Budgets
  page shows what was carried over, and alerts, the dashboard, the advisor and the copilot all use
  the larger limit. Changing the amount recalculates earlier periods too.

### Fixed

- **Changing the currency** in Settings now takes effect straight away. Amounts kept the old symbol until
  the page was reloaded. Alert thresholds use your currency too, not always dollars.
- **Cash flow forecast.** Spending on a card is no longer subtracted as well as the planned payment to
  that card. Choosing one account no longer includes other accounts' recurring and future transactions.
- **Alerts** — switching an alert type off now works, a dismissed alert no longer returns 12 hours
  later, and an old alert no longer hides the next bill with the same name.
- **Staying signed in** — losing the connection while the app opens no longer signs you out.
- **Phone layout** — the menu closes after choosing a page, and no page is wider than the screen.
- **Raspberry Pi 5** — one API worker and one Celery process by default, so the speech and receipt
  models load once; model threads leave one core free; PaddleOCR, which crashes on this chip, is no
  longer installed or probed there; downloaded models survive a redeploy (`models` volume); built
  pages are compressed and kept by the browser; `Pillow` and `av` are held at versions the receipt
  and speech libraries can use.
- **Speech** — rebuilt around one recorder and one transcription endpoint, shared by quick add and
  the copilot. Speech always goes to our own server, no longer to the browser vendor's service.
  Fixes: the copilot microphone hanging after a pause, quick add stuck on "listening" after 8
  seconds, the microphone staying on after closing, recordings mislabelled in Safari, replies read
  out after leaving the page, the server freezing while the speech model loads, and AI requests
  sent without the API key. `POST /api/voice/quick-add` is replaced by `POST /api/voice/parse`;
  what was heard and every detail can be corrected before adding.
- **Unreadable records** — a blank in any of 30 fields (such as a goal's saved amount or a category's
  order) made that record, and lists containing it, fail to load. Existing blanks are filled with
  defaults and the database now refuses new ones (migration `c9e0f1a2b3c4`). Edits ignore a null for
  a required field, sync push rejects unusable values, and amounts that are not real numbers are
  refused.
- **Admin stats** — the user count no longer includes deleted users.
- **Copilot** — answers, summaries, suggestions and memory search no longer include deleted
  transactions, bills, goals, budgets, accounts or memories. Asking about a category or account no
  longer fails when several names match.
- **Default dates** — forms, and the date a bill is marked paid, use your local day rather than the
  UTC one. A bill due today is "Due soon" instead of "Overdue".
- **New account currency** — the form starts with your own currency instead of USD.
- **Account ownership** — editing a transaction, creating or editing a recurring item, importing
  with a default account, and sync push now reject accounts that belong to another user. Recurring
  items that already point at such an account are paused instead of posted.
- **Budgets** — "spent" covers the budget's current period rather than its first. The dashboard,
  budget alerts, budget advisor and copilot use the same calculation, and budget alerts can fire
  again in each new period.
- **Net worth** — money owed on credit and loan accounts (a negative balance) now lowers net worth
  in the trend, matching the dashboard total.
- **Recurring dates** — late items are dated the day they were due instead of the day the job ran,
  and schedules on the 29th–31st return to that day after a shorter month. Adds
  `recurring_transactions.anchor_day` (migration `a7c8d9e0f1a2`). New items need an interval of
  1–365, as edits already did; an interval of 0 never advanced and would post every hour.
- **Sync push** — creating, editing, moving or deleting a transaction now updates account balances.
  Date strings are parsed, so records with dates no longer fail on Postgres. A push with an invalid
  transaction amount, type, date or account is rejected as a whole.
- **Category ownership** — transactions, recurring items, budgets, goals, bills, category rules,
  parent categories and alerts reject a category that belongs to another user or was deleted, and
  automatic categorization no longer picks one. Sync push also checks the bill, recurring item and
  parent transaction a record points to.
- **Account balance edits** — changing an existing account's balance now saves instead of being
  ignored. `PUT /api/accounts/{id}` needs `expected_balance` alongside `balance` and returns 409 if
  the balance has changed since. No transaction is recorded for the correction.
- **Budget edits** — changing a budget's category or start date now saves, and the form offers weekly
  budgets, which could not be edited before.
- **Deleted categories** — editing a budget or transaction whose category was deleted keeps that
  category unless another is chosen.
- **Dashboard savings label** — the percentage under Net Savings is labelled as the share of income
  saved (or overspent) instead of "vs last month", and is hidden when there is no income.
- **Editing** — a transaction's category, merchant and notes can be cleared, transactions without a
  description can be edited, accounts with a negative balance can be created and edited, and the
  account form offers the loan and other types, so those accounts can be edited too.

---

## [1.1.0] — 2026-09-28

### Added

- **Cashflow projection** — `GET /api/analysis/cashflow`, `/cashflow` page, sidebar entry.
  Projects the balance forward over 14–365 days from unpaid bills, active recurring
  transactions, and future-dated transactions. Daily buckets for windows ≤31 days, weekly above.
  Reports opening balance, liabilities (un-netted), total in/out, projected closing balance, and
  the lowest projected point with an overdraw warning.
  - Declared with a full `CashflowProjectionResponse` schema rather than left untyped, so the
    contract is discoverable from OpenAPI.
  - `AnalysisService._build_buckets()` and `_balance_as_of()` are pure static methods, so they are
    unit-testable without a database.
  - A response-contract test pins the service's output to `CashflowProjectionResponse`. This
    exists because a required schema field the service never returns 500s every single request
    while every other test still passes — a failure mode that was caught by the release smoke test
    rather than beforehand.
- **`AnalysisService._balance_as_of()`** — extracted from `get_net_worth_trend` so the projection
  and the net-worth trend share one implementation of the future-transaction reversal.
- **`RecurringService.calculate_next_date()`** — promoted from private to public so the projection
  and the hourly Celery job roll recurring dates with identical month-end clamping and `end_date`
  handling.
- **Alembic migration `f1a2b3c4d5e6`** — creates the five indexes declared on models but never
  migrated, so they never existed in the production database:
  `ix_bills_user_due_deleted`, `ix_recurring_next_active_deleted`,
  `ix_transactions_user_deleted_date`, `ix_transactions_user_type`,
  `ix_transactions_merchant_trgm`. Idempotent (`if_not_exists=True`) and reversible.
- **A runnable test suite** — `pytest.ini`, `requirements-dev.txt` (kept separate from
  `requirements.txt` so the production image does not ship pytest), and 22 projection tests. The
  suite is now **47 passing**.
- **Documentation** — `docs/API.md` (generated from the live OpenAPI schema),
  `docs/ARCHITECTURE.md`, `docs/OPERATIONS.md`, `docs/LIMITATIONS.md`, this changelog, and a
  rewritten `README.md` and `PROJECT_MAP.md`.

### Fixed

- **Weekly budgets returned 500** — `budget_service.py` used `timedelta` without importing it.
- **The Bills page crashed on every visit** — it stored the paginated envelope and called `.map()`
  on it. The identical bug had already been fixed on eight other pages; Bills was missed.
- **`create_goal` intent misrouting** — the intent router matched the bare phrase
  "saving goal", so read-only questions like *"how is my saving goal progressing?"* collided with
  the create intent and were routed to the multi-step handler. Now requires an explicit request
  verb.

### Changed

- Version bumped to `1.1.0` in `config.py`, `package.json`, and `package-lock.json`.
- `PROJECT_MAP.md` corrected: stale Windows path, `REDIS :devpassword`, `supervisord user root`,
  the long-resolved microphone `Permissions-Policy` TODO, "routes 15", "ui 5", and every stale
  file count (models 13→12, schemas 18→17, services 18→17, pages 17→18, migrations 8→9,
  types 293→326 lines).
- `README.md` rewritten as an accurate current-state document, including the correction that
  **pgvector is a hard requirement** — migration `a3b8c9d0e1f2` prints a message and succeeds
  without creating the `vector` column when the extension is missing, breaking the entire
  memory/copilot RAG layer silently.

### Known issues at this release

Documented in [docs/LIMITATIONS.md](docs/LIMITATIONS.md). The most significant:

- **The entire AI layer is non-functional** — `OLLAMA_API_KEY` is invalid, so copilot chat
  returns 500, insights have never been generated, and RAG retrieval silently returns nothing.
  Fixable with a valid key plus recreating the `app` container (all three processes; the
  embedding client caches its auth header).
- `sync/push` can write NULLs into columns the schemas treat as required, permanently breaking
  individual records.
- The copilot's 8 finance tools and the admin user count ignore soft delete.
- Account transfers are not implemented.
- `Pillow` is unpinned and EasyOCR 1.7.2 requires `Pillow<11` — a latent OCR breakage.
- No CI; `npm run lint` is unusable (no ESLint config).

---

## [1.0.3] — 2026-09-28

Never released as a version; reconstructed from commit `3b858f1`.

- **Fixed** `GET /api/categories` returning 422 when filtering by an empty `type`; the client now
  omits the parameter instead of sending `""`.
- **Fixed** WebSockets never connecting — the route read the token before accepting the
  handshake, and the manager called `accept()` twice.
- **Fixed** `CategoryBreakdown.category_id` being declared non-nullable, which 500'd every
  analysis endpoint for users with uncategorised transactions.
- **Fixed** the API-backed container healthcheck and an nginx startup wait that removed
  transient 502s after deploys.
- **Fixed** the CSP blocking the Cloudflare Insights beacon.
- Added `toList()` envelope normalisation across 8 pages.

## [1.0.2] — 2026-09-28

Never released as a version; reconstructed from commit `0516973`.

- **Fixed** total OCR failure — ported to the PaddleOCR 3.x constructor and
  `predict()`/`rec_texts` API, and added a subprocess probe with an EasyOCR fallback so PaddleOCR
  segfaults on ARM64 can no longer kill the worker.
- **Security**: generated a strong `REDIS_PASSWORD`, removed the `devpassword` default, added an
  authenticated Redis healthcheck.

## [1.0.1] — 2026-09-27

Never released as a version; reconstructed from commit `2b09ed6`.

- **Fixed** ARM64 deployment breakage, including a platform-pinned image that would not build.
- Fixed five latent runtime bugs found during the deployment audit.

## [1.0.0]

- Initial tagged release. See git history for the pre-1.0 development line.

---

[1.1.0]: https://github.com/shashanksh04/Finance-Tracker/releases/tag/v1.1.0
