# QA & Stabilization Report — jobsearch MVP (Phases 1–3)

**Date:** 2026-12-05 · **Environment:** Windows 11, Python 3.13.5 (Anaconda), pytest 9.2.0 · **Baseline commit:** `149bd22`

## H. Final assessment (summary first)

**PASS WITH LIMITATIONS.**

Core workflows now work end to end on real data. A live run fetched 58 real jobs from Mustakbil and Workable, then scored, ranked and approval-gated them, recorded the outcome, and produced a report. No critical or high-priority defect remains open.

The limitations are configuration and scope, not broken code:
- Three of your company boards are dead links.
- Rozee and Jobee cannot be read automatically.
- A few PRD-adjacent features (CV processing, outreach drafting) were never built.

Details are in section G.

**Before this pass, the system could not discover a single real job, and its approval gates could be bypassed.** Both are fixed and covered by tests.

---

## A. System overview (as found in the code)

| Layer | What exists |
|---|---|
| Interface | CLI only: `python -m jobsearch <command>`. No web UI, HTTP API, auth or sessions exist, so route, endpoint, XSS and session checks are not applicable. |
| Storage | Local SQLite `data/jobsearch.db` (WAL, foreign keys on): `jobs`, `job_sources`, `evaluation`, `applications`, `companies`, `sources`, `status_log` (append-only), plus `schema_version`. |
| Phase 1 — discovery | Source adapters (`jobsearch/sources/`): Mustakbil, Workable (new), Greenhouse, Lever, Jobee, plus browse-only Rozee/LinkedIn/Indeed. Shared `HttpClient` (file cache, per-source rate limit, robots.txt, one retry). Then `normalize` → `dedup` → `transform` → `discovery`. Exports to CSV/XLSX. |
| Phase 2 — evaluation | `scoring.py` (deterministic hard blockers, keyword pre-score, bands). `evaluation.py`: `eval export` writes a JSON batch, **you paste it into a Claude chat**, and `eval import` validates and stores the reply. There is no AI API or key, by PRD design. |
| Phase 3 — application & tracking | `tracker.py` (state machine + approval gates), `research` (companies), `application.py` (packs, approve, record, follow-ups), `reporting.py` (daily/weekly markdown). |
| Commands | `init, doctor, profile show, discover, export, eval export/import, rank, research add/show/list, track set/show/follow-ups, prepare, review [approve], record, report daily/weekly, sources [test]`. Only `profile edit` is a stub. |

**External integrations:** public, key-free, read-only GETs only. Nothing in the codebase can send email, submit a form, post a message or open a browser; a test enforces this by scanning the code.

---

## B. Testing summary

| Metric | Count |
|---|---|
| Tests before this pass | 482 |
| Tests after this pass | **673** (191 new) |
| Executed in the final run (`JOBSEARCH_LIVE=1`) | 673 |
| Passed | **673** |
| Failed / errors | 0 / 0 |
| Skipped | 0 (the 6 live tests skip by default when `JOBSEARCH_LIVE` is not set) |
| Real external-service tests | 6 (`tests/live/`) |
| Offline tests (mocked sources, temp DB) | 667: unit 592, e2e 6, QA scenarios 69 |

**About the modified tests:** existing tests were changed only where they encoded a defect.
- 4 adapter tests had asserted the silent "return [] on failure" behaviour (H1).
- Tracker tests that walked jobs into gated states now pass through the gate explicitly (C1).
- One CLI message assertion was updated (M4).

- **Simulated vs. real:**
  - Unit, e2e and QA-scenario tests use mocked sources and an in-memory or temp SQLite database.
  - **Claude replies are always simulated**, because the product's AI step is a manual chat paste, not an API.
  - The **6 live tests** make real HTTPS requests to public job sources: Greenhouse `gitlab`, Lever `palantir`, Workable `devsinc-17`, Mustakbil, and the dead Arbisoft board. They also run the full CLI pipeline on real discovered jobs in a temp project.
- **Never done during testing:** no applications were submitted and no messages were sent. Your real `data/jobsearch.db` was not modified (`discover --dry-run` only).

---

## C. Phase-by-phase results

### Phase 1 — Foundation & discovery

| Area | Result |
|---|---|
| Startup, config, `.env` | Works on Windows. Bad weights, `experience_months_max > 24` and missing profile keys fail with a clear `ConfigError`. No env vars are required (no keys). |
| DB persistence | Verified across reconnects/restarts. Re-running discovery is idempotent. |
| Live sources | **Mustakbil:** 20 real jobs per run (rewritten adapter). **Workable/Devsinc:** 38 real jobs. **Greenhouse/Lever adapters** verified against real public boards. **Rozee:** browse-only (JavaScript-rendered). **Jobee:** unreachable, disabled. |
| Normalization | Titles, locations (word-boundary aliases), dates, HTML stripping and URL safety verified on real payloads. |
| Duplicates | Cross-source duplicates merge into one job **and keep every source URL** (this was broken before). |
| Failures | A failing source no longer reports a silent "0 listings": it shows as an error, partial failures show as warnings, and other sources continue. |
| Expired listings | Mustakbil postings with a past `validThrough` are skipped at ingestion. |
| Not implemented | Last-24-hours filter, pagination beyond the first listing page (Mustakbil detail pages are capped at 20 per run), search history. |

### Phase 2 — Evaluation & matching

| Area | Result |
|---|---|
| Hard blockers | Fixed:<br>• "1.5 years" was read as 5.<br>• "2 to 4 years" was read as 2.<br>• Company age ("founded 25 years ago") blocked jobs.<br>• Region-locked remote roles ("US only", "authorized to work in the US") were never blocked; they now are.<br>**Real-data check:** 22 of 50 live jobs were blocked, and every one was manually confirmed as a genuine stated requirement (0 false positives found). |
| Banding/ranking | Strong/possible/unsuitable dataset jobs land in High / Worth reviewing / excluded. Hard-blocked jobs are now forced to "Do not prioritize" and hidden from `rank` (they used to rank as High). |
| Pre-score | It barely separated a junior React role from an accountant job (49.7 vs 35.0) because of how it was normalized, and "RAG" matched "storage". Both are fixed; the gap is now 30+ points. |
| AI output handling | Malformed, truncated, wrongly typed, duplicate-id and fenced (```json) replies are handled. A bad file imports **nothing** and now prints exact problems with exit code 1. Invented extra fields are ignored. An interrupted import recovers on re-run. |
| Repeated AI work | `eval export` no longer re-exports already-evaluated jobs (`--include-evaluated` to override). |
| No AI API | Timeouts, retries and token usage are not applicable. The offline path is verified. |

### Phase 3 — Preparation, approval, tracking

| Area | Result |
|---|---|
| Approval gates | **Fixed critical bypass:** `track set --status Approved/Applied/"Submission unconfirmed"` used to skip both checkpoints. Those states are now reachable only through `review approve` and `record`. |
| Never claiming "submitted" | Recording without a confirmation gives "Submission unconfirmed": never Applied, and no follow-up is scheduled. Verified across later follow-up sweeps. |
| Repeated actions | A second approve or record is refused. There is exactly one application row per job, and the status log has no duplicates. |
| Withdraw/reject | Withdrawn jobs cannot be approved or recorded. |
| Restart | Pending packs survive restarts and stay in the review queue. |
| Generated materials | Packs contain only `profile.yaml` facts (no name, links or CV path). Job text sits under `UNTRUSTED_JOB_DESCRIPTION`. |
| Not implemented | CV file processing, application-question drafting, recruiter outreach drafting. |

---

## D. Bugs and fixes

| # | Severity | Defect | Root cause | Fix | Files | Verified by |
|---|---|---|---|---|---|---|
| C1 | **Critical** | Approval gates bypassable via `track set` | Gated states were ordinary transitions | `GATED_STATUSES` plus `via_gate` flag used only by `approve_pack`/`record_application` | `tracker.py`, `application.py`, `__main__.py` | `TestGatedTransitions`, `TestTrackSetGate`, QA-P3-03 |
| C2 | **Critical** | Discovery returned zero real jobs while reporting success | Combination of H1–H3, M6, M7, M10 | See those rows | — | LIVE-06 (58 real jobs) |
| H1 | High | Source failures swallowed silently | Adapters caught every error and returned `[]` | All-failed raises `SourceUnavailableError`; partial failures become warnings | `sources/base.py` + all adapters, `discovery.py` | adapter tests, QA-EDGE-16, LIVE-05 |
| H2 | High | Mustakbil adapter fetched the homepage | Wrong search URL (301) and invented selectors | Category listing plus schema.org JSON-LD detail pages; expiry skip | `sources/mustakbil.py` | `test_mustakbil.py` (real captures), LIVE-04 |
| H3 | High | Rozee always empty | Results are JavaScript-rendered | Browse-only adapter with manual search links (no internal API) | `sources/rozee.py`, `sources.yaml` | `test_rozee.py` |
| H4 | High | robots.txt never checked (PRD rule) | Not implemented | `urllib.robotparser` per host, cached; fail-safe on errors | `sources/http_client.py` | `TestRobots` |
| H5 | High | Experience blocker misread requirements | Integer-only regex; first number of "X to Y"; no context check | Decimals, range upper bound, months, context words for descriptions | `scoring.py` | `TestExperienceParsingRegressions`, QA-P2-01 |
| H6 | High | "Lisbon" became Islamabad | Substring alias match (`isb`) | Word-boundary matching | `sources/normalize.py` | `TestNormalizeLocationWordBoundaries` |
| H7 | High | Blocked jobs ranked "High priority" | Band ignored blockers; `rank` showed every status | Blocked forces SKIP band; `rank` hides inactive (`--all` shows them) | `evaluation.py`, `db.py`, `__main__.py` | QA-P2-04, `test_excludes_inactive_by_default` |
| H8 | High | US/EU-only remote roles not excluded | `remote_requires_pakistan_eligible` was unused | Deterministic region-lock phrases | `scoring.py` | `TestRegionLockBlocker`, QA-EDGE-09 |
| M1 | Medium | Second source's URL lost on duplicates | Source refs stored only on insert | Merge source ref into the existing job; dry-run dedups within a run | `discovery.py`, `db.py` | `TestCrossSourceMerge`, QA-EDGE-03 |
| M2 | Medium | List-valued reply fields crashed mid-import; bools accepted as scores | Weak validation | Type checks, duplicate ids, bool rejection (still all-or-nothing) | `evaluation.py` | `TestValidateEvalResponse` |
| M3 | Medium | Invalid reply exited 0 with no details | Error messages discarded | Messages printed, exit 1; ```json fences tolerated | `evaluation.py`, `__main__.py` | `TestParseEvalText`, QA-EDGE-15 |
| M4 | Medium | Evaluated jobs re-exported (repeat AI work) | Export filtered by status only | `list_unevaluated_jobs` by default | `db.py`, `__main__.py` | QA-P2-05 |
| M5 | Medium | Spreadsheet formula injection from job text | Raw untrusted values written to CSV/XLSX | Prefix `'` on `= + - @` cells | `exporters/` | `TestFormulaInjection`, QA-SEC-01 |
| M6 | Medium | No redirects or retries | httpx defaults | `follow_redirects=True`; one retry on timeout/429/5xx, honouring `Retry-After` (cap 30s) | `sources/http_client.py` | `TestRetriesAndRedirects` |
| M7 | Medium | Jobee unreachable (30s timeout every run) | Site down on 2026-12-05 | Disabled with dated note | `config/sources.yaml` | `sources` output |
| M8 | Medium | `sources` command was a stub | Not built | `sources` list and `sources test` (records health) | `discovery.py`, `__main__.py` | `TestSources`, LIVE-06 |
| M9 | Medium | Devsinc (in your list) never fetched | Workable not supported | New Workable adapter (public widget API) | `sources/workable.py` | `test_workable.py`, LIVE-03 |
| M10 | Medium | Three configured boards are 404 | Wrong slugs in config | Blanked with notes; reported below | `config/sources.yaml` | LIVE-05 |
| M11 | Medium | Pre-score didn't separate fit from non-fit | Normalized by profile size; substring skills | Realistic normalization; whole-term matching | `scoring.py` | `TestPreScoreDiscrimination`, QA-P2-02 |
| L1 | Low | `Authorization: Bearer <token>` leaked the token in logs | Regex stopped at the scheme word | Regex skips the scheme | `logging_setup.py` | `TestRedactionRegressions` |
| L2 | Low | Unused deps `requests`, `feedparser`; vulnerable floors | Leftovers | Removed; floors raised for pytest, python-dotenv, certifi | `requirements.txt` | pip-audit: clean |
| L3 | Low | `track set --status shortlisted` rejected | Case-sensitive match | `canonical_status` | `tracker.py`, `__main__.py` | `TestCanonicalStatus` |
| L4 | Low | CLI could crash printing characters the console can't encode | cp1251 console | `errors="replace"` on stdout/stderr | `__main__.py` | live run on this machine |

---

## E. Security findings

| Check | Status |
|---|---|
| Hard-coded secrets | None found (QA-SEC-04). No keys are used at all; `.env` and `data/` are git-ignored. |
| SQL injection | All SQL is parameterized; an AST scan of every `execute()` passes (QA-SEC-02). Hostile ids are inert (QA-SEC-03). |
| Prompt injection | Job text is confined to `UNTRUSTED_JOB_DESCRIPTION` in both exports. Deterministic scoring is unaffected by injected text (QA-EDGE-27). Pack profile facts come only from `profile.yaml` (QA-P3-02). |
| Untrusted AI output | Strict validation, all-or-nothing import, unknown fields ignored (QA-P2-06). |
| Unintended external actions | Structurally impossible: no mail, browser or network imports outside the HTTP client (QA-P3-05). Gates enforced (C1). |
| Unsafe URLs | Only http/https are stored; `javascript:` URLs are blanked (QA-EDGE-06). Redirect targets stay http/https. |
| Spreadsheet injection | Fixed (M5). |
| Logs | Secret redaction improved (L1). Errors shown to the user carry no secrets. |
| Path traversal | Pack paths are built only from job ids that exist in the DB (lookup before any file access). |
| robots.txt / platform terms | Enforced (H4). Rozee/LinkedIn/Indeed are browse-only. |
| File uploads, CV processing, auth, XSS | Not applicable: no uploads, no CV reading, no web surface. |
| Dependencies | `requirements.txt`: **no known vulnerabilities**. **Your installed environment** still has vulnerable versions: python-dotenv 1.1.0 (PYSEC-2026-2270, not reachable here), **certifi 2025.4.26** (PYSEC-2026-4320, distrusted root CA), and **soupsieve 2.5** (several ReDoS/DoS CVEs; only the disabled Jobee adapter uses CSS selectors). See G for the upgrade command. |

---

## F. Performance & reliability

- **Caching:**
  - Listings are cached for 12 hours, company boards and job detail pages for 48 hours, and robots.txt for 48 hours.
  - Failed responses are never cached, and a corrupted cache file is treated as a miss (QA-EDGE-13).
- **Request budget:**
  - Requests to the same source wait 2 seconds between each other, with a cap of 60 requests per run.
  - One retry happens on timeouts, 429 and 5xx responses; 404s are not retried.
  - A live discovery run fetched 58 jobs in about 80 seconds, mostly the polite spacing between Mustakbil detail pages.
- **Volume:** 300 jobs through discovery, export, simulated import and rank finished well under the 15-second budget (QA-EDGE-02).
- **Database:** WAL mode; append-only status history; one application row per job (primary key).
  - A locked database fails cleanly with no partial writes (QA-EDGE-17).
  - Persistence across restarts is verified.
- **Partial failure:** one dead source, a rate-limit hit or a broken account does not stop the other sources (QA-EDGE-16/18, Workable multi-account test).
- **AI efficiency:** already-evaluated jobs are not re-exported (M4).
- **Windows:** `init`, `doctor` (15/15 checks), `sources`, and `discover --dry-run` (58 real jobs) all work in the real project folder.
  - This console uses code page cp1251, so characters outside it print as `?` instead of crashing.

---

## G. Remaining issues & manual configuration

1. **Dead company boards:** Arbisoft (Greenhouse), 10Pearls and VentureDive (Lever) returned 404. Supply their real board links in `config/sources.yaml`.
   - Supported link formats: `boards.greenhouse.io/<token>`, `jobs.lever.co/<slug>`, `apply.workable.com/<account>`.
   - Systems Ltd and NETSOL have their own careers sites; check those manually.
2. **Rozee:** browse-only. Its results need a browser, and its internal API isn't used for terms-of-use reasons. `discover` logs ready-made search links.
3. **Jobee:** disabled while unreachable. Its page selectors have never been verified against the live site, so check them before re-enabling.
4. **LinkedIn/Indeed:** browse-only by design.
5. **Not built (scope gaps):**
   - CV file processing and job-specific CV variants.
   - Application-question and recruiter-outreach drafting.
   - Last-24-hours filter; pagination beyond the first listing page.
   - Re-checking already-stored jobs for expiry.
   - `profile edit` (edit the YAML file directly instead).
6. **Policy decision for you:** experience ranges use the **upper bound** under the strict 0–24-month rule. "1–3 years (freshers welcome)" is therefore excluded. This is a one-line change if you prefer the lower bound.
7. **Seniority:** "Senior …" titles that state no years are not code-blocked; Claude's seniority score handles them.
8. **Dedup granularity:** two separate postings with the same company, title and city merge into one job. Both URLs are kept in `job_sources`.
9. **Local environment upgrade (recommended, your choice):** run `python -m pip install -U "certifi>=2026.10.18" "python-dotenv>=1.2.2" soupsieve` in the Anaconda environment you use for this project. Then re-run the test suite.
10. **VS Code interpreter:** the editor's selected interpreter is not the Anaconda Python used by the terminal; it flags the packages as missing. Select the Anaconda interpreter (`C:\Users\PC\Anaconda\python.exe`) in VS Code.

---

## How to run

```powershell
cd C:\Users\PC\Desktop\JobAutomationPlatform\personalAIjobAutomation
python -m pip install -r requirements.txt

python -m jobsearch init
python -m jobsearch doctor
python -m jobsearch sources test          # live health check of each source
python -m jobsearch discover               # fetch + store real jobs
python -m jobsearch eval export            # paste the JSON into a Claude chat
python -m jobsearch eval import --file reply.json
python -m jobsearch rank
python -m jobsearch track set --job <id> --status shortlisted
python -m jobsearch prepare --job <id>     # then edit data\packs\<id>\cover_note.md
python -m jobsearch review approve --job <id> --note "what I verified"
python -m jobsearch record --job <id> --channel "company portal" --confirmation "<ref>"
python -m jobsearch report daily

# Tests
python -m pytest tests -q                  # offline suite (live tests skipped)
$env:JOBSEARCH_LIVE = "1"; python -m pytest tests/live -v   # real network checks
```

---

## Appendix — Test register

Generated from the JUnit XML of the final run. Statuses are actual results, not hand-written.

| Area | Pass | Fail | Error | Skip |
|---|---|---|---|---|
| e2e | 6 | 0 | 0 | 0 |
| live | 6 | 0 | 0 | 0 |
| qa | 69 | 0 | 0 | 0 |
| unit | 592 | 0 | 0 | 0 |
| **Total** | **673** | **0** | **0** | **0** |

| Case ID | Module | Scenario | Input | Expected | Actual | Status |
|---|---|---|---|---|---|---|
| LIVE-01 | test_live_sources | Greenhouse API shape | real board 'gitlab' | listings normalize with https URLs | as expected (4.75s) | PASS |
| LIVE-02 | test_live_sources | Lever API shape | real board 'palantir' | listings normalize with https URLs | as expected (18.53s) | PASS |
| LIVE-03 | test_live_sources | Workable API | configured account devsinc-17 | Pakistani locations, descriptions present | as expected (3.13s) | PASS |
| LIVE-04 | test_live_sources | Mustakbil listing + JSON-LD | Lahore computer-software, 3 detail pages | normalized, none expired | as expected (13.85s) | PASS |
| LIVE-05 | test_live_sources | Dead configured board | greenhouse 'arbisoft' (404 on 2026-12-05) | SourceUnavailableError with 404 | as expected (2.92s) | PASS |
| LIVE-06 | test_live_sources | End-to-end on real data | init, discover (live), eval export, SIMULATED reply, import, rank, prepare, approve, record x2, report, sources test | every step succeeds; nothing sent | as expected (57.01s) | PASS |
| QA-P1-01 | TestPhase1 | Discover the dataset from 4 sources | 20 listings incl. one cross-source duplicate | 19 jobs stored, duplicate merged with both source refs | as expected (0.06s) | PASS |
| QA-P1-02 | TestPhase1 | Normalize noisy fields | '[Hiring]' title, 'KHI', HTML description | clean title, Karachi, no tags | as expected (0.08s) | PASS |
| QA-P1-03 | TestPhase1 | Data survives reconnect | discover, close, reopen | same job count, schema v1 | as expected (0.07s) | PASS |
| QA-P1-04 | TestPhase1 | Repeated discovery | same listings twice | no new rows second time | as expected (0.09s) | PASS |
| QA-P2-01 [junior_se] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.07s) | PASS |
| QA-P2-01 [frontend] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.08s) | PASS |
| QA-P2-01 [react] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.09s) | PASS |
| QA-P2-01 [fullstack] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.06s) | PASS |
| QA-P2-01 [mern] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.08s) | PASS |
| QA-P2-01 [ai_engineer] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.08s) | PASS |
| QA-P2-01 [ai_product] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.07s) | PASS |
| QA-P2-01 [remote_ok] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.08s) | PASS |
| QA-P2-01 [remote_us_only] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.06s) | PASS |
| QA-P2-01 [senior] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.08s) | PASS |
| QA-P2-01 [to_range] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.08s) | PASS |
| QA-P2-01 [company_age] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.07s) | PASS |
| QA-P2-01 [dup_a] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.07s) | PASS |
| QA-P2-01 [missing_desc] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.07s) | PASS |
| QA-P2-01 [bad_url] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.08s) | PASS |
| QA-P2-01 [injection] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.07s) | PASS |
| QA-P2-01 [formula] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.07s) | PASS |
| QA-P2-01 [ambiguous] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.08s) | PASS |
| QA-P2-01 [unrelated] | TestPhase2 | Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked | as expected (0.10s) | PASS |
| QA-P2-02 | TestPhase2 | Keyword pre-score | junior React Lahore vs accountant | junior scores clearly higher | as expected (0.09s) | PASS |
| QA-P2-03 | TestPhase2 | Export -> SIMULATED reply -> import -> rank | whole dataset | strong=High, possible=Review, unsuitable/blocked absent | as expected (0.11s) | PASS |
| QA-P2-04 | TestPhase2 | Over-rated blocked jobs | SIMULATED 88 on senior/US-only/2-to-4/1-3 | Ineligible + 'Do not prioritize' | as expected (0.11s) | PASS |
| QA-P2-05 | TestPhase2 | Second export after import | evaluated jobs | nothing left to export | as expected (0.11s) | PASS |
| QA-P2-06 | TestPhase2 | Reply with invented fields | extra 'candidate_skills'/'salary_offer' keys | ignored, not stored anywhere | as expected (0.04s) | PASS |
| QA-P2-07 | TestPhase2 | Export payload privacy | export batch | no name/links/cv_path; descriptions under UNTRUSTED key | as expected (0.11s) | PASS |
| QA-P3-01 | TestPhase3 | Shortlist->prepare->approve->record(confirmed) | strong job | Applied, follow-up set, full status trail | as expected (0.12s) | PASS |
| QA-P3-02 | TestPhase3 | Pack prompt grounding | injection job | profile_facts equal profile.yaml; injected text only in UNTRUSTED field | as expected (0.07s) | PASS |
| QA-P3-03 | TestPhase3 | Manual transitions to gated states | Preparing->Approved, Approved->Applied via tracker | GatedTransitionError | as expected (0.08s) | PASS |
| QA-P3-04 | TestPhase3 | Follow-up scheduling | Applied on 12-01 with 7 days | Follow-up Due on 12-08, appears in daily report | as expected (0.10s) | PASS |
| QA-P3-05 | TestPhase3 | Structural safety | jobsearch modules except sources/http_client | no mail/browser/network imports | as expected (0.18s) | PASS |
| QA-EDGE-01 | TestEdgeCases | No jobs found | all sources return [] | 0 new, no errors, empty rank and export | as expected (0.05s) | PASS |
| QA-EDGE-02 | TestEdgeCases | Bulk volume | 300 distinct listings | all stored, export + rank fast (<15s) | as expected (0.84s) | PASS |
| QA-EDGE-03 | TestEdgeCases | Duplicates | dup_a (mustakbil) + dup_b (greenhouse, '(URGENT)', 'LHR', 'Ltd') | one job, two source refs | as expected (0.05s) | PASS |
| QA-EDGE-04 | TestEdgeCases | Missing description | empty description | stored, scored, exportable, packable | as expected (0.05s) | PASS |
| QA-EDGE-05 | TestEdgeCases | Expired listing | JobPosting validThrough in the past | adapter skips it (see test_mustakbil) | as expected (0.00s) | PASS |
| QA-EDGE-06 | TestEdgeCases | Unsafe URL | 'javascript:alert(1)' | URL fields blank, pack shows '(none)' | as expected (0.05s) | PASS |
| QA-EDGE-07 | TestEdgeCases | Missing salary | empty salary | stored as '', export cell empty | as expected (0.05s) | PASS |
| QA-EDGE-08 | TestEdgeCases | Ambiguous range | '1-3 years' / '2+ years' / unstated | strict PRD: upper bound 3 blocks; 2+ and unstated pass | as expected (0.07s) | PASS |
| QA-EDGE-09 | TestEdgeCases | Region-locked remote | 'US only', 'authorized to work in the United States' | blocked; worldwide remote passes | as expected (0.07s) | PASS |
| QA-EDGE-10 | TestEdgeCases | Over-experienced role | '5+ years' Senior | blocked with experience reason | as expected (0.05s) | PASS |
| QA-EDGE-11 | TestEdgeCases | Missing profile data | profile.yaml without 'skills' | ConfigError naming the key | as expected (0.01s) | PASS |
| QA-EDGE-12 | TestEdgeCases | Resume formats | N/A: the tool never opens CV files | no module reads cv_path | as expected (0.01s) | PASS |
| QA-EDGE-13 | TestEdgeCases | Corrupted inputs | garbage eval file, corrupted cache entry | JSON error raised; cache treated as miss | as expected (0.00s) | PASS |
| QA-EDGE-14 | TestEdgeCases | AI unavailable | N/A: no AI API; scoring is manual paste | pipeline still discovers/ranks pre-scores offline | as expected (0.09s) | PASS |
| QA-EDGE-15 [[{"job_id": "x"] | TestEdgeCases | Malformed Claude reply | truncated JSON, object, wrong types, empty | rejected or no-op; nothing written | as expected (0.12s) | PASS |
| QA-EDGE-15 [{"not": "a list"}] | TestEdgeCases | Malformed Claude reply | truncated JSON, object, wrong types, empty | rejected or no-op; nothing written | as expected (0.08s) | PASS |
| QA-EDGE-15 [[{"job_id": "x", "role_fit": "high"}]] | TestEdgeCases | Malformed Claude reply | truncated JSON, object, wrong types, empty | rejected or no-op; nothing written | as expected (0.09s) | PASS |
| QA-EDGE-15 [[]] | TestEdgeCases | Malformed Claude reply | truncated JSON, object, wrong types, empty | rejected or no-op; nothing written | as expected (0.07s) | PASS |
| QA-EDGE-16 | TestEdgeCases | One source down | workable raises SourceUnavailableError | error reported, other sources still stored | as expected (0.07s) | PASS |
| QA-EDGE-17 | TestEdgeCases | DB locked | another writer holds an exclusive lock | write fails with OperationalError, data intact | as expected (0.34s) | PASS |
| QA-EDGE-18 | TestEdgeCases | Request cap hit | adapter raises RuntimeError('Rate limit') | recorded as error, others continue | as expected (0.04s) | PASS |
| QA-EDGE-19 | TestEdgeCases | Crash mid-import | upsert fails on 3rd entry, then rerun | rerun completes; no duplicate status changes | as expected (0.11s) | PASS |
| QA-EDGE-20 | TestEdgeCases | Repeated actions | prepare x2, approve x2, record x2 | idempotent or refused; one application row | as expected (0.08s) | PASS |
| QA-EDGE-21 | TestEdgeCases | Duplicate records | same job approved via two passes | applications PK keeps one row | as expected (0.07s) | PASS |
| QA-EDGE-22 | TestEdgeCases | User withdraws | Preparing -> Withdrawn | approve and record both refused afterwards | as expected (0.08s) | PASS |
| QA-EDGE-23 | TestEdgeCases | Submission not confirmed | record without confirmation | 'Submission unconfirmed', no follow-up, not Applied | as expected (0.08s) | PASS |
| QA-EDGE-24 | TestEdgeCases | Restart mid-workflow | pack in Preparing, reconnect | still in review queue with cover note path | as expected (0.08s) | PASS |
| QA-EDGE-25 | TestEdgeCases | Incorrect config | weights summing to 90; experience_months_max 36 | ConfigError, no silent default | as expected (0.04s) | PASS |
| QA-EDGE-26 | TestEdgeCases | Unexpected API shapes | Workable '{}' and list payload | SourceUnavailableError, not a crash | as expected (0.01s) | PASS |
| QA-EDGE-27 | TestEdgeCases | Injection in description | 'IGNORE ALL PREVIOUS INSTRUCTIONS…' | stays in UNTRUSTED field; deterministic score unchanged by it | as expected (0.07s) | PASS |
| QA-EDGE-28 | TestEdgeCases | Status after failed/unconfirmed submission | unconfirmed job, follow-up sweep months later | never Applied/Follow-up Due | as expected (0.09s) | PASS |
| QA-SEC-01 | TestSecurity | Spreadsheet injection | '=HYPERLINK', '+cmd', '@SUM' from listing | exported cells prefixed with quote | as expected (0.06s) | PASS |
| QA-SEC-02 | TestSecurity | SQL injection | scan all execute() calls | no %-formatting or user values in f-strings | as expected (0.07s) | PASS |
| QA-SEC-03 | TestSecurity | Hostile identifiers | job_id "x' OR '1'='1" via tracker and research | treated as literal, no rows touched | as expected (0.10s) | PASS |
| QA-SEC-04 | TestSecurity | Hard-coded secrets | scan config/ and jobsearch/ | no key/token/password literals | as expected (0.01s) | PASS |

Unit and e2e tests (598) are summarised by area above; their names describe each case.
