# Paddle Billing implementation plan

## Design

Build [Paddle Billing](PADDLE.md) in six phases through sandbox acceptance. Paddle collects payments. FastAPI grants organization access from verified records and continues to enforce [membership, roles and job scope](PLAN_ACCOUNT_MANAGEMENT.md). Keep live setup, real payments, deployment and infrastructure changes outside this build.

| Module                                                                                      | Responsibility and dependencies                                                                                                                                                                                                                                                                |
| ------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `config.py`, new `billing_catalog.py` and `paddle_client.py`                                | Validate one explicit environment and its catalog. Keep the [Python SDK](https://developer.paddle.com/sdks/libraries/python/), API calls, signature verification and provider errors in the client. Inject it through `api.py` so tests can substitute a stand-in.                             |
| New `billing_models.py` and `billing_store.py`                                              | Own private SQLAlchemy records, organization locks, purchase reservations, event claims and billing history. Keep development fixtures in the existing `Organization` fields. A pass and a recurring term can overlap, so one expiry field cannot represent both.                              |
| New `billing_routes.py` and `billing.py`                                                    | Validate requests and reuse `Verified`, `Staff` and `Admin` from `dependencies.py`. The service resolves the organization, selects an eligible offer and coordinates checkout, portal and invoice requests through the store and client. Billing remains reachable during recruitment lockout. |
| New `billing_events.py` and `billing_worker.py`                                             | Receive verified events durably, then process and reconcile them using the store and client. Run a separate database-backed worker alongside the existing development processes so a slow Paddle call cannot delay a webhook response or a screening claim.                                    |
| `subscriptions.py`, `staff_routes.py` and `screening_pause.py`                              | Derive access, reason and next transition from local records and UTC time. Use the same rules for `GET /api/me`, staff authorization, public intake and screening selection. Account for actual lockout intervals when resuming work.                                                          |
| `App.tsx`, `PublicLayout.tsx`, `SubscriptionSettings.tsx` and new shared pricing components | Share one typed Paddle.js adapter and four offer cards across public pricing and Settings. Use `api.ts` for authenticated actions. React presents the server's decision and refreshes it after checkout and at access boundaries.                                                              |

### Decisions and dependencies

- **Catalog.** One Strawcas HR product, quantity one, covering the management account and up to 10 additional members. Use the same features for every term. Propose the SaaS tax category. Confirm the account's tax treatment before creating missing sandbox entries.
- **Country pricing.** Charge USD in the Philippines. Keep [the peso conversions](PADDLE.md#country-pricing) for owner review until rounding is agreed. Label any displayed PHP equivalent as an estimate and explain that bank rates vary. Recommend [automatic conversion](https://developer.paddle.com/build/products/offer-localized-pricing/) for GB, IE and AU. Get approval before changing settings or applying fixed overrides. Check [currency minimums](https://developer.paddle.com/api-reference/currencies/list-currencies/) before enabling each Day Pass market.
- **Sandbox prerequisites.** Confirm a separate HTTPS checkout URL on a Strawcas HR domain, a reachable webhook endpoint, sandbox credentials and designated synthetic organizations and Admins before external testing. The CLI connection reported in the spec establishes tool discovery only. Verify actual permissions in Phase 6. Report any missing endpoint or permission and continue independent offline work.
- **Policy and term changes.** The owner decides refund eligibility, request window, contact method and access effects for passes, subscriptions and disputes. Hold unresolved cases for review. Offer switching only if sandbox proves the new term starts at the original renewal with the confirmed amount. Otherwise keep cancellation and subsequent resubscription.

Follow [Process](PROCESS.md) in each implementation phase. Add tests with the change, verify the checkboxes, obtain an independent review of the diff, fix blockers, update this plan and [Status](STATUS.md), and commit only the reviewed work. Leave unverified criteria open. Never push.

## Phase 1 — Environment, catalog and storage

Add `paddle-python-sdk` with uv and `@paddle/paddle-js` with npm in their respective workspaces. Update both lockfiles and [Tech Stack](TECH_STACK.md). Document empty `PADDLE_ENVIRONMENT`, `PADDLE_CLIENT_TOKEN`, `PADDLE_API_KEY`, `PADDLE_WEBHOOK_SECRET` and environment-specific catalog and URL settings in `.env.example`. Keep the plugin's `PADDLE_SANDBOX_API_KEY` separate. Derive the API host and Paddle.js environment centrally. No private setting goes into `VITE_` variables.

Define seven price mappings. For each recurring option, use a [one-day free trial with payment method](https://developer.paddle.com/build/trials/create-trial/) and a matching standard price without a trial. Keep USD monthly equivalents as descriptions of the USD offer only.

| Offer    | USD minor units | Billing cycle | Price variants     |
| -------- | --------------: | ------------- | ------------------ |
| Day Pass |         `"100"` | None          | One-time, no trial |
| Monthly  |        `"1000"` | 1 month       | Trial and standard |
| 6 Months |        `"4800"` | 6 months      | Trial and standard |
| Yearly   |        `"7200"` | 1 year        | Trial and standard |

Migrate from Alembic `0013`. Store organization and environment with customer links and billing contact, purchase attempts, subscriptions, transactions, adjustments and event history. Retain product and price IDs, amount in minor units, currency, status, trial consumption, paid-through dates, scheduled actions, occurrence times and access changes. Key provider entities by environment and ID. Keep pass fulfillment unique per completed transaction and recurring history across cancellations. Exclude card details, applicant data and temporary links.

- [x] `npm run check:python` passes with isolated SQLite. `GET /api/billing/config` returns `200` with only public configuration or a disabled reason. Missing or mixed settings disable new billing actions with `503`. Health, sign-in, setup and existing valid access still work. No fallback to another environment.
- [x] Test `test_` with `sandbox-api.paddle.com` and reject live credentials, wrong hosts, missing variants, mixed catalog IDs and mismatched destinations using stand-ins. Check settings and errors for secret exposure.
- [x] `npm run check:postgres` verifies a clean install and upgrade from `0013`, unchanged fixtures and recruitment records, row-level security and denied client-role access. Enforce one owner per Paddle customer, one open purchase and one current subscription per organization per environment. Verify the development reset preserves billing history on a disposable database.

## Phase 2 — Verified events and recovery

Implement `POST /api/billing/webhook` before enabling purchases. Use [SDK signature and timestamp verification](https://developer.paddle.com/webhooks/about/signature-verification/) on the original request bytes before JSON parsing. Commit a minimal, replayable event record keyed by environment and `event_id` before [acknowledging delivery](https://developer.paddle.com/webhooks/about/respond-to-webhooks/). Keep provider lookups out of this request.

Subscribe the destination to these events. Match the reserved transaction, customer, product, allowed price, quantity, currency and Paddle totals. Hold unlinked or conflicting records without granting access. Email, browser metadata and a purchase reference alone cannot establish ownership.

| Entity                                                                | Events                                                                                                                                                                                                                                                                          | Processing                                                                                          |
| --------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Customer                                                              | `customer.created`, `customer.updated`                                                                                                                                                                                                                                          | Update the linked billing contact without moving ownership.                                         |
| Subscription                                                          | [`subscription.created`](https://developer.paddle.com/webhooks/subscriptions/subscription-created/), `subscription.updated`, `subscription.trialing`, `subscription.activated`, `subscription.past_due`, `subscription.paused`, `subscription.resumed`, `subscription.canceled` | Link the originating transaction. Track verified trial, period, status and scheduled changes.       |
| Transaction                                                           | `transaction.completed`, `transaction.payment_failed`, `transaction.past_due`                                                                                                                                                                                                   | Distinguish passes, zero-value trials, first collections and renewals on the verified subscription. |
| [Adjustment](https://developer.paddle.com/api-reference/adjustments/) | `adjustment.created`, `adjustment.updated`                                                                                                                                                                                                                                      | Reconcile the original transaction and apply the approved refund or dispute policy.                 |

Use recoverable claims, retry delays and atomic writes for entity changes, processing outcomes and access history. Compare `occurred_at` per entity. Preserve older payment evidence without overwriting newer status. Reconcile ties, missing dependencies, uncertain purchases and renewal boundaries using Paddle lookups and [event history](https://developer.paddle.com/api-reference/events/list-events/). Keep a failed item visible for replay after retries. Start the worker with `npm run dev` when configured.

- [x] Valid signed requests, including duplicates, commit before returning `200` within five seconds of arrival. Acknowledge unrelated verified events without changing access. Missing, expired, wrong-secret and tampered signatures return non-2xx with no writes. A failed commit returns `503`.
- [x] SQLite and disposable PostgreSQL tests deliver events in both orders, concurrently and after a simulated worker crash. A replay with a new notification ID applies once. A stale update cannot undo cancellation. Missing events reconcile without granting a second term or restarting a pass.
- [ ] Tests reject mismatched purchases, forged references and cross-environment records. Pending adjustments preserve access. Match refunds, disputes and reversals to the original transaction and test the approved outcomes when available. Keep unresolved policy checks open.

## Phase 3 — Recruitment access and lockout

Replace the unconditional grace calculation in `subscriptions.py` and `staff_routes.py`. Evaluate each source independently at request and claim time, even when no new event arrives. Recruitment remains available while any source qualifies. Return the effective state, reason, dates, next transition and allowed actions in `/api/me`. Remove the automatic active-to-grace transition in `App.tsx`. Refresh against server time, on focus and after an access denial. Hide stale recruitment data while rechecking expired access.

| Verified source       | Access boundary                                                                                                                                                                                                            |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Day Pass              | Start at [`transaction.completed`](https://developer.paddle.com/webhooks/transactions/transaction-completed/) occurrence. Stop exactly 24 hours later. Missing or failed payment grants nothing.                           |
| First recurring trial | Stop at the verified trial end unless paid access follows. No grace for a missing or failed first charge, including `past_due`.                                                                                            |
| Paid recurring term   | Use verified billing dates. For a failed or unresolved renewal on that same previously paid subscription, reconcile and keep access until exactly seven days after the last paid term's end. Show the persistent reminder. |
| Cancellation or pause | Stop that subscription at the effective time even if the final event arrives late. A verified resumption, renewal or new term can restore access.                                                                          |
| Development fixture   | Retain the existing expiry plus seven days. Fixtures never establish Paddle payment or trial history.                                                                                                                      |

Use equivalent checks in `permits_recruitment` and `recruiting_organizations`. Recheck public intake after uploads. Under the organization lock, call `resume_queue` once per actual gap in overall access, preserving retry delays and elapsed allowances across downtime. Keep existing consent, lease and [screening privacy rules](PLAN_SCREENING.md).

- [x] Controlled clocks test just before, at and after each boundary. A pass completed Monday at 09:15 Manila time and delivered at 09:20 expires Tuesday at 09:15. Late delivery after expiry grants no current access. Repeated failures, a previous pass and a zero-value trial never extend grace. Pass expiry preserves a valid subscription and immediate cancellation preserves any remaining pass.
- [x] Staff APIs, SQL worker selection and `/api/me` agree for every case. During lockout all roles receive `403` for recruitment. Public job detail, résumé extraction and submission return `404`, including an already-open form. No application or orphaned upload remains. Role-permitted Settings stay available.
- [x] Queued runs, retries and expired leases start no model calls while locked. Eligible in-flight work can finish and other organizations continue. After a lockout longer than 48 hours, eligible work resumes once with its remaining allowance. Withdrawn consent still blocks processing. PostgreSQL verifies concurrent claim and renewal behavior.
- [x] Playwright checks the reminder, lockout on an open applicant view, unchanged role scopes after recovery and the original `/apply/:publicId` link. Only published jobs within their deadlines reopen.

## Phase 4 — Admin checkout and billing self-service

Accept an offer selection at `POST /api/billing/checkout`. Resolve the active Admin and organization on every request. Lock the organization, recheck eligibility and reserve the purchase before calling Paddle outside the database transaction. Choose the price from verified organization history. Only a verified recurring start consumes the trial, permanently across Admin changes and resubscriptions.

Create an [automatically collected transaction](https://developer.paddle.com/build/transactions/pass-transaction-checkout/) for one item with an opaque purchase reference and the verified Admin's email for prefill. Save its ID before returning it. On a [timeout](https://developer.paddle.com/sdks/libraries/), look up the existing transaction by ID or reconcile the reference against Paddle records. Resume an eligible attempt or confirm it can no longer be paid before replacing it. Keep ambiguous outcomes pending. Never treat an overlay close as proof of cancellation.

[Paddle can reuse customers by email](https://developer.paddle.com/build/customers/create-update-customers/). Check ownership before checkout and again before opening a [customer portal session](https://developer.paddle.com/api-reference/customer-portals/create-customer-portal-session/). A shared or uncertain customer history blocks portal access until reconciled. Use the organization's verified transaction for a pass-only [invoice](https://developer.paddle.com/api-reference/transactions/get-transaction-invoice/). Return only the fresh link with caching disabled. Never persist or log the URL.

- [x] Checkout, portal and invoice requests return `401` when signed out and `403` for unverified, non-Admin, suspended, removed or demoted callers. Reject injected organization, customer, price, quantity and amount fields with `422`. No unauthorized request calls Paddle.
- [x] An eligible Admin receives `201` with the attempt and transaction IDs. `GET /api/billing/checkout/{attempt_id}` returns `200` with the organization's pending, confirmed or failed outcome and `404` for another organization's attempt. In a PostgreSQL race across two Admins or tabs only one provider creation succeeds. A conflicting purchase or changed trial eligibility returns `409` and requires a fresh preview. Test a lost create response, delayed webhook, decline, abandonment and safe retry with no duplicate charge, pass, subscription or trial.
- [x] Reject stacked passes and passes during trial, paid access or renewal grace. Permit another pass at expiry and a subscription during a pass without shortening it. Direct recoverable subscribers to **Manage billing**. A prior pass preserves trial eligibility. Returning subscribers pay immediately.
- [x] `POST /api/billing/portal` returns a fresh link on each authorized request for the correct customer and subscription. `POST /api/billing/invoice` works for a completed pass without a subscription. Test an Admin changing organizations, a reused email and an unlinked customer. No other organization's history is visible.

## Phase 5 — Pricing, checkout and confirmation

Add public `/pricing` to the shared navigation with signup and sign-in links. Reuse the four cards in `/settings?section=subscription`. Display the full term, payment due today, trial requirement, first charge date, recurring total and frequency. For an overlapping pass, show its original expiry and the subscription start before confirmation. Show timestamps with time zones.

Use [`Paddle.PricePreview()`](https://developer.paddle.com/build/checkout/build-pricing-page/) for the public catalog and the organization's eligible variants from `/api/me`. Describe trial eligibility conditionally for visitors. Use a valid country only from a trusted server-side location header, otherwise omit it. Render each line's `formattedTotals` unchanged. Invalidate stale responses on changes to organization, eligibility or location. Show price, tax and address changes before payment. Block checkout on a failed or stale preview and offer retry. Flag and block below-minimum offers.

Use **Buy day pass** and **Subscribe** to open `Paddle.Checkout.open()` by transaction ID with `displayMode = 'overlay'` and `variant = 'one-page'`. Propose `/checkout` for the [default payment link](https://developer.paddle.com/build/transactions/default-payment-link/). Validate the Admin and linked transaction before initializing Paddle.js with `_ptxn`. Prevent automatic opening from untrusted query parameters on other pages. Redirect successful checkout to the absolute app URL for `/welcome`.

- [x] `npm run check:ts` passes. Vitest covers the four cards, trial and returning prices, absent or invalid country, exact formatted totals, changed tax, slow responses, retry and disabled configuration. Replace placeholder assertions in `App.test.tsx` and `e2e/pilot.spec.ts` while retaining offline disabled-state coverage.
- [x] Playwright with Paddle stand-ins follows `/` → `/pricing` → signup or sign-in → Subscription. Members can read prices and status. Only current Admins can pay or manage billing. Check prefill, one overlay, valid and foreign payment links, close, decline and retry.
- [x] `/welcome` checks the saved attempt ID with the server. Show confirmation pending until that purchase is verified, even when a pass already grants access. Test direct visits, delayed events, refresh, a bounded wait with a retry and a link back to Settings. Browser callbacks change no access.
- [ ] Settings shows current term, status, trial end, renewal or expiry, grace deadline, scheduled change, last access date and next action. Verify invoices, payment updates and cancellation through the portal. Pass-only users see a receipt and no cancellation control. Check [brand and accessibility](BRAND.md), keyboard focus and feedback at desktop and narrow widths.

## Phase 6 — Offline checks and sandbox acceptance

Run the following in order. Record each [sandbox criterion](PADDLE.md#4-sandbox-verification) with expected and observed results, relevant IDs, delivery status, stored state and actual access. Separate controlled-clock tests, simulations and observed sandbox transactions. Resolve failures before dependent checks. Document unavailable evidence without secrets or personal data.

- [x] From PowerShell, `npm run check` passes offline without Docker or `.env`, including both 80% coverage gates and Playwright. `npm run check:postgres` passes on disposable PostgreSQL and `npm run build` produces the frontend bundle. Automated checks make zero calls to external services.
- [x] Verify the designated development database and synthetic test identities before `npm run db:migrate`. Preserve `straworg`, its Monthly fixture and the legacy seed key. Use separate test organizations for first trials, conversion, failed renewals and scheduled cancellation.
- [x] Use `paddle-sandbox` to read `GET /settings/checkout-payment-methods`, `GET /settings/tax`, `GET /settings/balance-currency` and inspect **My account → Settings → Currencies**. Report results and obtain approval before changing these settings.
- [x] Use `paddle-sandbox` to inventory all products and prices first. Reuse exact matches, report conflicts and create only missing approved entries. Read back one product and seven prices. Record the real environment, IDs, option, cycle, trial, quantity, currency, amount and approved overrides for both recurring variants. Never fabricate IDs.
- [x] Obtain the sandbox client token, set the owner-confirmed default link via `PATCH /settings/checkout-url` or the dashboard and configure the Phase 2 notification destination. Store its secret securely. Run `npm run dev` and verify the API, web app and both workers. Verify token, host, catalog, link and actual signed delivery together. Isolate any simulations from the records used for checkout acceptance.
- [ ] Compare all four options in PH, GB, IE and AU, including both recurring variants. Match currency, full term, tax and amount due today for identical details. Repeat without a country header and with an address change. Confirm USD in PH and check Day Pass minimums in every enabled currency.
- [ ] Use [sandbox cards](https://developer.paddle.com/sdks/sandbox/) ending in `0002` for decline and `4242` for success. Test missing payment, competing Admins and retry. A US$1 pass reaches `/welcome`, unlocks only its organization and creates no subscription, trial or renewal. Compare its UTC deadline with the event. Replay and verify no extension.
- [ ] Verify all three one-day trials, including a subscription during a pass. Test missing and failed first charges, including `past_due` after a previous pass. Verify no grace, no second trial with another Admin and immediate standard pricing on resubscription. Observe trial conversion and a **paid** Monthly `transaction.completed`. A zero-total trial is insufficient.
- [ ] Use the card ending in `3184` for initial success and subsequent decline. Distinguish a failed first collection from a failed paid renewal. Verify recovery, pause and resumption. Record which boundaries occurred in sandbox alongside the full seven-day controlled-clock results for staff, public jobs and screening.
- [ ] Confirm successful deliveries under **Events → Notifications** and compare Paddle with the authorized data layer. Replay older events. Check the correct Admin portal, invoices, payment options, pass receipt and denial cases.
- [ ] On the paid sandbox subscription only, [change Monthly to Yearly](https://developer.paddle.com/build/subscriptions/replace-products-prices-upgrade-downgrade/) immediately with `do_not_bill`. Verify `subscription.updated`, same product, new price, uninterrupted access and no charge. Then [schedule cancellation](https://developer.paddle.com/api-reference/subscriptions/cancel-subscription/) for `next_billing_period`, verify continued access and the pending date, and cancel immediately. Confirm `subscription.canceled`, stored status and access.
- [ ] On a different subscription, observe scheduled cancellation through its effective date, checking before, at and after. Separately verify whether a future term change preserves the renewal date and quoted total with no early charge or credit. Only if proven, add and test an Admin confirmation showing the next amount and date. Otherwise defer switching. Never expose the immediate test change in the app.
- [x] Complete the whole-build review, repeat the three root checks after fixes and record results, costs and gaps. Preserve destinations, secrets, catalog, customers, transactions, subscriptions and corresponding database history. Only an unrelated, explicitly identified simulator artifact may be removed with prior developer approval.

If setup is blocked, record the exact operation and permission. Use **My account → Settings → Authentication** for the sandbox key or client token, **Catalog → Products** for missing catalog access, **Checkout → Checkout settings** for the confirmed non-localhost link (`checkout_settings.write`), and **Events → Notifications** for the destination and signing secret. Keep secrets in ignored configuration.

### Verification record · 19 December 2026

Read-only sandbox checks found no active or archived products or prices. Checkout methods include Apple Pay, Bancontact, cards and PayPal. Paddle returned minimum transaction amounts of USD 0.70, GBP 0.55, EUR 0.65 and AUD 1.10. These limits alone do not establish which conversions are enabled or what checkout will charge.

The sandbox key lacks `tax_settings.read` for `GET /settings/tax` and `currency_conversion.read` for currency conversion settings. Paddle denied `GET /settings/balance-currency` without identifying a specific permission. Review [sandbox key access](https://sandbox-vendors.paddle.com/authentication-v2) and confirm tax treatment and enabled currencies before creating the catalog.

The owner deferred the checkout and webhook URLs and synthetic test organizations. No hosted database migration, account change, provider simulation, payment or paid model call was made. There are no sandbox purchase IDs, deliveries, stored purchase records or resulting access changes to report. The following observations use synthetic records and stand-ins unless a sandbox read is explicitly described.

| [Criterion](PADDLE.md#4-sandbox-verification) | Expected result | Local evidence and remaining sandbox work |
| --- | --- | --- |
| 1 | All settings belong to sandbox | Missing and mixed settings disabled billing. Verify the token, link and signed destination together. |
| 2 | Four offers match checkout by country | Tests covered formatted previews, tax changes, missing location and minimums. The empty sandbox catalog prevents PH, GB, IE and AU comparisons. |
| 3 | US$1 buys exactly 24 hours in PH | Controlled time verified expiry from completion, replay safety and no grace. Verify the address, USD total and one-time charge in checkout. |
| 4 | Only verified success unlocks the buyer | Chromium exercised decline, retry and pending confirmation. Both card outcomes await sandbox delivery. |
| 5 | No duplicate or shortened entitlement | Two Admins raced on PostgreSQL and created one transaction with a stand-in. Overlap tests preserved access. Repeat in sandbox. |
| 6 | One trial per organization | Tests checked trial eligibility after a pass and standard prices for returning subscribers. Verify all three trial variants and resubscription. |
| 7 | No unpaid pass or first-charge grace | Synthetic failures and controlled deadlines denied access even after a previous pass. Repeat with missing and declined payments. |
| 8 | Paid Monthly conversion and recovery | A synthetic paid term, failed renewals and recovery updated stored access. Observe a real sandbox conversion and subsequent decline. |
| 9 | Verified events match provider history | Signature, recovery, duplicate and stale-event tests passed. Compare actual notification deliveries with stored records. |
| 10 | Only authorized Admins get billing links | Stand-ins verified portal isolation, payment-method changes and pass invoices. Open the actual portal and invoice in sandbox. |
| 11 | Immediate test change keeps access without charge | No paid sandbox subscription exists for this test. The app offers no immediate switch. |
| 12 | Scheduled then immediate cancellation | Synthetic cancellation stopped subscription access and preserved an overlapping pass. Check both actions on the paid sandbox subscription. |
| 13 | Scheduled cancellation takes effect on time | Verify the effective date on a separate subscription. Term switching stays deferred pending proof of the future date and charge. |
| 14 | Seven days of paid renewal grace | Controlled clocks verified the fixed deadline, lockout and recovery. Staff, public links and screening were tested locally. No sandbox transitions were observed. |

### Sandbox setup on 20 December 2026

Verified the configured development target, schema revision and availability of the synthetic identities. `npm run db:migrate` upgraded `0013` to `0016`. The original `straworg` Monthly subscription, expiry and the separate legacy seed fixture matched before and after migration.

Created four synthetic development organizations. Paddle QA Pass has two Admins for concurrency and trial eligibility checks. Paddle QA Monthly, Paddle QA Renewal and Paddle QA Cancel each have one Admin. All five signed in. The local API returned `200` from `/api/me` with trial eligibility and unsubscribed status and `403` from `/api/jobs`. No email invitations were sent. Keep the test credentials in the ignored `.env.paddle-qa` file.

Paddle sandbox reported location-based tax, USD balance and Apple Pay, Bancontact, cards and PayPal enabled. The active and archived catalog was empty. Created and read back **Strawcas HR** (`pro_01ma9jaxpgb6sxea934f5aen7x`, SaaS). All seven active prices use quantity one, USD, location-based tax and no fixed overrides. Each free trial requires a payment method. The local catalog validator matched every price.

| Option | Cycle | USD minor units | Sandbox standard price | Sandbox one-day trial price |
| --- | --- | ---: | --- | --- |
| Day Pass | Once | 100 | `pri_01ma9jaxyy7jx8n07arnq0b6f9` | None |
| Monthly | 1 month | 1000 | `pri_01ma9jay7t0c29r9v9gxb537gz` | `pri_01ma9jayg90gnawktfjnszqkq4` |
| 6 Months | 6 months | 4800 | `pri_01ma9jayrpjwqrhqcfnjn8jm16` | `pri_01ma9jaz267996c37jexw72pz5` |
| Yearly | 1 year | 7200 | `pri_01ma9jazabcfqkgb9ss3dsaykc` | `pri_01ma9jazjr6q1br7zwknekfx75` |

Without an address, Paddle returned the base USD prices and zero tax. The initial address-only previews returned USD for every country. After the owner enabled `currency_conversion.write`, the approved sandbox update enabled automatic conversion for GBP, EUR and AUD. Reading the settings back confirmed exactly those three currencies.

Each cell below shows the full term total with included tax in parentheses. Address-only requests for all seven prices returned USD for PH, GBP for GB, EUR for IE and AUD for AU. The automatic totals and taxes matched the earlier explicit currency requests. Standard transaction previews matched the price previews, and each trial transaction preview showed zero due today. All four Day Pass totals exceeded the applicable minimum.

The backend quoted the expected amounts for all 28 combinations of price and currency. In a separate Chromium session, Paddle.js returned the same formatted term totals for all four addresses. Omitting the address returned USD in this session. These point-in-time preview results still need comparison with actual checkout, including a change of address.

| Country and currency | Day Pass | Monthly | 6 Months | Yearly |
| --- | ---: | ---: | ---: | ---: |
| PH USD | 1.00 (0.11) | 10.00 (1.07) | 48.00 (5.14) | 72.00 (7.71) |
| GB GBP | 0.78 (0.13) | 7.84 (1.31) | 37.62 (6.27) | 56.43 (9.40) |
| IE EUR | 0.94 (0.18) | 9.37 (1.75) | 44.99 (8.41) | 67.49 (12.62) |
| AU AUD | 1.55 (0.14) | 15.47 (1.41) | 74.27 (6.75) | 111.40 (10.13) |

The ignored `.env` holds an active client token, the sandbox catalog and a separate backend API key. The backend key returned `200` for prices, client tokens, checkout URL, notification settings, events, customers, transactions, subscriptions and currencies. The token and all seven prices matched the configured sandbox account. No write permissions were inferred from these reads. The backend needs these [Paddle permissions](https://developer.paddle.com/api-reference/about/permissions/).

- Read checkout settings, client-side tokens, notification settings, notifications, prices and subscriptions.
- Read and write customers and transactions.
- Write customer portal sessions.

The existing AWS site at `https://www.hr.strawcas.online` still serves the previous build. The owner approved a separate hostname. The tunnel and sandbox checks below left the AWS site unchanged.

### Sandbox checkout on 20 December 2026

The dedicated Cloudflare tunnel `strawcas-hr-sandbox` serves the built app on [hr-sandbox.strawcas.online](https://hr-sandbox.strawcas.online/pricing). The sandbox default payment link is `https://hr-sandbox.strawcas.online/checkout`. Platform destination `ntfset_01ma9pbzh3cssbpzzrt6g5fyzc` points to `https://hr-sandbox.strawcas.online/api/billing/webhook` with the 15 Phase 2 event types. The backend verified all settings against Paddle. The signing secret is in the ignored local environment. Running `npm run dev` separately verified the API and both worker processes. Chromium rendered USD 1, 10, 48 and 72 on `http://localhost:5173/pricing` with the actual sandbox token. The public endpoint returned 400 for an unsigned notification. Unauthenticated `/api/me` returned 401 and the gateway returned 404 for recruitment, API docs and environment files.

**Observed purchases.** Playwright used synthetic Admins and Paddle test cards on the sandbox host. All five successful checkouts showed confirmation at `/welcome`. All dates in the table are 21 December 2026 in UTC. The four subscriptions were trialing with zero collected and no paid period.

| Test organization | Purchase | Transaction | Subscription | Verified deadline |
| --- | --- | --- | --- | --- |
| Pass | Day Pass, USD 1 | `txn_01ma9pecx2b09c2jdnfp941c7w` | None | 12:24:10.295467 |
| Monthly | Monthly trial | `txn_01ma9pjfb45nepy6kfp4ak8vpv` | `sub_01ma9pk296rq4ga6qrw9fp4gb2` | 12:24:56.864 |
| Cancel | Yearly trial | `txn_01ma9ppfs3srtps9mrsw8dtb0b` | `sub_01ma9ppr3epd6gdywt4xsg2cgd` | 12:26:57.512 |
| Renewal | Monthly trial | `txn_01ma9pq0jsdm88atch63g65we3` | `sub_01ma9pq8kz0sxnac7d80aerh4n` | 12:27:14.427 |
| Pass | Six-month trial during pass | `txn_01ma9pmmpz5t4gby5vgnxdrne3` | `sub_01ma9pv7skr2njjedjbxzzebgc` | 12:29:24.643 |

- **Pass and concurrency.** Two Admins competed for the same pass. The server returned 201 and 409 and saved one purchase. Abandonment and a decline left all four organizations without access. Retry used the same transaction and unlocked only the buyer. The Philippine total included USD 0.11 in tax. The deadline is exactly 24 hours after the completion event. The pass-only Admin retrieved a PDF invoice and had no cancellation control.
- **Trial and portal.** The Monthly portal showed the correct plan, payment method and cancellation controls. The Yearly portal showed USD 72 including USD 7.71 tax. Paddle's mock 3DS approval completed the six-month trial using the card ending in `3184`. The second Admin saw the original pass deadline alongside the trial and all purchase buttons were disabled.
- **Scheduled cancellation.** Paddle accepted `next_billing_period` on the Yearly trial. Event `evt_01ma9ps8sw0m072yt5j98349ch` set the stored cancellation date to the original trial end. Settings showed the same date and continued access. Evaluating the recorded deadline with a controlled clock returned active immediately before and locked at and after it. Observing the actual cancellation still requires the provider transition.
- **Address change.** The Monthly overlay initially showed USD 10 per month and zero due today. Changing countries within the reserved USD transaction changed tax labeling and retained USD. The original previews selected local currencies automatically. Keep cross-market checkout acceptance open until fresh local-currency transactions and address changes are verified together.
- **Delivery and recovery.** All 19 original notifications arrived on the first attempt and matched stored event IDs. The worker processed 15 and reconciled four. No events remained pending. Paddle's separate event stream returned 18, omitting the Renewal creation event `evt_01ma9pq8rt3ve0q79kvtwp86qe` that arrived by webhook. Rereading the stream through the worker preserved the single pass and deadline. Paddle denied a direct replay of notification `ntf_01ma9phn7j0xfs2m3w7618ypbj` for event `evt_01ma9phmsqkbdk61jx3m76q299`. Verify connector permission `notification.write` or replay from the sandbox dashboard.
- **Still pending.** Verify first charges, paid renewal, recovery, switching and cancellation on the designated subscriptions as those dates arrive. Keep all records. No real payment, paid model request or AWS deployment occurred.

## Separate live review

Begin [live readiness](PADDLE.md#5-live-readiness) only after sandbox acceptance and explicit developer approval. Follow [Paddle's checklist](https://developer.paddle.com/build/go-live-checklist/). Record evidence and a specific fix for each gap.

- [ ] Obtain owner approval for the live hostname, revised invitation language in `LegalPages.tsx` and `LandingPage.tsx`, self-service signup, Paddle data sharing, passes, trial conversion, renewals, refunds and cancellation. Verify the HTTPS site, pricing, features, contact within two clicks and working links to `/terms`, `/privacy` and the approved refund and cancellation policy.
- [ ] The developer submits each checkout domain and subdomain for [website approval](https://www.paddle.com/help/start/account-verification/what-is-domain-verification). Confirm approval before setting the live default payment link. Use `paddle-live` with the developer's separate key, `live_` token, `api.paddle.com`, destination and signing secret. Recreate only approved catalog entries, overrides and applicable discounts. Record the sandbox-to-live ID mapping. Keep sandbox independently usable and exclude all test records.
- [ ] Check live configuration for stray sandbox references throughout billing. Use the verified Paddle customer ID for Retain's `pwCustomer` when available. Refresh [Paddle's IP ranges](https://developer.paddle.com/api-reference/ip-addresses/get-ip-addresses/) from `https://api.paddle.com/ips` → `data.ipv4_cidrs`. Verify trusted source filtering and signatures together.
- [ ] Open live checkout in an approved pre-release environment and verify prices without completing payment. Report [dashboard](https://vendors.paddle.com/) verification gaps. Confirm account and domain approval before accepting payments. A real test payment and customer deployment each require separate developer approval.
