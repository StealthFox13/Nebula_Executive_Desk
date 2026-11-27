# Verification report

Bladed Bolt Local 1.0.0, data schema 2. Date 2026-11-26, America/Chicago. Source baseline and SHA-256 values are in ATTRIBUTION.md.

Evidence environment: Windows 10 22H2 build 19045, Python 3.15.2, SQLite 3.53.4, Chrome, Ollama 0.40.18. Installed tags observed: qwen2.5:3b and qwen3:4b. A synthetic qwen2.5:3b prompt returned BOLT in the browser, with streamed progress and a persisted conversation. The exact install conditions, Ollama weight location and GPU benchmark were outside this release check.

The status column applies to evidence actually exercised. Where a case has both completed and pending subchecks, each is identified. No live Tasks mutation took place.

| ID | Status | Evidence and remaining acceptance |
| --- | --- | --- |
| AT01 | passed | Run start-nebula.cmd with synthetic local data and a config pointed at an unused Ollama port. Health and local note persistence work. Static files are bundled and contain no CDN dependencies. |
| AT02 | passed | Command Prompt launch in a Windows path containing spaces and é, alternate data directory, unavailable drive refusal, and localhost health. Double-click via Explorer and operation on the final runtime path were not_run. |
| AT03 | passed | test_at03_project_identity plus Chrome creation. Classification, order, archive/restore and aliases kept with the same ID after reopening. |
| AT04 | passed | Chrome drawer expand, close, navigation, and draft recovery. Python source test denied cross-project references. Request construction passes user-selected context only and exposes no tool call interface. |
| AT05 | passed | Chrome real Ollama prompt and the opt-in model test for qwen2.5:3b. Fake local transport verified cancellation, load error, empty/thinking-only result and output-limit behavior. Network isolation is at the app's loopback transport; OS network was not disabled. A real server timeout and full qwen3:4b failure analysis were not_run. |
| AT06 | passed | Synthetic text/Markdown bytes, hash and retrieval, duplicate and changed revision, wrong type/path, encoding and byte-size rejection. |
| AT07 | passed | Same task ID across two account labels and two list IDs yields four records. Explicit Unranked and Blocked override imported priority. A missing date remains empty. |
| AT08 | passed | CSV and TSV A:M tests preserve K, L and M on eligible commands, leave processing cells blank, quote formula-leading notes and read legacy A:J. Exporting disallowed destructive actions or incompatible fields is refused. Actual Bridge Sheet/Apps Script submission was not_run. |
| AT09 | passed | Synthetic create/update/skip/reject, stale target conflict, partial batch outcomes, idempotent replay and receipt. Live ambiguous external outcomes were not_run because submission is excluded. |
| AT10 | passed | Clock transitions, direct clock-out on break, operation replay, concurrent start conflict, restart-safe break state, stale edit, extra deduction, midnight/DST boundary arithmetic and exact $45/hour. Chrome observed a break surviving reload. |
| AT11 | passed | Managed hosted clock import preserves 100 already-net minutes of 120 gross and 20 away. Archive path preserves unresolved legacy values. Actual owner clock export was not_run. |
| AT12 | passed | Fixture preserved topic, linked note, book and pages, paper stage and broken-link reporting without auto-completing paper. Chrome rendered all 85 guide-session controls. Core printable HTML generation is included. Actual Navigator browser backup was not_run. |
| AT13 | passed | Existing HTML allowed; relative traversal and missing file refused; resolved entry must stay under the configured root. Live browser launch using the owner's actual Navigator and a Windows junction fixture were not_run. |
| AT14 | not_run | Real live OAuth and Google reads need an owner Desktop client and account consent. Mock transport passed pagination, shared-drive folder scope, Docs export, persisted checkpoint, offline/stale cache and removed access. Retry/backoff, authorization recovery and refresh locking are implemented. Real provider throttling, sleep/resume and revoke behavior remain to be exercised. |
| AT15 | passed | Reference URL revision and history, absent active policy on new DB, explicit admission requirement, source review-candidate status retained, donor owner identity preserved in copy fixture. |
| AT16 | passed | Database local receipt with provider not_submitted, latest receipt on overview, separate queryable history, status read from actual connector/config state. |
| AT17 | passed | HTTP tests cover Host, exact Origin, token, JSON body handling, and static traversal refusal. Browser templates escape record content. Backup fixture confirms desktop client secret omitted. Larger-body rejection and OAuth credential access use the documented code paths. |
| AT18 | passed | SQLite backup, restore to new path, refusal of existing destination, count/digest/integrity check, schema-1 upgrade on a copy, untouched old database and synthetic donor-copy identity verification. Independent-device owner restore and actual old-release launch were not_run. |
| AT19 | passed | Chrome desktop equal-width clock / actions, 390 px mobile stacked layout, keyboard navigation, visible labels and tab/drawer controls. The stylesheet includes a reduced-motion rule. Full assistive-technology audit was not_run. |
| AT20 | passed | Exact distribution ZIP checked and extracted into a new folder. File manifest verified, launcher started from that extracted root, and the extracted Python suite ran. See the outer SHA-256 for the distributed archive. |

## Reproduction

Extract to a new writable folder. From the extracted root:

~~~powershell
py -3 verify_release.py
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:BB_TEST_OLLAMA = "qwen2.5:3b"
py -3 -m unittest discover -s tests -v
.\diagnose-nebula.cmd
.\start-nebula.cmd --data-root ".\QA data" --port 0 --no-browser
~~~

The automated suite has 18 tests, one of which is the opt-in real Ollama test. With an installed Playwright and Chromium/Edge, tests/browser_smoke.cjs is an optional independent reproduction runner. The prepared runner could not spawn its child process inside the Windows tool sandbox. Actual browser acceptance used interactive Chrome against the app's loopback test server.

## Owner acceptance that remains

Live Google consent and real account cache refresh, actual hosted/donor/Navigator owner inputs into a reviewed copy, physical network-disabled inference if required, Explorer double-click and independent-device restore. No owner runtime data, credential, AI model or weights are included. Google Tasks and the source releases were left in place.
