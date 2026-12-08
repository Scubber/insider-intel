# HANDOFF — current state for the next session / IDE / LLM

**Read this to pick up where the last session left off.** It is the live
operational state; [`../CLAUDE.md`](../CLAUDE.md) is the architecture/operating
manual, [`hosting.md`](hosting.md) the production detail, and the merged PRs
(linked below) are the diff-level changelog.

**Last updated:** 2026-12-08 · **Repo:** `Scubber/insider-intel` · **Prod:**
API on Cloud Run (`insider-intel-api`, 4Gi), UI on GitHub Pages
(`intel.thederpweb.com`), corpus in GCS, corpus refresh on the **DGX Spark**
(once daily 08:00Z since 2026-08-20; Cloud Scheduler paused as rollback).
**Rollback checkpoints:** `checkpoint/v1.2-pre-india-2026-08-22` (main as
deployed immediately before the IndiaCourts lane + jurisdiction plumbing +
spend-gate tune landed — restore from here to unwind all of #247; note the
corpus itself rolls forward regardless: enrichment history is append-only
and the lane was still dark, so code rollback is the whole rollback) ·
`checkpoint/v1.1-design-2026-08-10` (the working design before the next UI
redesign — restore `web/**` from here if the redesign goes sideways) ·
`checkpoint/v1.0-parked` (pre-August prod).

---

## Live production state

| Area | State |
|---|---|
| **Refresh tenant** | **DGX Spark ("sparky") since 2026-08-16** — cron `0 8 * * *` UTC (once daily since 2026-08-20) runs `scripts/spark_refresh.sh` (borrow enrichment model → **GCS** pull → pipeline → push → `/reload` → restore chat stack — it does NOT `git pull`; the box builds whatever is checked out, so deploys to sparky are a manual `git pull`), log `~/insider-intel/logs/spark_refresh.log`. Cloud Scheduler `corpus-refresh-schedule` **paused**, kept as rollback (`crontab -r` on sparky, resume scheduler, optionally execute `corpus-refresh` once). Operating state: `docs/dgx-spark.md` §4. |
| **Corpus** | **~7,480 rows**, **~2,130 enriched**, **~714 verdict-true insider cases** (2026-08-22; live counts on the EVIDENCE page — this row is a snapshot, the site recomputes). Writes land once daily ~08:00Z on `processed/articles.jsonl`. A **v3 re-enrichment sweep** of all visible (verdict-true) cases ran 2026-08-22; the nightly reenrich lane (60 filings/run) converges the remainder. The 2026-08-22 gate replay (pre-v3-sweep) measured 7,283 filings-channel rows / 896 adjudicated-insider filings — thread #10's FN denominator. **Incident 2026-08-23 RESOLVED (thread #14):** ~51 rows' enrichment projections were gutted overnight and restored at 11:52Z from the retained post-sweep generation (no articles were ever lost — the "row loss" was duplicate counting in a mid-append snapshot). Post-restore cycle (13:14Z): **7,494 rows / 2,146 enriched / 693 verdict-true**, pushed + reloaded. |
| **Enrichment** | **ON, Spark-local**: the nightly cycle borrows the box for **Nemotron 3 Super 120B-A12B-NVFP4** (model-enrich.yml overlay, EXIT-trap restore of the operator's chat model), chain `SUMMARIZER_LLM_PROVIDER=sparky` only, prompt contract **v3** (docs/schema-freeze-v3.md), `OPENAI_COMPAT_GUIDED_JSON=0` (guided decoding cost 10 points of verdict accuracy in the 2026-08-22 control run) — **$0 LLM spend**. Caps `SUMMARIZER_MAX_ARTICLES_PER_RUN=160`, `RESERVE=60`, reenrich lane 60. Selection is schema-tier-first (#242); since 2026-09-04 the projection also overlays ADDITIVE fields (`actor_employer_sector`, insider's own employer sector; docs/schema-freeze-v4.md) from the newest same-tier generation — never a verdict input. Its backfill lane is a separate CLI/op (thread #15), OFF until the operator runs it. Qwen3.8 is retired; R3 (Qwen3.6-35B) is the parked rollback in the eval lane. Spend gates live (see CLAUDE.md); thread #10's filings gate matters for slot waste, not dollars. |
| **Write/ops auth** | **`ADMIN_API_TOKEN` gate LIVE** on `/reload`, subscription writes, both `ingest_url` endpoints. Secret mapped to service (verify) + job (call); per-secret IAM granted to `api-runtime` and `ingest-job`. UI sends it via Settings → OPERATOR TOKEN (localStorage). Deploy smoke ASSERTS unauthenticated writes 401. |
| **Cold-start UX** | **Static-first boot** (#240, 2026-08-22): `pages.yml` builds `web/data/` as a **true twin of the boot render** (articles/sources/ledger/meta/tooling.json, never committed) daily at 08:40Z; UI paints instantly under a CACHED badge and silently adopts the live API result when it matches (projection-equivalence test guards drift). deploy-pages poll timeout 20min. |
| **Job memory** | **4Gi asserted in `deploy-api.yml`** (2026-08-10): the first `force_reprocess` run was OOM-killed (exit 137) mid full-corpus pass — a forced retag holds the whole corpus + graph at once, unlike incremental runs. |
| **Service memory** | **4Gi asserted in `deploy-api.yml`** (2026-09-05, after `/reload` 503'd twice post-drain; 2Gi since the 2026-07-26 OOM burst-503 outage at legacy 1Gi). Must grow with the corpus. |
| **Secrets** | Six mappings **re-asserted with `--update-secrets` on every deploy** (self-healing). **NEVER run manual `--set-secrets`** — it replaces the whole set (caused the 2-day July outage). Audit with `corpus-status`. |
| **ITM** | **v2.11.0** (562 techniques; picked up with the description-clamp fix, 2026-08-08). `itm-refresh.yml` re-pulls weekly and opens a PR when upstream changed (merge = approval; crosswalk guard test catches renumberings — DT067→DT152 already handled). Technique descriptions now clamp at 900 chars on sentence boundaries (was 320, mid-word). |
| **Analytics** | **DIY, daily** (`traffic-report.yml`, 13:00 UTC): forensic per-request CSV with DB-IP geolocation + summary report, written ONLY to the private bucket — `gs://…/export/traffic-{report.md,log.csv}` (read via `gcloud storage cat`, or `gsutil cat` on sparky). Public repo ⇒ no run artifacts and a counts-only job log since 2026-09-02; the 29 GitHub-hosted artifacts migrate to `export/traffic-history/` in the bucket post-freeze, then get deleted from GitHub (thread #16d). ~13 visits/day; `/evidence/ledger` loads on nearly every visit; scanner probes (`/.env` etc.) all 404/gated. **Emailed digest (2026-10-01, `traffic-digest.yml`)**: weekly (Mon 14:00Z) + monthly (1st 14:30Z) analysis mailed to the operator over SMTP — period vs prior, visitors by country / network type / surface, security section — with the recipient and SMTP login ONLY in the `TRAFFIC_DIGEST_TO` / `TRAFFIC_DIGEST_SMTP_USER` / `TRAFFIC_DIGEST_SMTP_PASSWORD` repository secrets (optional `_SMTP_HOST` / `_SMTP_PORT`); the lane is INERT until those three are set (a scheduled run then fails loudly, by design). Also accrues a counts-only per-day `export/traffic-history.json` (fresh log days overwrite; no IPs/UAs), which is the (4) history step of thread #16d landing as counts rather than per-request CSVs. Copies: `export/traffic-digest-{weekly,monthly}.{md,json}`. Contracts: `tests/test_traffic_digest.py` (public-log lines are counts-only; no address in any lane file). **Visiting organisations (2026-12-08)**: the digest now carries a VISITING ORGANISATIONS section — reverse DNS + RDAP per human visitor address (`scripts/visitor_orgs.py`, cache `export/visitor-org-cache.json`, cap 400 new lookups per run, never-seen addresses first), sorted into organisation / corporate proxy / ISP / hosting / unresolved; `visitor-orgs-backfill.yml` runs the same over every surviving per-request log and emails one report. The August–September GitHub `traffic` artifacts no longer exist, so backfill reaches only the rolling 7-day CSV, any `export/traffic-history/` copies, and the 30-day log window. Contracts: `tests/test_visitor_orgs.py`. The first backfill email (2026-12-08) arrived as dense bullet lines and was unreadable; PR #313 made the report tables (summary, named organisations by visits, proxy services, legend) and taught `scripts/markdown_mail.py` to render pipe tables as HTML. |
| **OSS Scanner (security audit)** | **READY TO ENROL, not yet enrolled (2026-10-09)**: `.oss-scanner/` carries the audit Dockerfile, threat model, synthetic seed corpus and a draft `project.yaml` for [anthropics/oss-scanner](https://github.com/anthropics/oss-scanner) (Anthropic builds the repo in an isolated VM, audits it offline with Claude Code, emails findings + proposed patches to the contact; reports are model-generated and never published). Enrolment is a PR over THERE adding `projects/insider-intel/project.yaml` with a real `primary_contact` (public once merged — a security alias, never the operator's address, which never enters this repo). Gates here: `tests/test_oss_scanner.py` + ci.yml `oss-scanner-image` (builds the image, runs the suite / API / browser smoke with `--network none`). Thread #18. |
| **Research briefings (emailed)** | **LIVE 2026-10-01**: a monthly Claude Routine ("insider-intel research briefing", 3rd of the month 14:46Z, fresh session) follows `docs/research/routine-prompt.md`: takes the first `queued` topic in `docs/research/topics.md` (14 authored topics), dispatches the new `research-pack.yml` workflow for the corpus material (printed to the job log between markers — public product only), adds outside sources, writes an 800–1,400-word briefing in house voice, pushes it to `research/<slug>` as `docs/research/briefings/<slug>.md` (topic row flipped to `drafted`), dispatches `research-mail.yml` against that branch (SMTP via the `TRAFFIC_DIGEST_*` secrets — the Routine holds no connector grant, by platform limitation), and opens a PR. Routine never merges. Site parking of RESEARCH is unchanged. Change cadence on the Routine; change behaviour in the playbook file; add topics as table rows. |
| **Hunt synthesis** | NEW 2026-08-08: refresh job distills each observed technique’s case material into tool-agnostic detect/prevent hunt patterns (telemetry + process + people) (`data/state/technique_hunts.json`, signature-cached, `HUNT_SYNTH_MAX_PER_RUN=10`, chain = summarizer chain/Haiku). Dossier leads with patterns; entity terms (names/companies/domains) are filtered from all hunt surfaces. Initial sweep fills over ~4 days of refreshes. MODUS OPERANDI slimmed to a forensic case study (2026-08-09): SIEM query/seed surfaces removed from report + export + LLM prompt; hunting guidance cross-links to the dossier patterns. |
| **PACER purchasing** | ARMED (`PACER_PURCHASE_MAX_PER_RUN=5`, $27/quarter cap under the fee waiver). Creds moved into `.env.spark` on sparky at the 2026-08-16 cutover. |
| **CourtListener** | Paid Tier-2 token; delay 5s; history sweep at floor (2015-01-01 reached — sweeps complete each run). **Supreme Court sweep (thread #19, LIVE: merged #307 → deployed 13:08Z + sparky pulled 13:06Z on 2026-11-22; first cycle 2026-11-23 08:00Z):** a second cursor (`courtlistener_history:cursor:scotus`) walks `court=scotus` back to 2000-01-01 in 365-day windows, full rotation per window (~46 search calls ≈ 4 min/run at the 5s delay); ~27 runs to the floor, then a no-op. Disable with `COURTLISTENER_SCOTUS_HISTORY_FLOOR=` (empty) in `.env.spark`. |
| **UI (2026-08-20 → 22 wave)** | Filter **chip bar** (SOURCE + FOCUS, "Attack footprints" = matrix stages) replaced the Refine drawer; Scope/SIG became SETTINGS defaults; the stream's left rail is deleted (EVIDENCE is a page); Refresh button became SETTINGS "Force corpus refresh"; sources-broken panel moved to SETTINGS; TOOLING is one grouped table with an IN COURT FILINGS toggle; plain-language GUIDE panel (#241); posture badges in plain language; vacuous hunt-term chips filtered (#243); a finding's wording restated (#244). EVIDENCE findings are now derived from the ledger at read time and grouped into collapsible sections (2026-08-25); `web/findings.json` is deleted. Same day, a second pass rewrote the section as a **findings memo** (operator: it read like AI slop): a derived `bottom_line` precis, findings numbered F1..Fn, `lead` vs `supporting` card weights, the three shared caveats collapsed into one `findings_caveat` rendered once instead of per card, and a technique now renders spelled out with its ITM code linking to its dossier (server writes a `{technique}` slot, `attach_catalog_titles` fills it). Anti-slop guards in `tests/test_evidence_ledger.py` make each tell mechanically unrepeatable. **2026-08-26:** the EVIDENCE **LIMITATIONS — READ BEFORE CITING** wall was DELETED (operator decision) — a wall of bolded caveats nobody reads is the same defect as a finding that states a caveat. Selection bias and sweep depth survive in the findings caveat; the ITM™ attribution it carried moved to the EVIDENCE basis line, and TOOLING's methodology tooltip no longer cross-references the deleted section. Note for citation: *jurisdiction = the court, never the actor's nationality* is now stated only on ABOUT. A technique the ITM catalog cannot name is stamped `title_missing` and rendered marked, so a bare ITM id can never again read as a technique's name. **2026-08-26 (perf):** EVIDENCE is now **snapshot-first**. Two causes were measured, not guessed: EVIDENCE was missing from `boot()`'s pre-probe dispatch, so it sat behind the ~75s cold-start ladder — and when that ladder threw, the post-probe dispatch never ran, so with the API asleep the page painted **nothing at all** (verified: no finding in 90s). Meanwhile `data/ledger.json` had shipped in the Pages artifact all along and `paintFromSnapshot()` already downloaded it; `fetchLedger()` just never read it. Now: EVIDENCE dispatches before the probe, the GLOBAL view paints from the snapshot with a CACHED stamp, and a single-flight background read swaps to live. Measured cold-start paint **never → 0.3s**. Country tabs stay live-only (a sliced number served from a global snapshot would be a lie), and a `/reload` retires the snapshot for the session. `export_boot_snapshot.py` now calls the `evidence_ledger` **service function** instead of re-deriving, which closed two silent gaps: the corroboration join never ran, and the five `technique_*` maps the API strips were being shipped to every visitor. **Cloud Run still scales to zero** (no `--min-instances`, operator call: $0, stays inside the $10/mo budget) — the cold start is hidden, not removed. **2026-08-28 (research):** first corpus research briefing produced and adversarially verified (danger profiles — artifact https://claude.ai/code/artifact/25f3e5bf-18bc-4cd4-b7cd-ad302908d425); a site RESEARCH section (masthead tab + `web/research/` + publish-by-merge) is PARKED as the follow-on, with that briefing as entry #1. New read-only diagnostics lane **`corpus-emailscan`** (`scripts/email_domain_scan.py`): domain-level tally of email addresses quoted in case documents, context-classified (exfil-destination / counsel-service / mention) with proximity tiebreak; local parts NEVER printed anywhere — single `redact()` choke point, test-pinned (`tests/test_email_domain_scan.py`), per roles-never-individuals. Writes `export/email-domain-scan.{md,json}`; stdlib-only per the bare-runner contract. **2026-08-29 precision pass** after a 4-agent hand review of all 428 keyword-exfil pairs measured 38% counsel leakage: dense address lists (e-service SENT blocks, creditor matrices — ≥3 distinct addresses in one window) now class counsel_service; `_COUNSEL_RE` learned matrix/service-list vocabulary; repeated boilerplate snippets collapse to one evidence entry (×N, tallies untouched); legacy pre-v3 `forensics.hunt_queries` is no longer scanned (machine-generated query text was auto-classed exfil). Provenance meta lines + proof-standard badges (CONFIRMED IN COURT / ALLEGED / REPORTED) carry over from the 2026-08-10 redesign. |
| **UI honesty** | Settings is reader-safe (no TODO / stub ADD / Notifications chrome). Empty board offers **TRY EXAMPLE HUNT**. Default theme **Wire Light** (cnn-lite; was Dossier Sage until 2026-08-11); desktop rail JS breakpoint matches CSS at **1024px**. |

---

## Recent sessions' changes (PRs on `main`)

| PR | What / why |
|---|---|
| #130 | Feedly/td3.dev doc scrub + mobile case-meta wrap fix |
| #131 | `corpus-noninsider` diagnostic (spend-waste audit) |
| #132 | **Spend gates** (filings in-body signal, news technique-hit) + CONTEXT stream filter |
| #133 | `service-logs` diagnostic (Cloud Run API errors + 5xx) |
| #134 | **2Gi memory** (OOM burst-503 outage fix) |
| #135 | CLAUDE.md brought current (gates, EVIDENCE, diagnostics, gotchas) |
| #136 | README rewrite (novel-technique-discovery mission) + **ADMIN_API_TOKEN gate** |
| #137 | **ITM 2.9** (+31 techniques, DT067→DT152) + weekly auto-refresh |
| #138 | Smoke accepts 401 on gated ingest_url probe |
| #139 | **Trickle-mode caps** (park spend-safe) |
| #140 | **Snapshot-first boot** (CACHED→LIVE, web/data via Pages artifact) |
| #141 | deploy-pages 20min timeout |
| #142–#145 | DIY traffic analytics: weekly→**daily**, forensic CSV + GeoIP (+ column fix) |
| #188 | **Spark corpus-tenant mode** (compose + `spark_refresh.sh` + timeout knob). Cutover **DONE 2026-08-16** — see thread #5. |
| #189 | Stamp `forensics.model` from served OpenAI-compat id; `model: auto` (merged; live in the Spark tenant) |
| #190 | `spark_refresh.sh` wrapper hardening (post-incident: flock, cycle bound, `--build`, reload skip when `SPARK_RELOAD_URL` empty) |
| #196–#197 | **octoDNS: thederpweb.com zone live on Cloudflare** (zone reconciled; null MX + SPF `-all` + DMARC reject added; `insider-intel.net` apex/www stay Worker-owned behind a `NameRejectlistFilter`) — see thread #13 |
| #247 | **IndiaCourts lane + jurisdiction plumbing + spend-gate tune** (landed by fast-forward, PR closed-not-merged by GitHub semantics): $0 eCourts lexicon-scan lane (dark), `legal_metadata`/`country` facet, EVIDENCE nation tabs + TACTICS BY REGION, Indian legal postures, export schema v6, `FILINGS_SOURCE_PREFIXES` channel fix, two-part body signal + `STRONG_INSIDER_OFFENSES` ≥3-mention rule — threads #8 and #10 |
| #313 | **Visiting-organisations report as tables** (`scripts/visitor_orgs.py::render_markdown`, pipe-table support in `scripts/markdown_mail.py`): the bullet-line email was unreadable; same privacy posture. |
| #310, #311 | **Visiting organisations in the traffic digest** (`scripts/visitor_orgs.py`, digest `--org-cache`, `visitor-orgs-backfill.yml`, `tests/test_visitor_orgs.py`): reverse DNS + RDAP per visitor address, cached in the bucket; names in email and bucket only. |
| (this PR) | **Emailed research briefings**: `research-pack.yml` + `scripts/research_pack.py` (corpus pull for one topic, to the job log), `research-mail.yml` + `scripts/markdown_mail.py` (SMTP delivery of a briefing file), `docs/research/topics.md` (queue), `docs/research/routine-prompt.md` (playbook), `docs/research/briefings/` (archive), `tests/test_research_pack.py` + `tests/test_research_briefings.py`. The monthly Routine itself lives in the operator's Claude account, not the repo. |
| #300 | **Emailed traffic digest** (`traffic-digest.yml` + `scripts/traffic_digest.py` + `scripts/send_digest_email.py`): weekly/monthly period-vs-prior analysis mailed via SMTP, secrets-only recipient, counts-only bucket history. Needs the three `TRAFFIC_DIGEST_*` secrets set after merge, then a `workflow_dispatch` to prove the mail path. |
| #293 | **Field-backfill drain tooling**: `SUMMARIZER_BACKFILL_QUEUE_FIRST`, already-filled guard, per-row queue persistence, sparky-ops `set-enrich-knobs`. Drain RUN 2026-09-04/05 — thread #16. |

---

## Operational knobs & where they live

- **Models / caps / pacing / PACER cap / memory / secret mappings** →
  `.github/workflows/deploy-api.yml`. **GitOps: edit + merge**, never gcloud.
  Every deploy re-stamps job env (`--update-env-vars`, merge semantics) and
  re-asserts all six secret mappings (`--update-secrets`).
- **Secret VALUES** → Secret Manager only (operator-manual, one-time; plus
  per-secret `secretAccessor` grants to `api-runtime` and `ingest-job` SAs).
- **Read-only diagnostic + export workflows** (Actions → Run workflow):
  `corpus-status` (state + env audit), `corpus-count`, `corpus-sample`,
  `corpus-noninsider` (spend-waste audit), `courtlistener-worklist`,
  `evidence-ledger`, `corpus-emailscan`, `corpus-industry` (2026-09-04:
  per-industry actor profiles + sliced ledger), `corpus-peerset` (2026-09-04:
  private peer-set study, counts only), `export-llm`,
  `service-logs`, `probe-extract`,
  `traffic-report`, `refresh-corpus`/`watch-refresh`, `reenrich-drain`,
  `corpus-recover`. A dispatch workflow must exist on `main`; it then runs
  the file from any ref (branch diagnostics without merging).
- **Sparky ops from anywhere** (2026-08-23): a **self-hosted Actions runner
  on the DGX Spark** serves the `sparky-ops` dispatch workflow — box
  forensics (`diagnose`), refresh-log tails, `.env.spark` audits (key names
  only), git state, plus confirm-gated mutations (`pull-main`,
  `enable-india`, `smoke-india`, `run-refresh`) and the spend-gate
  `run-replay`. Ends the operator-terminal relay for routine sparky work;
  the runner user's permissions bound everything it can do.

---

## Open threads

**LAUNCH-WEEK FREEZE (operator, 2026-09-02, week of 08-31):** the site is
live and publicized (64 views on 09-01 vs ~20/day before). No behavior
changes ship this week — bugs and hygiene items get NOTED here, fixed after.
Verified 09-02: both domains 200 on `bdc2c54`, API all-200, browser smoke
57/57 on `insider-intel.net` and `intel.thederpweb.com`, LIVE badge flips,
RESEARCH renders at 390/768/1024/1280, sparky cycle healthy.

16. **Deferred fixes — post-freeze queue (found 2026-09-02, all confirmed
    live; none urgent, none touched):**
    - (a) **Back button leaves takeovers open.** From EVIDENCE / TOOLING /
      ABOUT (RESEARCH, since parked), browser Back sets the hash to `#/` but the pane
      stays; the STREAM tab likewise leaves the hash on `#/evidence`.
      `web/app.js::applyRoute` only resets for `state.view === "dossier"`
      — the stream branch must also park a hash-routed takeover on
      `articles`, and the STREAM tab must `navigate("/")`. Adjacent to
      bug-hunt item 10 (`docs/bug-hunt-2026-08-19.md`). `web/**` change ⇒
      smoke + screenshots per the PR checklist.
    - (b) **`http://insider-intel.net` serves 200** — no HTTPS redirect,
      no HSTS (the Worker/edge path; `intel.thederpweb.com` 301s via
      Pages). Cloudflare "Always Use HTTPS" + HSTS on the zone, Cloudflare
      side, no repo change (or a Worker redirect if the rule can't sit in
      front of it).
    - (c) **Three canonical duplicates**: apex, `www.insider-intel.net`,
      and `intel.thederpweb.com` all serve identical content with no
      `<link rel="canonical">`; Bingbot + Ahrefs are crawling all of them.
      Fix: www→apex redirect rule (Cloudflare) + canonical tag in
      `web/index.html` pointing at `https://insider-intel.net/`.
    - (d) **Migrate the traffic history off GitHub** (PR #287 stops new
      artifacts; this moves the old ones — nothing is thrown away). The 29
      `traffic` run artifacts (2026-08-07 → 09-01, each a 7-day window)
      are the only copy of August's per-request history: the bucket
      `export/traffic-{report.md,log.csv}` is overwritten daily. Plan:
      (1) `gh run download <run-id> -n traffic` each artifact →
      `gs://insider-intel-502413-corpus/export/traffic-history/<run-date>/`
      (private bucket, IAM-gated; sparky's SA or the deployer can write);
      (2) verify byte counts landed; (3) only then delete the GitHub
      copies (`gh api -X DELETE
      /repos/Scubber/insider-intel/actions/artifacts/<id>`) and the run
      logs that printed the report. (4) Make the daily job write a dated
      copy under `export/traffic-history/` alongside the overwritten
      latest, so history accrues in the bucket from now on (workflow
      change — post-freeze).
    - (e) Carry-overs from thread #15 (PR #286): merge, `sparky-ops
      pull-main`, `VLLM_API_KEY` rotation; `sparky-ops chat-default` with
      overlay `model-enrich.yml` so the daily hand-back is a no-op.

0. **RESEARCH section — PARKED 2026-09-05 (operator decision: "keep the
   research pages but not make them public — they need to be rewritten").**
   The repo is public, so "not public" means not served: the masthead tab,
   mobile tab, GUIDE line, `pane-research-page`, `openResearchView`, the
   `/research` routes, and the `.research-*` styles are removed from `web/`.
   Old `#/research…` links map to the stream and the hash rewrites to `#/`
   (smoke-pinned). The four briefings live verbatim as drafts in
   `docs/research/drafts/<slug>.html` (PARKED header + original dateline +
   index-card copy) with `docs/research/README.md` as the republish
   runbook; `tests/test_research_page.py` is now the parking contract.
   What republishes one: a rewrite that passes the voice bar, then restore
   the pane per the README (article + index card into `index.html`, slug
   into `SLUGS` and both smoke deep-link lists). Shipped history follows.
   **RESEARCH section — SHIPPED (2026-08-29, unmerged branch
   `claude/evidence-page-redesign-awjijy`).** New masthead tab at
   `#/research` with per-briefing routes `#/research/<slug>`; two briefings
   ship: `danger-profiles-2026-08` (who the most dangerous insiders are) and
   `email-destinations-2026-08` (where insider email actually goes).
   Doctrine: briefings are AUTHORED, dated publications — publish by merge,
   numbers frozen at their AS OF dateline, live numbers stay on EVIDENCE.
   Static prose in index.html (ABOUT-pane style, no fetch in the opener);
   contracts in `tests/test_research_page.py`; smoke deep links in
   `scripts/ui_smoke_ci.py`.
   **Briefing #3 ed.1 shipped 2026-09-04** (`fs-insider-profiles-2026-09`,
   who the insiders are in financial-services cases — victim-sector framing,
   177 FS cases / 11 proven, 19 of 28 claims survived refutation).
   **Ed.2 shipped 2026-09-05** (`fs-insider-profiles-2026-10`, actor-employer
   framing off the drained `actor_employer_sector` field: 155 cases with a
   financial-services employer / 13 proven; 153 rows shared with the victim
   slice, so the ranking barely moves; 8 outsiders hit FS victims; two
   independent refuters, amended sentences only). Ed.1 untouched. Ed.3
   (corpus-wide comparator) needs a full-corpus employer drain (~892 unasked
   verdict-true rows, ~15 h of Nemotron, $0) — operator decision, thread #16.
1. **In-repo settings + lexicon config** — decided direction unchanged
   (checked-in `config/app_config.json`, fallback to defaults, secrets stay
   in Secret Manager). Not built.
2. **Collect-only vs enrich** — superseded by trickle mode (#139): enrichment
   stays on at ~$1–2/day. `SUMMARIZER_MAX_ARTICLES_PER_RUN=0` remains the
   off switch.
3. **PACER activation** — DONE 2026-07-24.
4. **Discovery lanes** — (a) FLP tech-cases-bot feed; (b) ITM-derived query
   generator. Not built.
5. **Spark as the corpus tenant — DONE 2026-08-16 (cutover complete).**
   Architecture shipped (#188, hardened by #190, `model: auto` via #189);
   sparky is the production refresh tenant: cron `0 8 * * *` UTC (once
   daily), sparky-only chain ($0 LLM spend) borrowing Nemotron nightly,
   caps 160/60, PACER creds on the box. Cloud Scheduler
   `corpus-refresh-schedule` paused as rollback. Operating state:
   `docs/dgx-spark.md` §4 (the one-time cutover log was retired 2026-08-22;
   its durable records moved there). Closed since: guided JSON shipped and
   deliberately OFF for Nemotron (2026-08-22 control run); vLLM key rotated
   2026-08-22. Still open: Reddit OAuth (#26).
6. **UI feed auto-discovery** — `<link rel="alternate">` for `/feed.xml`
   still a one-line deferred change.
7. **Cold-start UX** — **DONE 2026-08-06** (#140/#141): snapshot-first boot
   shipped (variant (a) of the old plan). Variant (b) (cpu-boost + prebuilt
   index) remains optional if wake time itself ever matters.
8. **International court-filings lanes** — phase 0 (prosecutor/regulator
   feeds) + phase-2-lite (CanLII RSS) SHIPPED; **IndiaCourts lane MERGED
   2026-08-22** (PR #247 — landed by fast-forward to 377f82c, so GitHub
   shows it closed, not merged; nothing was lost): $0 lexicon-scan lane
   over the CC BY 4.0 eCourts open dataset (all 25 HCs, floor 2000,
   hub-first walk), with legal provenance (`legal_metadata` +
   `resolve_country`), Indian legal postures weighted below the adjudicated
   floor, a `country` facet end to end, EVIDENCE nation tabs + TACTICS BY
   REGION, and export schema v6. Requirements:
   docs/india-courts-requirements.md; lane doc: docs/india-courts-ingest.md.
   **Lane LIVE since 2026-08-23** (activated via `sparky-ops`
   `enable-india`/`smoke-india`/`run-refresh`): `INDIACOURTS_ENABLED=true`
   in `.env.spark`, reserve 120. First cycles scanned ~1,400 real PDFs
   (forward diff + history slice, both `[OK]`, lane health 64/64 ok);
   truncated/scanned PDFs park in the pending queue as designed. **Zero
   lexicon matches so far** — recent Delhi HC daily orders are mostly
   routine matter; expect matches to trickle in as the nightly history
   walk (300 PDFs/run cap) covers more courts and years. IN tab and
   `?country=IN` populate automatically when the first matches land. To
   speed the backlog: raise the `INDIACOURTS_*` per-run caps in
   `.env.spark`. **OCR solved 2026-08-23**: Tesseract ships in the Docker
   `spark` stage with `apps/aggregator/ocr_pdf.py` as the default
   `INDIACOURTS_OCR_COMMAND` backend (keyword-grade text suffices for the
   lexicon; olmOCR stays the benched upgrade path) — activate via
   sparky-ops `enable-ocr`, drain parked PDFs with `extract-india`
   (`retry_days=0` to skip the cool-down). **Language measured**: 0/62
   sampled PDFs Devanagari across 14 benches incl. the Hindi-permitted
   courts — no desi-lexicon needed; every stored row now stamps
   `legal_metadata.language` and cycles log `non_english=` counts, so a
   real Hindi share would surface in data. Dataset's `pdf_exists` flag is
   unreliable (False on partitions whose PDFs exist) — the lane never
   trusted it. **Full-history bulk sweep BUILT 2026-08-23**
   (`sweep_indiacourts_bulk`, ~18.5M judgments measured from partition
   metadata): streams the dataset's bench-year tar bundles member-by-member
   (no tar touches disk), spools matches as chunk files the nightly
   forward ingest merges (link-deduped single writer), marks swept
   partitions complete so the nightly walkers skip them, pauses while the
   refresh flock is held, zero GPU/LLM. Two venues, code identical:
   (a) sparky capped container — `sparky-ops` `sweep-start`/`sweep-status`
   /`sweep-stop` (compose `sweep` service, 6 CPUs / 6GB, $0 but ~2.5-3TB
   through the home ISP, ~1-4 weeks); (b) **GCP spot VM (recommended)** —
   `scripts/gcp_sweep_vm.sh` (c2d-standard-32 spot ≈ $25-50 total, days,
   S3→GCP ingress free, chunks+state rsync to
   `raw/sweeps/indiacourts` in the corpus bucket; `spark_refresh.sh` pulls
   that prefix and retires merged chunks). **Venue chosen 2026-08-23: GCP
   spot VM, launched from sparky via sparky-ops `gcp-sweep-launch`. First
   launch BLOCKED on IAM**: sparky's only gcloud identity is the minimal
   `spark-corpus` SA (good hygiene — keep it that way), which cannot
   enable APIs, grant IAM, or create instances; no VM was created. The
   operator runs this ONE-TIME grant block from owner context (Cloud
   Shell is easiest), delegating scoped VM powers to the SA the box
   already holds — after it, launch/status/delete are fully automated:
   ```
   PROJECT=insider-intel-502413
   gcloud services enable compute.googleapis.com cloudresourcemanager.googleapis.com --project $PROJECT
   PN=$(gcloud projects describe $PROJECT --format='value(projectNumber)')
   gcloud storage buckets add-iam-policy-binding gs://$PROJECT-corpus \
     --member=serviceAccount:${PN}-compute@developer.gserviceaccount.com \
     --role=roles/storage.objectAdmin --condition=None
   gcloud projects add-iam-policy-binding $PROJECT \
     --member=serviceAccount:spark-corpus@$PROJECT.iam.gserviceaccount.com \
     --role=roles/compute.instanceAdmin.v1 --condition=None
   gcloud iam service-accounts add-iam-policy-binding ${PN}-compute@developer.gserviceaccount.com \
     --member=serviceAccount:spark-corpus@$PROJECT.iam.gserviceaccount.com \
     --role=roles/iam.serviceAccountUser --condition=None --project $PROJECT
   # --condition=None is REQUIRED: the bucket policy carries the api-runtime
   # conditional binding, so gcloud demands an explicit condition choice.
   ```
   **Sweep LIVE on GCP since 2026-08-23** (VM `indiacourts-sweep`,
   us-east1-b, launched 14:29Z, cycled 15:36Z for observability): a 4h
   bug/quality Routine watches it via sparky-ops `gcp-sweep-status` +
   `sweep-audit`. **First watch (23:30Z) caught the throughput bug**: pypdf
   extraction ran inline on the streaming THREADS — pypdf is GIL-bound pure
   Python, so 8 threads / 16 vCPUs delivered ~one core and ZERO partitions
   completed in 8h (months-scale projection). Fix (same date):
   `INDIACOURTS_SWEEP_EXTRACT_PROCS` routes extraction through a
   spawn-context process pool (300s/PDF timeout, broken-pool self-heal),
   worker threads now flush stats incrementally and log a rate line +
   rewrite `status.json` every ~2000 global PDFs (mid-partition pulse — the
   bucket heartbeat carries it), VM resized to c2d-standard-32
   (workers=32, procs=28). Sizing law: the throughput knob is the process
   pool, never thread count. VM cycled onto the fixed build; watch the
   measured `pdfs_per_hour` in `status.json` — if the projection still
   exceeds ~5 days, next levers are a bigger spot machine and/or
   `INDIACOURTS_SWEEP_OCR=false` (count-and-skip scans, targeted OCR pass
   later). **Second bug, same night (00:10-00:30Z watch)**: the fixed
   build hit 545-570k pdfs/h and matched immediately — then crash-looped
   every ~64k pdfs with zero durable output. Root cause: the image runs
   as uid 1000 (`USER app`) but the VM startup created `/opt/data`
   root-owned 755, so EVERY durable write (chunks, status, partition
   markers) died on EACCES; each failed status write killed its worker
   thread and at exactly 32 crossings (= worker count) the run collapsed.
   Sparky's compose never sees this — `./data` is uid-1000-owned. Fixes:
   `chown -R 1000:1000 /opt/data` in the VM startup (after the root-run
   resume rsync); worker-crash containment + never-fatal status writes
   (a partition failure costs exactly that partition, traceback lands in
   the heartbeat); per-partition start lines; and the `gcp-sweep-logs`
   sparky-ops op (SSH: container log tail, restart count, mounts, host
   dir listings — the serial console never carries container stdout).
   The tell that cracked it: the spool directory's mtime never moved off
   its creation time — the container had never created a file there
   despite healthy progress logs. **OCR lever pulled 2026-08-24 07:30Z**:
   with all three fixes live the sweep verified healthy (982k pdfs / 315
   matches / 313 audited rows, 0 breaches, in its first ~7h) but
   throughput collapsed 300k+/h → ~14.5k/h once workers hit scan-heavy
   benches — inline Tesseract (~2min CPU each) made a ~6% scanned share
   OCR-bound (~50-day projection). Per the pre-declared lever the VM now
   runs `INDIACOURTS_SWEEP_OCR=false`: scans are counted
   (`scanned_skipped`) and skipped, and a TARGETED OCR pass over
   scan-heavy partitions is the follow-up once the text-native sweep
   lands. The nightly sparky lane keeps OCR on.
   **2026-08-24 08:00Z cycle DIED on .env.spark line 31** (caught by the
   09:30Z verify): the `enable-ocr` op had written
   `INDIACOURTS_OCR_COMMAND=python -m apps.aggregator.ocr_pdf` UNQUOTED —
   compose env_file reads that fine, but `spark_refresh.sh` `source`s the
   file, where the space ends the assignment and bash executes
   `-m ...` → exit 127 → `set -e` killed the cycle before ingest (no
   push, no chunk merge, no enrichment that night). Fix: enable-ocr now
   writes the value double-quoted (compose strips the quotes, shell
   parses them), re-ran to repair the line in place, and the missed cycle
   was re-run via run-refresh. LAW for future ops that write .env.spark:
   any value with spaces must be double-quoted — the file has TWO parsers
   (shell source + compose env_file). **Chat-stack default (2026-08-24,
   operator choice)**: default model = Nemotron. Recon showed the base
   compose.yml already serves the Nemotron NVFP4 build, so the nightly
   hand-back restores it with `SPARKY_CHAT_OVERRIDE` UNSET (the knob
   exists in `.env.spark`/`spark_refresh.sh` for a future non-base
   default; qwen3:8b in open-webui's picker is the separate Ollama
   backend, not vLLM). Operator also wanted the Huihui Qwen3.6-35B FP8
   active for chats ad hoc: `chat-huihui` generates `model-huihui.yml`
   from the enrich overlay, swaps vllm+open-webui, and polls the served
   id (confirmed serving 2026-08-24 12:05Z, ~7min load); any nightly
   hand-back reverts to Nemotron, one re-dispatch brings huihui back.
   Live fix same day: open-webui sends `tool_choice: "auto"` and vLLM
   400s without `--enable-auto-tool-choice` + `--tool-call-parser`
   (operator hit it in chat), so the generated overlay now adds those
   flags (`hermes`, the Qwen-family parser) and the op ends with a
   tool-enabled probe that must return HTTP 200.
   Ops: `chat-status` / `chat-swap` (live swap, flock-guarded) /
   `chat-huihui` / `chat-default`.
   **Sweep NETWORK-BOUND — prefetch fix (2026-08-24 ~12:30Z).** OCR-off
   relaunch still ran at a flat ~20k pdfs/h (~38-day projection). New
   read-only `gcp-sweep-perf` op (top / docker stats / per-proc CPU /
   rx delta over SSH) showed: main process 0.6% CPU, ONE extraction
   child at 99%, 27 idle, ~1MB/s aggregate ingress (~30KB/s per
   stream) — not extraction, not the GIL: the tar consumer stop-starts
   (blocks in the extraction round-trip between members) and on the
   long-RTT path to the dataset's S3 region every pause stalls TCP. So
   the "OCR-bound" 08-24 07:30Z read was half-right: OCR made pauses
   longer, but the collapse mechanism was always the stop-start stream.
   Fix: `_PrefetchIterator` in `indiacourts_bulk.py` — a per-stream
   pump thread drains the socket continuously into a bounded 32MiB
   read-ahead queue (back-pressure holds memory; errors re-raise on the
   consumer side; close() reaps the pump). Download and extraction now
   overlap; expected ceiling moves back to the extraction pool
   (~300k+/h). Requires VM relaunch (image bakes at create).
   **Relaunch found the REAL ceiling (2026-08-24 ~13:20Z).** The
   us-east1 spot slot was gone (all three zones stocked out), so the
   launcher gained zone fallback + zone discovery on every VM op, then
   a Mumbai-first zone list — the dataset bucket is S3 ap-south-1, so
   `asia-south1` reads it at ~3ms RTT (+ n2d machine fallback). The
   Mumbai run STILL did ~20k pdfs/h, which killed the network story:
   perf showed load average 1.00, one extraction child at 100% for its
   whole life, pool of 28 idle. The container log had the cause in one
   line: `year 2025: 1 partition(s) to sweep` — the nightly lane's
   shared PartitionState had already marked the rest of 2025 complete,
   so ONE worker was grinding the one straggler (phhc, 145k judgments,
   17.5GB tar) with a BLOCKING extraction round-trip per member: one
   child's throughput (~0.18s/PDF = 20k/h) was the whole machine, in
   every run. Fix: per-worker extraction WINDOW
   (`_ExtractPool.submit()/result()`, window = pool size, 64MiB byte
   cap) so even a single straggler partition fills all 28 procs;
   broken-pool rebuild is per-future with origin-pool identity guard.
   Expected: ~150+ pdfs/s pool-limited (~550k/h) whenever streams keep
   up — years with many partitions AND single-partition tails alike.
   **SWEEP COMPLETE 2026-08-25 20:21Z — VM DELETED 21:49Z.** The windowed
   build held ~500-860k pdfs/h to the 2000 floor. Grand totals (final
   `DONE` line): **15,713,058 PDFs scanned, 2,836 insider matches** (full
   text, in `raw/sweeps/indiacourts`, 410 chunks / 58.5MiB), 940
   partitions, corrupt 16,942 (0.11%), scanned-skipped 55,713 (0.35%),
   non_english 27,308 (0.17%, language-stamped; 1 Hindi row stored),
   0 extraction timeouts, 2 contained partition errors, final-run elapsed
   30h40m; total spot spend across both VMs (us-east1 c2d-16 ~22h +
   asia-south1 c2d-32 ~32h) ≈ **$15-20**. Final audit over all 2,833
   stored rows: 0 contract breaches, 0 duplicate links, 233 gate-billable
   (nightly reserve 120 → ~2 cycles to enrich). Teardown receipt: delete
   run logged `Deleted [.../zones/asia-south1-b/instances/
   indiacourts-sweep]` and a follow-up status confirmed "no
   indiacourts-sweep VM exists". The 4h watch Routine is deleted.
   Follow-ups: (a) re-sweep the 2 error-contained partitions (no
   completion marker — a short `sweep-start` on sparky or a fresh spot VM
   picks up exactly those); (b) the TARGETED OCR pass over the 55,713
   scanned PDFs (partition list derivable from sweep state); (c) nightly
   cycles keep merging the spooled chunks and enriching 120/night until
   the 233-row billable backlog drains.
   **phase 1 UK Find Case Law** pipeline module still unbuilt — the new
   jurisdiction plumbing serves it. CanLII API stays a no-go
   (metadata-only). AU direct / EU national courts not chosen.
9. **EVIDENCE flagship** — P1 + P2-findings SHIPPED (live at → EVIDENCE).
   Findings are DERIVED now, not published: `derive_findings()` recomputes
   every card off the finished ledger per jurisdiction slice, so the numbers
   move with the corpus and re-slice for free. `web/findings.json` is deleted
   (2026-08-25). What stays authored is the prose each rule wraps its numbers
   in — title, takeaway, caveat, program advice — plus the `FINDING_GROUPS`
   taxonomy the page renders as collapsible groups. A rule returns nothing
   rather than a claim the small-n floor already declined.
   Remaining: CISA/NITTF maturity
   crosswalk (P2), dwell-time from forensics.timeline + static crawlable
   export + OG meta (P3), "departing" employment-state extractor-prompt
   nudge (known under-capture: 7 of 320).
   **2026-09-04 normalizer repair** — contractor→executive (`cto` substring)
   and officer-title bugs fixed in `normalize_role` (word-bounded patterns,
   contractor tested first); `sales/finance` split into front-office/sales +
   finance/accounting/ops; EVIDENCE role numbers shift at next
   deploy+refresh (contractor/vendor was 9 vs third-party 46 in the 08-28
   ledger); briefing #1's frozen executive figures are now knowingly stale
   by RESEARCH doctrine.
   **OPERATOR FINDINGS SEED (verbatim thesis, captured 2026-07-25):**
   "We analyzed insider threats across many court cases. We found
   executives to be the largest insider threat. So why are we so afraid of
   investigating our executives? Well, because they sign our paychecks.
   Our biggest threat are those above us, but we often don't wanna do
   anything about it. So how do you respond? How do you send the signal
   when it's to those you report to? This is the data. What do we do
   about it?"
   Carried by the derived findings with the selection-bias-is-the-finding
   framing; data at that ledger run: executive/officer 230/320 role-known
   (47%), 26 adjudicated;
   external record classes (Form 4 ×36, public-vs-internal ×83, brokerage)
   make the cases — detecting upward needs no permission to surveil upward.
10. **Filings spend-gate leak — FIXED, MERGED 2026-08-22 (PR #247; live
    from the next sparky cycle).** 2026-08-04 audit: of 553 post-gate
    enrichments, **58% still
    adjudicated non-insider** — the in-body ITM alias check passed
    company-v-company IP/trade-secret litigation. The branch implements the
    proposed fix: two-part body signal (ITM alias AND
    `INSIDER_FRAMING_KEYWORDS` hit), match-marker stripping, and the
    `FILINGS_SOURCE_PREFIXES` channel fix (canlii-/indiacourts- were
    news-gated). **Replay run on the live corpus 2026-08-22**: 7,283 filings
    rows; old gate bills 2,295 → new 2,011; savings 206 adjudicated
    non-insider; false negatives 51/896 adjudicated-insider filings (5.7%),
    every one with zero framing keywords after marker strip. FN alias
    histogram: "public statement" ×23 (IF012), "insider trading" ×20
    (IF016.004), "aiding and abetting" ×6 (ME018), embezzlement/
    misappropriation ×3 (IF016), no alias ×6. Tuned per operator directive
    (follow ITM): `STRONG_INSIDER_OFFENSES` = insider trading (IF016.004) +
    embezzlement (IF016) — ITM **infringements** only — pass the body
    signal alone when named **≥3×** after statute-title/policy boilerplate
    excision (`STRONG_OFFENSE_BOILERPLATE`). The mention floor exists
    because two `DEFAULT_QUERIES` are the bare phrases themselves — every
    row those lanes admit contains its phrase by construction, so
    phrase-alone degenerated them to a body-length gate (2026-08-22
    adversarial review, executed counterexamples: 10b-5 statute-title
    citations, ERISA/Dudenhoeffer quotes, D&O disputes). "Economic
    espionage" was tried and REMOVED (ITM has espionage only as motive
    MT017/MT005.x; §1831 external-APT indictments false-billed; zero FN
    recovery). "Public statement", "aiding and abetting", bare
    "misappropriation" stay blocked (the 58%-leak vocabulary); strong
    phrases stay OUT of the framing list — there one phrase would satisfy
    both halves. **Review gate PASSED (2026-08-22 replay on the tuned
    head, 7,298 filings rows): old 2,310 → new 2,050 bills; SAVINGS 196
    (−10 vs the 206 pre-tune baseline = the strong path's cost: 9 insider-
    trading + 1 embezzlement non-insider bills); FN 51 → 42 (real
    recapture 9; the ≥3-mention floor holds back part of the securities
    cluster). The leftover 42 are the "public statement" / "aiding and
    abetting" / no-alias pile — blocked on purpose.** Caveat on the replay
    report: the strong-offense-only counts originally included rows that
    would have billed anyway via use_cases/alignment (the operator read
    around it; the script now excludes them, so the bucket is exactly
    "billed only because of the strong path"). Blocked rows were
    CourtListener-only; existing enrichments are untouched (future spend
    only).
11. **Admin page** — direction discussed, not decided: Cloudflare Access in
    front of an `/admin` route (free, auth at edge) vs Google IAP (needs LB,
    ~$18/mo). Gating question: is thederpweb.com DNS on Cloudflare? —
    **answered YES 2026-08-16** (thread #13), so Cloudflare Access is now
    unblocked. A public
    unauthenticated admin subdomain was rejected (adds scan surface).
12. **Misc parked**: EXPORT CASES full-filing-text plan (unbuilt);
    README byline + LICENSE (operator undecided); landscape-iPhone smoke
    failure (pre-existing); one-off
    04:00Z 2026-08-07 refresh miss (self-healed — watch for recurrence).
    Notifications delivery backend still unbuilt (UI stub removed 2026-08-10
    so Settings stays honest until it exists).
13. **Prod domain + Cloudflare migration (ACTIVE 2026-08-11).** Plan:
    register `insider-intel.net` on Cloudflare Registrar (DNS check says
    likely available — no NS delegation; .com/.io variants taken), park it
    3–6 months to age past newly-registered-domain filters, then cut prod
    over; `intel.thederpweb.com` becomes dev. thederpweb.com transfers off
    Route 53 to Cloudflare (remaining years + creation date carry over,
    +1yr on transfer). Tooling SHIPPED: octoDNS scaffold under `dns/`
    (`dns-plan` on PR/dispatch, `dns-apply` on merge; `CLOUDFLARE_API_TOKEN`
    repo secret — Zone:Read + DNS:Edit, all zones — is set). Zones stay
    `{}` in `dns/config.yaml` until they exist on Cloudflare; activation
    checklist in `dns/README.md`. Also unblocks thread #11's Cloudflare
    Access.
    **Status 2026-08-16:** `insider-intel.net` **registered** (2026-08-11)
    and **serving the site** via the park-redirect Worker; its apex/www DNS
    are Worker-owned and guarded by a `NameRejectlistFilter` in the octoDNS
    config. thederpweb.com **nameservers flipped to Cloudflare**
    (lina/matteo) 21:00Z via the Route 53 Domains API, after octoDNS
    reconciled the zone (PRs #196/#197; null MX + SPF `-all` + DMARC reject
    added). Registrar transfer to Cloudflare **initiated 21:06Z**,
    auto-completes by **2026-08-21**. Route 53 hosted zone retained as
    rollback. Remaining: transfer auto-completion, then the .net aging
    clock before the prod cutover.
    **BUG FIX QUEUED (operator, 2026-08-22): move the API onto
    insider-intel.net** — today the API lives at `api.intel.thederpweb.com`
    (Cloud Run domain mapping; `web/config.js` points every public host at
    it) while insider-intel.net serves only the park-redirect Worker with
    its apex/www guarded by the octoDNS `NameRejectlistFilter`. Scheduled
    **after the India-lane deploy** (operator ordering). Scope: add
    `api.insider-intel.net` DNS via the `dns/**` merge-audited flow (lift or
    scope the rejectlist for the `api` name), create the Cloud Run domain
    mapping, wait out cert propagation (see gotchas — verify with repeated
    curls), update `web/config.js` + API `CORS_ORIGINS`, keep the old
    hostname serving as an alias until cutover confidence.
14. **Corpus projection-gutting incident — RESOLVED 2026-08-23 (found by
    the 09:30Z bug-test, restored 11:52Z).** What it first looked like: a
    stale overwrite at 00:04:05Z (123.4MB) replacing the post-sweep
    2026-08-22T20:38:06Z generation (162.4MB, `#1787431086619121`), with
    filings/enriched/verdict-true counts all regressed. What it actually
    was (per the restore's own numbers — donor 8,088 rows, current 7,490,
    **re-added 0**): the 20:38Z "big" generation was a **mid-append
    snapshot with ~600 duplicate rows** (the corpus file appends during a
    cycle, compacting at cycle end), and **no articles were ever lost** —
    the 2026-08-22 replay's "7,298 filings rows" counted that
    duplicate-laden file. The real damage: **~51 rows had their enrichment
    projection gutted** during the overnight manual long-runner's
    compaction/reconcile (the shape of the `reconcile_reenriched` concern
    reported upstream on #242), plus sweep generations missing from ~28
    rows' histories. Writer forensics (sparky-ops `diagnose` +
    `hunt-writer`): crontab clean, today's cron skipped on the held flock,
    both overnight pushes came from a manual long-running process in the
    single checkout (ended ~09:38Z; Cloud Run job + GHA drivers idle since
    Aug 10). **Recovery executed:** `corpus-recover mode=restore` with the
    `#1787431086619121` donor — 51 gutted rows restored, 28 histories
    unioned, 0 re-adds needed, pre-restore backup at
    `processed/backups/articles.20260823T115026Z.pre-recover.jsonl`. The
    recover tool was upgraded en route (donor-only re-adds, history union,
    direct read of versioning-retained generations). Residual notes: the
    workflow's own reload POST 401s (github-deployer SA has no
    ADMIN_API_TOKEN accessor grant — the next cycle's reload covers it,
    fix if it ever matters); prevention of the incident class = don't
    leave manual cycle/sweep runs unattended overnight, and the #242
    reconcile concern remains the suspected gutting mechanism (upstream,
    operator-aware). Recurrence watch stays armed for ~00:45Z 08-24.
15. **Financial-services actor profiles — PR2 (2026-09-04, unmerged; PR1 =
    the role-normalizer repair).** New read-only lane **`corpus-industry`**
    (`scripts/industry_actor_profiles.py`, stdlib, loads the evidence core
    by file spec): basis funnel (lines → deduped links → forensics → v3 tier
    → verdict-true → method-bearing → story-merged cases), the (function ×
    employment state) profile table for the requested industry AND for the
    v3 `industry=unknown` pool (the contamination check), MT-motive and
    posture mixes per profile, reading rules printed verbatim. Counts only —
    `tests/test_industry_actor_profiles.py` seeds tokens in every free-text
    field and asserts none survives. Pre-v3 verdict-true rows report as
    NOT ASKED, never as unknown. `evidence_ledger.py` gained `--country` /
    `--industry` (core: `INDUSTRY_LABELS` mirrors the pydantic enum, drift
    test-pinned). **Dedupe direction bug fixed in the same PR:** the raw
    JSONL holds every appended generation of an updated row (`upsert`
    appends; `compact` folds at cycle end). `evidence_ledger.py` read every
    line with no dedupe and `email_domain_scan.py` deduped FIRST-wins —
    the opposite of the store's `load_all`/the API — so **the email-scan
    run-3 numbers (2026-08-29, briefing #2) were computed on first-line
    (stale) generations**; re-run `corpus-emailscan` before citing them
    again. Both scripts now feed `collapse_rows_by_link(iter_jsonl_rows())`
    from the core (last line wins, first-seen order; `tests/test_corpus_io.py`
    pins byte-equality with `JsonlProcessedStore.load_all`). Next: dispatch
    `corpus-industry` on `main`, read the FS table against the unknown pool,
    then decide whether briefing #3 is warranted.
16. **`actor_employer_sector` backfill — DRAINED 2026-09-05 (PR3 field,
    PR #293 drain tooling, one pass).** PR3 of the
    financial-services actor-profile plan: the insider's own employer's
    sector landed as an ADDITIVE v3 field (no bump — a bump would re-tier
    every filing and churn verdicts for weeks) with the overlay projection
    rule and ONE projection entry point, `project_from_history`, now used
    by both the graph node and the backfill sweep
    (docs/schema-freeze-v4.md). New generations fill it from the next
    cycle on; the existing verdict-true corpus needs the field-absence
    backfill. PR6 made the queue drainable in back-to-back full runs:
    `SUMMARIZER_BACKFILL_QUEUE_FIRST` (queued links ahead of never-enriched
    rows), an already-filled guard (a queued row whose projection already
    carries the field leaves the queue with no LLM call), and **per-row
    queue persistence** — the sweep flushes each queued row and rewrites
    `data/state/field_backfill_targets.json` minus that link immediately,
    so the 8h `timeout --signal=INT` or a runner kill mid-sweep cannot
    leave a landed row queued (and re-billed). `sparky-ops
    set-enrich-knobs` rewrites the four `SUMMARIZER_*` knobs in
    `.env.spark` (empty inputs untouched; prints only those four lines).
    **Nothing is ever cleared: every row keeps its projection on EVIDENCE
    / TOOLING / the stream for the whole window — no projection is ever
    blanked.** **DRAIN sequence, on sparky via sparky-ops:**
    1. `pull-main confirm=RUN` so the operational checkout carries the
       prompt, CLI, and PR6 sweep.
    2. `backfill-field-dryrun` (field=actor_employer_sector,
       field_limit=5000) — prints COUNTS only (`queued` vs
       `skipped_by_gate`, by channel/industry; never links) to size the
       drain. Default targets: verdict-true, v3, field None, victim
       industry in {financial-services, unknown}, any channel,
       gate-passing, newest first — ~≤860 rows at the 2026-08 counts.
    3. `backfill-field field_limit=5000 confirm=RUN` — writes the whole
       target set to the queue file at once (union with anything
       pending). Refuses while the refresh flock is held.
    4. `set-enrich-knobs max_per_run=350 backfill_reserve=350
       reenrich_limit=0 queue_first=true confirm=RUN`. Reserve == cap
       hands the sweep the whole budget (fresh ingest gets zero for the
       window — accepted); `reenrich_limit=0` stops the tier re-enrich
       from competing for the same slots; queue-first puts the queue
       ahead of never-enriched rows.
    5. `run-refresh confirm=RUN`, repeated, until step 2 reports
       `queued: 0`. Each pass ≈ 350 rows ≈ 5.9 h at the measured 61 s/case,
       inside the 8 h pipeline bound / 510-min job timeout. The 08:00Z cron
       runs a pass too, with the same knobs; a cron tick landing during a
       dispatched pass skips loudly on the flock (and vice versa). Progress
       is safe at any cut: landed rows are already out of the file.
       `tail-refresh-log` shows `Field backfill: N queued row(s)
       re-enriched this run, M still queued`; a flat N with links still
       queued means the sweep isn't reaching them (provider dead → the
       `[FAIL] enrichment` tripwire; or the knobs didn't take — re-run
       `env-audit`).
    6. Verify fill via `corpus-industry` (industry=financial-services):
       the field's None count should be near zero.
    7. Restore: `set-enrich-knobs max_per_run=160 backfill_reserve=60
       reenrich_limit=60 queue_first=false confirm=RUN`.
    8. Record the drain dates and the final counts here (ops changes have
       no PR — document them anyway).

    **Drain record (all times UTC, sparky-ops runs 106-114):**
    - 2026-09-04 21:05 `pull-main`; 21:07 dry-run: **queued 229**
      (filings 226 / news 3; financial-services 176 / unknown 53),
      skipped_by_gate 2 — far below the ~860 upper bound because most of
      the sector's verdict-true rows were re-enriched into v3 after the
      field shipped. 21:09 `backfill-field` wrote 229 links.
    - 21:11 `set-enrich-knobs` 350/350/0/queue_first=true (confirmed
      lines). 21:12 `run-refresh` pass 1: pipeline 21:25 → sweep done
      03:16, `Field backfill: 229 queued row(s) re-enriched this run, 0
      still queued` (≈5.9 h, ≈92 s/row wall-clock incl. ingestion). The
      job then FAILED on the trailing `POST /reload` (curl 503, exit 22)
      AFTER the bucket push completed — enrichment and state were already
      in GCS; `probe-extract` at 13:28 showed the API serving the new
      generations (a fresh instance boots from the bucket). The 08:00Z
      cron pass ran normally with the drain knobs (queue empty, filled
      guard, 5 fresh enrichments) and hit the same reload 503 — see the
      open reload thread below.
    - 2026-09-05 13:27 dry-run after the drain: **queued 45** (33 unknown
      / 12 financial-services). These are rows the model was asked and
      answered "unknown" on (coerced to None), i.e. 184 of 229 filled
      (80%). The selector had no "already asked" guard, so a re-dispatch
      would have re-billed them for the same answer — closed by the
      already-asked guard PR (this branch, after #293): rows with a
      current-tier generation newer than the field's contract stamp are
      reported as `already_asked`, never queued, and dropped from the
      queue file by the sweep. **Do not re-queue the 45; there is nothing
      left to drain.**
    - 13:27 `corpus-industry financial-services` (victim-sector lane,
      175 cases) re-exported; 13:27 `set-enrich-knobs` restored
      160/60/60/queue_first=false (confirmed lines).
    - **`POST /reload` returned 503 on both post-drain cycles** (03:30Z
      and ~08:35Z): the index-swap spike (old + new index resident) on a
      corpus that just grew 229 richer records. The site stayed current
      (Cloud Run replaced the instance from the bucket) but the wrapper
      exited 22 nightly. FIXED by the reload-hardening PR (2026-09-05):
      service `--memory` 2Gi → 4Gi in `deploy-api.yml`, `gc.collect()`
      between the swap and the vendor warm-scan, and `spark_refresh.sh`
      now bounds the call (300 s, 2 retries) and logs a `[WARN]` instead
      of failing a cycle whose push already landed. Confirm on the next
      `tail-refresh-log`: `spark_refresh: done` must print again.
    - Ed.2 of briefing #3 (actor-employer framing, thread #0) is unblocked:
      the employer-mode lane PR (2026-09-05) gave
      `scripts/industry_actor_profiles.py` `--by employer` (slices on the
      insider's own `actor_employer_sector` via
      `evidence.py::resolve_actor_employer_sector`), a VICTIM × EMPLOYER
      cross-tab in both modes, and the `corpus-industry` `by` input
      (exports `…-by-employer.{md,json}`). Victim-mode markdown is a
      byte-identical prefix of the old output (golden fixture pinned).
      Dispatched 2026-09-05 16:07Z (FS by employer, FS by victim, tech by
      employer — runs 33976855522 / 33976857011 / 33976858334): employer
      coverage of verdict-true v3 rows is 155 FS / 17 prof-services / ≤3
      each elsewhere / 937 unknown-or-not-asked (only the 229-row FS+unknown
      drain ever asked it). Ed.2 published off those exports (thread #0).
      **Open decision:** drain the remaining ~892 unasked rows corpus-wide
      (the CLI already takes `--industry any`; sparky-ops `backfill-field`
      has no industry input yet, so add a `field_industry` input that
      threads `--industry` before dispatching; then the same drain runbook
      above with `field_limit=5000`, 350/350/0/queue_first=true, ~3 passes
      of ~5.9 h, $0) so the TOOLING / EVIDENCE surfaces and ed.3 can
      compare sectors on the employer axis.
17. **Peer-set study lane — PR5 (2026-09-04, unmerged).** `corpus-peerset`
    (`scripts/peer_set_profiles.py`, stdlib, loads the industry script and
    through it the evidence core by file spec) profiles the insiders in
    cases whose stored text NAMES a firm from an authored peer set —
    `shared/data/peer_sets.json`, `retirement-insurance-asset-mgmt`: the
    operator's competitive set (Voya, Fidelity, Vanguard, Empower, TIAA,
    Principal, Prudential, MetLife, Lincoln, Nationwide, John Hancock,
    Transamerica, Equitable). **Private export only**
    (`export/peer-set-profiles-<set>.{md,json}`) — it is NEVER a RESEARCH
    briefing or any public surface; the job log prints counts only. Output:
    basis funnel + peer-set matched stage, per-firm mention table (cases ·
    of which victim industry = financial-services · of which proven — a
    mention is presence in the record, never fault: plaintiff, defendant's
    ex-employer or bystander all count), the pooled (function × employment
    state) profile table, motives, postures, and the sliced ledger's
    techniques / evidence-record classes / channels with every exemplar,
    example string, hunt seed and quote stripped. Alias safety mirrors
    `vendor_aliases.json`: word-bounded, case-insensitive, never bare
    Fidelity / Principal / Lincoln / Nationwide / Equitable / Empower /
    Vanguard (common English + bond-insurance collisions), single tokens
    only from `single_token_ok`; matching reads title + clean_text +
    summary + ai_summary, never `enrichment_history`
    (`tests/test_peer_set_profiles.py` pins all of it plus the no-PII seed
    sweep and the auth-block identity with `corpus-industry.yml`). **Voya
    caveat, printed in the report's appendix:** `COURTLISTENER_COMPANY_WATCHLIST`
    defaults to `Voya, Voya India`, so Voya-named US filings are collected
    by construction — its count is a collection artifact and is not
    comparable with the other firms' lexicon-only counts. Next: dispatch
    `corpus-peerset` on `main` after merge, read the firm table against the
    Voya appendix, and decide whether any pooled finding is worth a
    (frozen, dated) RESEARCH note — counts only, never firm-vs-firm blame.

18. **OSS Scanner enrolment — IN FLIGHT, two clicks from done (2026-10-09).**
    `.oss-scanner/` is this repo's side of the
    [anthropics/oss-scanner](https://github.com/anthropics/oss-scanner)
    contract: `Dockerfile` (python:3.12-slim-bookworm, `COPY . /src`,
    `pip install -e .[dev]`, shellcheck, poppler + tesseract for the OCR
    path, Playwright Chromium best-effort, `seed_corpus.py` writes eight
    FICTIONAL cases through the real graph so the API/UI serve rows
    offline, pytest at build time — the scanner removes the root
    `.dockerignore` before building, so docs/ and scripts/ are in the
    image), `threat_model.md` (four untrusted-input classes: the anonymous
    API, collected documents, LLM output, the UI's innerHTML sites;
    scope in/out; Critical/High/Medium/Low tiers; leave-alone list — rate
    limiter is a CPU guard, open-when-unset gates are local-dev design,
    privacy invariants are design), and a draft `project.yaml` (homepage
    `insider-intel.net`, contact placeholder) that their `tools/validate.py`
    accepts. **State:** the operator forked their repo to
    `Scubber/oss-scanner`; branch `insider-intel` there carries
    `projects/insider-intel/project.yaml` with the REAL contact (the
    operator's choice; it lives only in that fork and the public enrolment,
    never here — `tests/test_oss_scanner.py` pins the placeholder). The
    enrolment PR against `anthropics/oss-scanner` is NOT open yet: the
    sandbox session could not create it (repo out of scope; `gh pr create`
    denied as a public surface) and could not run their `tools/check`
    (egress policy blocks Debian mirrors, so the Dockerfile's apt step
    never ran — the suite [777, network-less namespace], seed script, API
    smoke on the seeded corpus and ui_smoke_ci [55/55] all pass natively).
    **Order of the remaining steps — the ordering is load-bearing:**
    (1) merge this repo's `claude/brave-wright-4kh8fk` into `main` — the
    enrolment pins `Scubber/insider-intel#main` and their reviewers'
    `tools/check` clones `main`, which has no `.oss-scanner/` until then;
    watch the new `oss-scanner-image` CI job on that PR — it is the first
    real build of the Dockerfile, and a failure there is a Dockerfile fix
    here, not an enrolment problem; (2) open the PR from the fork's
    `insider-intel` branch to `anthropics/oss-scanner` `main` as a DRAFT,
    body = their PR template with the context paragraph (a prefilled
    compare link was handed to the operator; the body text is
    reproducible from `.github/PULL_REQUEST_TEMPLATE.md` in their repo);
    (3) on a machine with Docker and network: `git clone
    https://github.com/Scubber/oss-scanner && git checkout insider-intel &&
    pip install pyyaml && tools/validate.py && tools/check insider-intel`,
    then `pytest -q` and `python scripts/ui_smoke_ci.py` in the offline
    shell it opens (`--qemu` keeps it in a VM); tick that box; (4) the
    operator reads and ticks the terms box, replies to the CLA bot, marks
    the PR ready. After their merge: build failures and findings email the
    contact on their cadence; `disabled: true` over there pauses. Keep the
    draft here in step for PATHS only. Runbook: `.oss-scanner/README.md`.

---

19. **RECAP Supreme Court collection — LIVE 2026-11-22 (PR #307, main
    `44d99d7`; API deploy green 13:08Z, sparky `pull-main` 13:06Z — the
    first cycle to run the scoped sweep is 2026-11-23 08:00Z).** Free Law
    Project added SCOTUS dockets + filings since 2000 to the RECAP Archive
    (announced 2026-11-18: ~1M docket entries, briefs/motions/orders,
    full-text searchable, new filings within minutes of the Court's
    e-filing system — not PACER). What changed here: (a) every
    CourtListener hit stamps typed `legal_metadata` (court id, name, tier,
    docket number — the UI's jurisdiction chip tooltip now names the
    court; legacy rows keep the `Court:` summary line only, the store's
    fingerprint doesn't rewrite them for metadata alone); (b)
    `run_scotus_history_sweep` in the refresh cycle, scoped `court=scotus`,
    own cursor, 2000-01-01 floor, ON by default (`.env.spark` override
    above); (c) `pacer_purchase` skips non-PACER courts — typed id or the
    legacy summary line; (d) `appellate_review` posture (weight 3, capped
    below adjudicated) so a cert petition can't mint a court-proven case —
    the district docket for the same matter carries the conviction.
    **STILL UNVERIFIED (courtlistener.com is not reachable from Claude
    Code on the web):** the `court=scotus` filter value and the
    `court_id` hit field are from the v4 Search API docs as remembered.
    NEXT ACTION: after the 2026-11-23 cycle, `sparky-ops` →
    `tail-refresh-log` and look for the `CourtListener history[scotus]`
    line — fetched>0 confirms it; a 400 in that line means the param name
    drifted (the lane-health row `courtlistener-history-scotus` would go
    `error`, never `[LANE-BROKEN]` before 3 cycles). Same PR also fixed
    the `oss-scanner-image` CI job (Playwright 1.65's driver needs
    `libatomic1` on slim bookworm) — thread #18's gate is green again. Expect the
    enricher to adjudicate most SCOTUS matches non-insider (securities
    cert petitions, amicus briefs naming "insider trading"); the filings
    spend gate's alias∧framing rule applies unchanged. Next: if FLP ships
    state courts (their stated next step), `NON_PACER_COURT_IDS` is the
    one list to grow.

## Conventions

- **Docs ride the same PR.** If a change alters architecture, invariants,
  ops knobs, or live state: update CLAUDE.md and/or this file in that PR —
  never "later". This file's **Last updated** date is the freshness tripwire.
- The PR template (`.github/pull_request_template.md`) carries the checklist.

## Environment note for the assistant

The build/agent sandbox **cannot reach GCP or the prod API**. Do infra changes
through **GitOps (edit `deploy-api.yml` + merge)** or **read-only OIDC
workflows** dispatched from the Actions tab (or the GitHub API). Secret
*values* and IAM grants stay operator-manual.

## Verification (all local — no GCP)

```bash
make test lint fmt          # same targets CI runs; green local == green CI
# or: ruff check apps shared tests && pytest -q
PYTHONPATH=. python scripts/ui_smoke.py   # 52/53 baseline (landscape fail pre-existing)
```
