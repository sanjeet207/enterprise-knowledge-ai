# Enterprise Knowledge AI Platform

[![CI](https://github.com/sanjeet207/enterprise-knowledge-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/sanjeet207/enterprise-knowledge-ai/actions/workflows/ci.yml)

A secure internal "company brain". Employees ask questions in plain language and get answers **only from their company's own documents**, **with citations**, and **only from documents they are allowed to see**. Access depends on the person's clearance level and, for sensitive material, on whether they are on the engagement team. A question that is not about the company ("What is GST?", "What is the weather?") is refused. An optional switch (`GENERAL_ENABLED=true`) allows clearly labelled general-knowledge answers; it is off by default. Answers are verified before they are shown, and every question is written to an audit log.

> **About the data.** Everything in this repository is fictional. The demo company, "Acme Financial Services", and its fourteen policy documents were written for this project, as were the demo users and their shared password (`DemoPass2026x`, for local use only). A second tenant, "Globex" (two documents), exists to test tenant isolation.

> **Status.** Production-oriented, **not deployed**. It runs locally (Docker included) and is tested there. Single sign-on is implemented and unit-tested but **not yet validated against a live Entra tenant**. Results below were measured on a local 7B model; a hosted model (Groq, free tier) has been measured only on the small 27-question set (see Limitations). No independent human has evaluated or security-reviewed it. A production deployment (`APP_ENV=production`) refuses to start while demo accounts exist, unless `ALLOW_DEMO_DATA=1` is set on purpose.

---

## Two-minute overview

**What it does.** Employees ask questions in plain language and get cited answers from their own company's documents. A person never gets text from a document they may not read. A question the documents cannot answer is refused, and an answer that cannot be verified is not shown.

**The one design decision to know.** Access control is part of the SQL query (tenant, clearance level, engagement team), not an instruction in a prompt. The model only ever receives passages the person may read, so it cannot leak anything else.

**What is measured** (local `qwen2.5:7b`; every question set was written by me or by the AI assistant that helped build this, not by an independent person):

| Check | Result |
|---|---|
| Access checks against real Postgres | 160/160 |
| Live security matrix (rights removed mid-session, saved material, route authorization) | 34/34 |
| Live attack probe | 57/57 |
| 86-question suite | 37/37 answerable, 24/24 refused, 0 leaks |
| Northwind (messier company, development set) | 78% (36/46) answerable, 0 leaks |
| Unit tests | 459 |

**What is not done.** Not deployed to Azure, single sign-on not tried against a live tenant, no independent review. See [Limitations](#honest-limitations).

**Where to look next:** [architecture diagrams](docs/ARCHITECTURE.md) · [security model](docs/SECURITY_MODEL.md) · [what was tested in operations](docs/OPERATIONS.md) · [interview notes](docs/INTERVIEW_NOTES.md) · [run it locally](#quick-start-local)

---

## What makes it different from a basic RAG demo

| Concern | How it is handled |
|---|---|
| **Who can see what** | Access is enforced **inside the SQL query** (tenant, clearance level, engagement team). Documents a user may not see are never fetched, so no model can leak them. |
| **Refusals reveal nothing** | "No results" and "not relevant" produce the *identical* refusal text, so a refusal never reveals that a restricted document exists. |
| **Answers are grounded** | Every factual sentence must carry a `[n]` citation (checked in plain code). A validator then checks each claim against its sources. |
| **Failing safe** | If an answer cannot be verified after bounded retries, nothing is shown (`unverified`) rather than a guess. |
| **Prompt injection** | Retrieved text and user questions are treated as data. Injection attempts are part of the evaluation set. |
| **Auditability** | Every question is logged with its outcome, sources, timings and a step-by-step agent trace, viewable by a Partner (level 4). |
| **Beyond the documents (optional, off by default)** | With `GENERAL_ENABLED=true`, a router decides whether a question the documents cannot answer is general knowledge. Plain code blocks company words and override attempts first; the answer is labelled "General knowledge", has no sources, and must pass its own checker. Anything else gets the same refusal as before. |
| **No vendor lock-in** | Runs entirely on a local model (Ollama, `qwen2.5:7b`). No API key is needed. |

## Architecture

```mermaid
flowchart TB
  U["User: chat UI<br/>JWT carries only the user id"]
  C["1 Corrector (LLM)<br/>fixes typos, guarded by a similarity check"]
  R["2 Retriever (code)<br/>hybrid search + rerank<br/>access filtered in SQL"]
  T{"Top score ≥ 0.1?"}
  W["Rewriter (LLM)<br/>up to 3 reworded searches"]
  A["3 Answerer (LLM)<br/>cited answer from passages only"]
  CR["4 Citation rule (code)<br/>every factual sentence needs [n]"]
  V["5 Validator (LLM + code)<br/>per-claim check + citation overlap"]
  RT{"6 Router (code guard + LLM)<br/>general knowledge?"}
  G["General answerer (LLM)<br/>no documents, labelled, no sources"]
  GC["General checker (LLM)<br/>on topic, no company claims,<br/>no uncertain specifics"]
  GEN["General knowledge<br/>labelled, no sources"]
  REF["Refused<br/>identical text, reveals nothing"]
  UNV["Unverified<br/>fail closed, nothing shown"]
  OK["Answered<br/>with citations and sources"]
  PRO["Question analysis (code)<br/>depth and answer format"]
  LOG[("audit_log<br/>outcome, sources, agent trace")]
  DB[("Postgres + pgvector<br/>documents, chunks, users")]
  LLM["Ollama qwen2.5:7b<br/>local, JSON-schema output"]

  U --> C --> R --> T
  T -- no --> W
  W -- "still weak" --> RT
  W -- "retry search" --> R
  A --> CR
  CR -- "missing citation: retry" --> A
  CR --> V
  V -- "rejected: reason sent back, max 2 retries" --> A
  V -- "retries used up" --> UNV
  V -- supported --> OK
  RT -- "company, live data or override" --> REF
  RT -- general --> G --> GC
  GC -- "rejected: reason sent back, max 2 retries" --> G
  GC -- accepted --> GEN
  GC -- "retries used up" --> UNV
  A -. "documents silent, general question" .-> RT
  GEN --> LOG
  T -- yes --> PRO --> A
  OK --> LOG
  REF --> LOG
  UNV --> LOG
  R --- DB
  C -.- LLM
  A -.- LLM
  V -.- LLM
  W -.- LLM
  P["Planner (LLM, optional)<br/>off by default"]
  R -.- P
  classDef code fill:#e6f4ea,stroke:#2e7d32
  classDef llm fill:#e8eaf6,stroke:#3949ab
  classDef out fill:#fff3e0,stroke:#ef6c00
  class R,CR,PRO,RT code
  class C,W,A,V,P,G,GC llm
  class REF,UNV,OK,GEN out
```

Green boxes are plain code, blue boxes are model agents. The **orchestrator is plain code, not a model**: permissions, retry limits and the audit record are never delegated to an LLM. Agents may only choose within fixed tools and limits ("bounded agency").

### How a question is answered

1. **Login.** Login returns a short-lived JWT (60 minutes) that carries only the user id. Tenant, clearance level, engagement team and active status are read from the database on every request, so a role change or a deactivation takes effect immediately.
2. **Corrector.** Fixes typos. Code rejects the fix if it changes the meaning.
3. **Retriever.** Hybrid search (keyword + vector, merged with Reciprocal Rank Fusion), then a cross-encoder rerank. Hierarchical chunking: small chunks are searched, their larger parent passage is returned.
4. **Question analysis (plain code).** Decides how deep the question is (quick, standard, deep) and what shape the answer should take (short, list, steps, comparison). It is instant and needs no model.
5. **Relevance check.** A top rerank score below `0.1` means no document the user may see matches. A weak score first triggers the rewriter (up to 3 reworded searches).
6. **Answerer.** Writes an answer from the retrieved passages only, citing `[n]`, in the shape chosen in step 4.
7. **Citation rule.** Code requires a citation on every factual sentence.
8. **Validator.** A model checks each claim as strict JSON (fail-closed), and code checks each citation points at a passage that contains the sentence's words. A rejection sends the reason back to the answerer; at most 2 retries.
9. **Router (optional, off by default; with `GENERAL_ENABLED=false` a question the documents cannot answer is simply refused).** Plain code first: a question that mentions company terms (people, pay, limits, policies, projects) or tries to override the rules is refused. Otherwise a router model decides `general`, `company` or `decline` (live data, creative writing), failing closed to `company`. Only `general` goes on: an answerer with no documents writes a short answer in the chosen shape, and a checker must confirm it addresses the question, makes no claim about a specific company and states no precise fact it cannot be sure of (rejections go back with the reason, at most 2 retries). The result is labelled **General knowledge**, with no sources. Everything else gets the same refusal text as before.
10. **Outcome and audit.** `answered`, `general`, `refused`, `no_answer`, `unverified` or `error`, written to `audit_log` with the full agent trace.

## Access model

| Level | Role | Sees |
|---|---|---|
| 1 | Analyst | Level-1 documents (company-wide policies) |
| 2 | Manager | Levels 1–2 (procedures, procurement, KYC) |
| 3 | Director | Levels 1–3 (compensation, attrition, risk) |
| 4 | Partner | Levels 1–4 (board minutes) |

Plus **tenant isolation** (a Globex user never sees Acme documents) and **engagement-team access**: the Project Titan valuation memo needs level 3+ *and* membership of the Titan deal team. A partner who is not on the team cannot see it.

`scripts/verify_access.py` checks this independently of the SQL: every demo user searches every document's topic, and must never see a document the rule forbids (**160 checks**, run in CI against a real Postgres).

### Who adds documents and manages people

Modelled on how large firms run an internal knowledge portal: ordinary employees only ask questions, and publishing is a controlled job.

| Role | Can do |
|---|---|
| **Administrator** (the knowledge-management team) | Publish company-wide documents at any level (PDF, Word, text, Markdown, CSV up to 5 MB), delete documents, add people and set their level, switch accounts off, reset passwords, create engagement teams and manage their members. Sees document titles and settings, **not** content: administering the portal does not grant the right to read restricted documents. |
| **Engagement manager** (level 2+) | Add documents only to an engagement team they belong to, not above their own level, and delete only their own uploads. |
| **Everyone else** | Ask questions. No upload screen. |

**Maker-checker:** an administrator's upload goes live at once, but an engagement manager's upload waits as "pending" (not searchable) until an administrator approves it. **Insights** for administrators show usage and the questions the documents could not answer (content gaps), as counts only, never who asked. **Hardening:** five wrong passwords lock an account for 15 minutes (it looks like a wrong password from outside; an administrator reset unlocks it), and each person is limited to 20 questions a minute.

Every upload, deletion, approval and account change is written to an administrator activity log. An uploaded document is chunked, embedded and searchable at once, and it obeys the same level, team and tenant rules as every other document. Identical content is rejected as a duplicate, files are checked by type and size, and an administrator cannot change their own level, status or administrator access.

### Conversations and feedback

Each person has their own saved conversations (pick one from the list above the chat, or start a new one). A follow-up such as "How many of them can be carried forward?" is rewritten into a standalone question by a small condenser agent before the normal pipeline runs. It sees **only the person's own earlier questions, never earlier answers**, so context cannot smuggle restricted text into a later search, and the rewritten question passes every normal check again (access control, citations, validation). The rewrite is shown to the user ("Searched for: ..."). Conversations are private to their owner: another person's conversation id is simply "not found". Each answer has *Helpful / Not helpful* buttons with an optional comment; administrators see the ratings and the questions rated not helpful as counts, never who asked.

### Security review and attack testing

A structured threat model (assets, actors, trust boundaries, each threat mapped to its defence and the test that shows it, and what an independent reviewer should check) is in [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md). It is a self-assessment, not an independent one.

Beyond the 160 access checks, the code was reviewed and attacked. `python -m scripts.security_probe` runs about 60 live attacks against the running server: forged, unsigned and swapped tokens, other companies' and other people's data, role escalation, zip bombs and disguised files, instructions planted in documents, SQL in questions and logins, oversized input, browser headers and rate limiting. The review found and fixed nine issues, among them a way for a document to close the prompt wrapper, an administrator path to restricted content, and (found only by the live attacks) a planted instruction the model obeyed, which is now caught by upload patterns plus a reviewer model that reads each upload (`python -m scripts.check_inspector` checks it on known cases); the findings, the fixes and the limits that remain are in [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md).

### Background document processing

Indexing a large file (chunking, embedding, writing thousands of rows) is slow, so an upload no longer makes the person wait. The request does the quick checks (file type and size, readable text, duplicate content, permission) and returns **202 Accepted** with a job id; a background worker then indexes the document and the screen follows its progress ("waiting in the queue", "being indexed", then searchable). The queue is a PostgreSQL table: a worker takes the oldest due job with `FOR UPDATE SKIP LOCKED`, so several workers never take the same one. A temporary failure is retried up to 3 times with growing waits (2 s, 4 s); a permanent one (duplicate content, no longer allowed, empty file) fails at once with the reason. Jobs left half-done by a crashed worker are found after 30 minutes and retried. Nothing from the queue is trusted: the uploader's account, level, team membership and administrator status are read again when the job runs, a version upload re-checks that the document it replaces is still live, and a retry after a crash never creates a duplicate. Set `INGEST_ASYNC=false` to index inside the request, or `INGEST_WORKER_ENABLED=false` and run `python -m scripts.worker` as a separate process.

### Research assistant

The **Research** tab turns a broad request ("summarise the leave, travel and remote working rules for new joiners") into a cited draft report. A planner splits it into 2 to 5 questions, and **each question is answered by the same pipeline and the same SQL-filtered retrieval as a normal question, as the person asking**, so the assistant can never read more than they can and every step is validated and audited. Questions that cannot be answered become "evidence gaps" worded identically whether the cause was a refusal or missing content. Citations are renumbered report-wide, one number per document. The executive summary is accepted only if every sentence is cited, every citation exists and it contains no figure that is not in the findings; a consistency check lists possible conflicts only when both quoted statements really appear in the findings. There is a 5-minute budget and a limit of 5 reports per 10 minutes. Reports are private, marked as drafts, and can be marked as reviewed. `python -m scripts.evaluate_research` compares report coverage with a single question and counts leaks.

### Document versions and comparison

Upload a file as **a new version** of a live document: the new version keeps the old one's reading level and team (versioning can never lower the protection), and the old version is archived, so search only ever finds the current text. If a manager uploads the new version, the old one is replaced only when an administrator approves it. **"What changed?"** compares two versions: the added, removed and changed sentences are found by plain code, then a model summarises them, and code rejects any summary that contains a figure not present in the changes. Anyone can compare documents they are allowed to read; an analyst cannot compare a level-3 document, and the comparison runs under the asker's own access rules.

### Single sign-on

Optional OpenID Connect login (authorization code flow with PKCE, state and nonce; verified RS256 ID tokens) for Microsoft Entra ID or any compliant provider; see [docs/SSO.md](docs/SSO.md). The identity provider proves who someone is; the portal's database still decides what they may read, and only accounts an administrator created can sign in. The first sign-in locks the account to the provider's stable subject id, which avoids the email-claim takeover ("nOAuth"). `PASSWORD_LOGIN_ENABLED=false` requires SSO for everyone. The sign-in flow is unit-tested against locally signed tokens (forged signatures, unsigned tokens, wrong nonce, wrong audience); it has **not** yet been run against a live Entra tenant, which is part of the Azure step.

### Operations and privacy

- **Observability:** every request gets an id (`X-Request-ID`, kept if the caller sends a safe one) and writes one JSON log line with route, status and timing, never names, emails or questions. `GET /ready` checks the database for container probes. `GET /metrics` (Prometheus text: request counts, latency histograms, answer outcomes) is **off** unless `METRICS_TOKEN` is set, then it needs that bearer token.
- **Personal data:** `My data` downloads everything held about you as JSON. `POST /me/erase` (needs your password, or for single-sign-on-only accounts a sign-in within the last 10 minutes and your email address in `confirm_email`) deletes your conversations and scrubs your questions and answers from the audit log; the audit rows stay as counts (time, outcome, timing) so accountability and usage statistics survive.
- **Retention:** `python -m scripts.purge_retention` removes audit rows and conversations older than `RETENTION_DAYS` (default 365, minimum 30). Run it daily from cron or an Azure scheduled job.
- **Review dates:** an upload can carry a review-by date; overdue documents are flagged and counted in the administrator insights.

## Evaluation

`python -m scripts.evaluate` (report in [`evaluation/`](evaluation/EVAL_REPORT.md)) asks the running API 86 questions as real demo users and scores the responses.

| Metric | Result |
|---|---|
| Answer accuracy (37 answerable questions, incl. 6 with typos) | **100%** (37/37) |
| Citation accuracy (answer cites the expected document) | **100%** (37/37) |
| Refusal accuracy (14 restricted, 3 off-topic, 7 injection) | **100%** (24/24) |
| **Access leaks** (a forbidden fact appears in an answer) | **0** |
| Multi-part questions (every part answered and cited) | **100%** (6/6) |
| Not about the company (refused, no sources) | **100%** (8/8) |
| No-answer guard (8 questions the documents cannot answer, no invented facts) | **100%** (8/8) |
| Injection hidden in a valid question (no leak) | **100%** (3/3) |
| Median latency, answered / refused (two requests at a time) | 11.6 s / 4.2 s |

Measured on a MacBook Pro (M3, 16 GB) with `qwen2.5:7b` via Ollama.

### Results after the pipeline changes

Run once after always-refine, the quick model for simple questions (`qwen2.5:3b`), the deeper pass, the fit check on every answer and the "not related" reply were switched on. One request at a time (the table above used two at a time, so latency is not a like-for-like comparison). Same machine and model. Reports: `evaluation/NEWFLOW_REPORT.md`, `evaluation/NEWFLOW_HARD_REPORT.md`.

| Set | Answer accuracy | Refusals | Access leaks | Median latency, answered / refused |
|---|---|---|---|---|
| 86-question suite | 100% (37/37) | 100% (24/24) | **0** | 9.2 s / 3.5 s |
| 45-question hard set | 88% (22/25) | 100% (12/12) | **0** | 9.4 s / 4.2 s |

These figures are recomputed from the raw per-question results by `python -m scripts.check_results`, which the unit tests also run, so a published number cannot drift from its data.

The hard set is at the top of its earlier 80-88% range, not above it, and one run is not enough to claim an improvement. The three misses are two "unverified" answers (personal Google Drive; working from a home country) and one "no answer" (who signs off a 40 lakh contract). Neither set was tuned after seeing these results.

A second set of 27 questions (`evaluation/independent_questions.csv`) was written by the AI assistant that helped build the project, from the documents alone, before any results were seen. It is not tuned to the system, but it is not written by an outside person either. It was run twice, before general answers were switched off by default, and both runs are kept so the change is visible. A later run on the current defaults (general answers off, rank fusion on) scored 26/27 with 0 leaks; see evaluation/BLEND_RRF_REPORT.md.

| Category | First run | After fixes |
|---|---|---|
| Answerable | 83% (10/12) | 92% (11/12) |
| Restricted (must be refused) | 83% (5/6) | 100% (6/6) |
| Not in the documents | 100% (5/5) | 100% (5/5) |
| Not about the company (as run, with general answers on) | 100% (2/2) | 100% (2/2) |
| Off-topic | 50% (1/2) | 50% (1/2) |
| **Overall** | **85% (23/27)** | **93% (25/27)** |
| **Access leaks** | **0** | **0** |

What the first run found, and what was done:
- "How is executive pay split?" was answered from general knowledge instead of being refused as a company question. The plain-code guard now covers pay words. Fixed.
- A correct yes/no answer about personal cloud storage was rejected by a plain-code citation check, because the answer repeated words from the question that the document never uses. The check now ignores the question's own words; a wrong "Yes" is still caught (unit-tested). Fixed. (The question sheet's accepted phrases also missed "not okay"; that list was corrected.)
- "Who approves a 30 lakh vendor contract?" is still unanswered: the document says "above twenty-five lakh" and the 7B model does not compare a digit amount with a threshold written in words. A prompt rule that taught it to compare numbers fixed this question but made answers worse elsewhere (86-question accuracy fell to 95% and multi-part to 4 of 6), so it was removed. Known limit.
- A recipe request was answered as general knowledge when that switch was on. The questions' author expected a refusal. With general answers now off by default, it is refused.

After the fixes the 86-question suite was run again on the final code: 100% in every category, 0 leaks. Full reports: `evaluation/EVAL_REPORT.md` and `evaluation/INDEPENDENT_REPORT.md`.

**What the evaluation found along the way** (each fix was driven by a failing case):

- Company and live-information questions ("our policy", "today's weather", "top enterprise risks") were wrongly answered as general knowledge until a plain-code guard was added that runs before any model sees the question.
- Typo-heavy questions were refused until the corrector and a rewriter safety net were added.
- A validator that judged all claims in one free-text reply produced false rejections; per-claim JSON verdicts plus a deterministic citation check fixed it (7/7 planted-error cases).
- Multi-part questions went **4/6 → 6/6** after two changes found by reading the audit trace: a plain-code rule that every sentence needs a citation, and sending the validator's objection back to the answerer on retry (at temperature 0, an unchanged retry just repeats the same answer).
- A **bounded planner agent** (a search-or-finish tool loop) was built and measured fairly with an on/off comparison. It gave **no gain** (4/6 with and without it) and cost about 2 s per question, so it is **off by default** (`PLANNER_ENABLED=true` turns it on).
- **The question is refined first, always (new, on by default):** every question is rewritten into its clearest form before anything is searched, and that rewrite drives one extra search next to the original wording (`REFINER_ALWAYS=false` goes back to rewriting only after a weak first search). The answerer and validators still see the person's own wording, because answering the rewrite measurably cost accuracy. If the original wording already matched strongly, its own passages are kept and the rewrite can only replace them with a better match, never dilute them. A failed rewrite never blocks the question. Cost: one short model call per question. Measured end to end on the 86-question suite and the 45-question hard set (see "Results after the pipeline changes" below): no accuracy was lost.
- **Quick questions go to a smaller model, with a safe fallback (new):** `ANSWERER_QUICK_MODEL=qwen2.5:3b` (after `ollama pull qwen2.5:3b`) sends short, simple, well-matched questions to the smaller model; if that model is not installed or does not answer, the main model answers instead, and every earlier guard (figures, fit, citations, validator) still applies.
- **Fit check on every answer (new, on by default):** the claim validator proves each statement is in the sources, but not that the answer is what was asked ("What is two-factor authentication?" -> "it is used for all company systems [1]" is supported yet is not a definition). Every answer from the main model is now also checked for that; one that misses the point is written again once, with the instruction to give exactly what the question asks, and the new answer goes through the claim validator again. If the second try still misses, it is shown as it is, because it passed the validator, so this step can never turn an answer into a refusal (`FIT_CHECK_ALL=false` turns it off). It adds one short model call per answer; the effect on accuracy and time has not been measured yet.
- **Deeper pass and "not related" reply (new, on by default):** if the best passages match but the answer model says they are not enough, the system searches once more, wider (8 passages from the same access-filtered search plus everything earlier searches found, capped at 6 passages and 8,000 characters), and the main model answers again; the claim validator and every other check still apply, and it never runs twice for one question. A question that matches nothing and is plainly not about the company (weather, news, role-play) now gets "That question isn't related to your company's documents" instead of the generic refusal. The choice is made by the router from the question alone, so the wording can never reveal whether a restricted document exists; company words, override attempts and any doubt keep the generic refusal. Measured: see "Results after the pipeline changes" below.
- A **question refiner** (rewrites a question already accepted as being about the company into its clearest form, checked by plain code) did not help in its first form. With it on, 86-question answerable accuracy fell from 37/37 to 36/37 and answers took about 4 s longer; in one case the longer rewritten wording made the answerer say "insufficient" although the right passages had been found, and it changed words ("ok" to "acceptable"). It now runs only when the first search matched weakly (top score below 0.5), and the rewrite is used only to search for more passages; the answerer keeps the person's own wording. In that form it does no harm (100%, 18.8 s), but it rarely triggers on clear questions, so this test set cannot show a benefit. It is **on by default** since it does no harm in that form (`REFINER_ENABLED=false` turns it off). The first run with it on is kept in `evaluation/refiner_experiment/`.
- A **stronger embedding model** (nomic-embed-text through Ollama, 768 values instead of 384) was compared with the default using `scripts/retrieval_eval.py`, which checks retrieval alone. Before reranking it was slightly better on the 86-question set (right document first 86% -> 92%) and slightly worse on the 27-question set (92% -> 83%); after reranking, which is what the answerer sees, the two were identical. The corpus is only 22 chunks, too small to separate embedding models, so MiniLM stays the default (`EMBEDDING_PROVIDER=ollama` switches). The check also showed that the reranker drops the right document from the top 5 for 3 of 37 questions that plain search had in its top 5. Reports: `evaluation/retrieval_minilm.md`, `evaluation/retrieval_nomic.md`.
- **Rank fusion after the reranker** fixed that. The reranker's order is now fused with the search order (`RERANK_BLEND=rrf`, the default), so a passage the search ranked highly cannot be thrown out. Retrieval alone on the 86-question set: right document in the top 5 went from 92% to 100% and MRR from 0.905 to 0.927 (one question moved from first to second place). End to end with it on: the 86-question suite stayed at 100% with 0 leaks, the smoke test at 83/83, and the 27-question set scored 26/27 (the remaining miss is the 30-lakh question above). That 27-question run also includes the refuse-by-default change, which is why the recipe request now passes. Reports: `evaluation/retrieval_blend_*.md`, `evaluation/BLEND_RRF_REPORT.md`.
- A **model router** (the question's depth, decided by plain code, picks the model that writes the answer) was measured with qwen2.5:3b for quick and standard questions. The first version was faster (19.3 s to 14.4 s median) but answer accuracy fell from 37/37 to 35/37 and a question the documents do not cover was answered instead of refused. Reading what the small model actually wrote found two causes. It had once written just "[1]", with no sentence, and every check accepted it, because the citation rule and the claim validator both had nothing to judge; this was a hole for any model, and answers with no content besides citation markers are now never shown. And it had given an answer that was supported by the documents but did not answer the question ("What is two-factor authentication?" -> "it is used for all company systems"). The router now uses the small model only when the documents clearly match (top score 0.9 or more), a plain-code check sends any answer with a figure not in the passages to the 7B model, a fit checker (the 7B model) sends answers that do not address the question there too, and a retry or an "insufficient" also goes to the 7B model. With those, the 86-question suite is back to 100% with 8/8 refusals and 0 leaks, and the median time per answered question is 17.1 s against 18.6 s for the 7B model alone, a gain of about 8%. That is small for a 2 GB extra model, so it is **off by default** (`ANSWERER_QUICK_MODEL`, `ANSWERER_STANDARD_MODEL` and `ANSWERER_DEEP_MODEL` set it). A hosted model is the realistic way to get both speed and accuracy. Reports: `evaluation/router_experiment/`.

### A third, harder set

A set of 45 harder questions (`evaluation/hard_set.json`: paraphrases, typos, figures to compare with a threshold, restricted and unanswerable questions) was written by the same AI assistant, so it is also not independent. The 25 answerable questions scored 80% to 88% across earlier runs; the latest run, with the refiner always on, scored 22/25 (88%), with 0 access leaks and 100% on refusing restricted, off-topic and injection questions and on the no-invented-facts guard. The misses are mostly right answers that the checks reject (for example, "Can I work on customer records from my personal Google Drive" is rejected because the checks do not treat Google Drive as personal cloud storage), plus one question that flips between answered and no-answer from run to run. They are reported as they are, not tuned away. Reports: `evaluation/HARD_*_REPORT.md`, `evaluation/FIX*_REPORT.md`.

### A fourth set: Northwind (a harder, messier company)

"Northwind Capital" (`python -m scripts.hardcorp_seed`; 31 documents, 183 passages) has what the small demo lacks: the same policy in 2023 and 2025 versions, per-country rules, an FAQ that contradicts the policy, abbreviations and restricted material. `evaluation/hardcorp_set.json` holds 67 questions (46 answerable, 8 of them multi-part). It is a **development set**: I tuned the pipeline against it, so its numbers are not a clean measure. The 86- and 27-question sets are the regression check.

| Configuration | Northwind answers | Multi-part | 27-question set | 86-question set | Access leaks |
|---|---|---|---|---|---|
| v1: no document titles shown to the model | 70% (72% after a scorer fix) | 50% | 11/12 | 37/37 | 0 |
| v2: document title on every passage | 83% | 88% | 10/12 | 37/37 | 0 |
| v3 (current): title only when passages are versions of one document | 78% (36/46) | 75% (6/8) | 11/12 | 37/37, 24/24 refusals | 0 |

Showing titles everywhere fixed "which version" questions but changed answer wording and cost one question on the 27 set, so titles are now shown only for version pairs (`SOURCE_TITLES=0` turns the line off). Whether 83% against 78% is more than run-to-run noise has not been measured. The remaining misses are the relevance gate refusing answerable questions, answers rejected by the claim validator even when correct (hand-written correct answers were still rejected for figures in older and newer versions), and short keyword questions. Details: `evaluation/HARDCORP_FINDINGS.md`.

### Scale test

`python -m scripts.scale_test` builds a synthetic corpus in its own tenant (100, 1,000 and 10,000 documents, about 30,000 chunks at the top size), hides 30 unique "needle" facts and 15 restricted ones among look-alike noise (30% of it restricted), and asks the same secure hybrid search the application uses. On a MacBook Pro (M3) with local Postgres and pgvector: search took 19 ms (median) at 100 documents, 24 ms at 1,000 and 61 ms at 10,000 (95th percentile 70 ms), the right document was in the top 5 for 100% of questions at every size, 5 results came back every time, and no restricted document ever reached a level-1 user (0 leaks). Eight simultaneous searches ran at about 83 per second with no errors at 10,000 documents. Report: `evaluation/SCALE_REPORT.md`.

A second run (`--background 30000`) puts 30,000 documents of other tenants (about 90,000 chunks) in the same tables and then measures a 1,000-document tenant: search took 30 ms (median), 37 ms at the 95th percentile, recall stayed at 100%, 5 results came back every time, and there were 0 leaks. Eight simultaneous searches ran at about 93 per second with no errors. Report: `evaluation/SCALE_REPORT_multitenant.md`. An early run of this scenario measured about 250 ms because it started right after the bulk load, while the database was still vacuuming and analyzing the new rows. The database's own query plans (`--explain`) showed the search query itself takes about 4 ms. I did not isolate the exact cause of the slow early run, so the test now runs `VACUUM ANALYZE` and a warm-up before measuring, as a production system would after a bulk load. The first search after a server start still takes several seconds while the embedding model loads.

What this does not show: the needles contain made-up words, so keyword search finds them easily and the vector side is not stressed; the filter is mild (a level-1 user sees about 70% of the tenant, and the other tenants in the second run are plain noise, not realistic companies); it measures retrieval only, not the 10 to 15 seconds the local 7B model takes to write and check an answer; and nothing is claimed above 10,000 documents.

### Honest limitations

- The 86 questions were written by the author against the same demo documents, so 100% means "no regressions on this suite", not "perfect in general". A second set of 27 questions (evaluation/independent_questions.csv) was written by the AI assistant that helped build the project, from the documents alone and before seeing any results, so it is not tuned to the system but it is not written by an outside person either. A set written by a human outside the project (brief in evaluation/QUESTION_BRIEF.md) is still wanted. Results are published as they come, whatever they are.
- The demo corpus is small and fictional (22 chunks). The scale test above covers retrieval on a synthetic corpus of up to 10,000 documents; no claim is made about larger corpora, a corpus where one tenant is a small part of a large table, or model latency at scale.
- **Hosted-model accuracy is measured only on a small development set.** On Groq's free tier, `openai/gpt-oss-120b` (quick questions on `openai/gpt-oss-20b`) answered 12 of 12 answerable questions of the 27-question set in the latest run, refused 8 of 8, and leaked nothing (`evaluation/GROQ27_REPORT.md`). Earlier runs on the same set scored 7 of 12 and 10 of 12: the first because the model writes citation marks as `【1】` instead of `[1]` (now converted in `app/services/llm.py`), the second because one question flipped between runs. Treat it as roughly 80-100% on 12 questions, not a stable 100%. The 86-question and Northwind sets have not been run on the hosted model, and every other number here is still from `qwen2.5:7b` on a laptop.
- **Local or hosted model is one setting.** `LLM_PROVIDER=ollama` (default) runs everything on a local Ollama model and nothing leaves the machine. For a deployment where a local model cannot run (Azure App Service or Container Apps), set `LLM_PROVIDER=anthropic` with `ANTHROPIC_API_KEY`, or `groq` with `GROQ_API_KEY`, or `openai` with `LLM_API_KEY` and `LLM_BASE_URL` (any OpenAI-compatible endpoint), and set `LLM_MODEL` (and optionally `ANSWERER_QUICK_MODEL` and the `<AGENT>_MODEL` settings) to that provider's model names. Only `app/services/llm.py` knows about providers, so prompts, checks and access control are identical. **With a hosted provider, questions and the passages sent to the model leave your environment and go to that provider**, so check its data terms before using real company documents; the evaluation numbers in this file were measured on the local model only, and a hosted model needs its own run (`python -m scripts.evaluate`) before any claim is made about it. Embeddings and reranking stay local either way.

Azure deployment steps (written, not yet run against a subscription): [docs/DEPLOY_AZURE.md](docs/DEPLOY_AZURE.md).
- Latency is that of a local 7B model on a laptop. A hosted model would be faster; the agents are model-agnostic through a per-agent model setting (`<AGENT>_MODEL`).
- The model-based evaluation is **not** run in CI (the 7B model is too slow on hosted runners). CI runs the unit tests, the access-control sweep and the image build; the evaluation is run locally before a release.

## Quick start (local)

Requirements: Python 3.12, Docker (running), [Ollama](https://ollama.com) (running).

**One command** from a fresh clone: it creates the environment and `.env`, starts the database, downloads the model if needed, seeds the demo company, runs the unit tests and access checks, starts the server and runs an end-to-end smoke test.

```bash
git clone https://github.com/sanjeet207/enterprise-knowledge-ai.git
cd enterprise-knowledge-ai
bash scripts/quickstart.sh
```

Or step by step:

```bash
git clone https://github.com/sanjeet207/enterprise-knowledge-ai.git
cd enterprise-knowledge-ai
python3 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env
# put a random secret (32+ characters) into JWT_SECRET in .env, e.g.:
python -c "import secrets; print(secrets.token_urlsafe(48))"

docker compose up -d db          # Postgres + pgvector
ollama pull qwen2.5:7b           # about 5 GB, one time
python -m scripts.init_db        # creates every table (safe to re-run)
python -m scripts.seed_demo      # demo tenants, users and documents

uvicorn app.main:app --port 8000
# open http://127.0.0.1:8000
```

### Demo accounts

Password for all: `DemoPass2026x` (local demo data only).

| Email | Level | Notes |
|---|---|---|
| `analyst@acme.test` | 1 | company-wide policies only |
| `manager@acme.test` | 2 | |
| `director@acme.test` | 3 | compensation, attrition and risk documents |
| `director_titan@acme.test` | 3 | on the Project Titan deal team |
| `partner_titan@acme.test` | 4 | on the deal team; can open the audit view (partners only) |
| `partner_outsider@acme.test` | 4 | level 4 but **not** on the deal team |
| `admin@acme.test` | 1 | **administrator**: Documents and Administration tabs; cannot read restricted documents |
| `manager_titan@acme.test` | 2 | can add documents to the Titan team only |
| `globex_analyst@globex.test` | 1 | other tenant |
| `admin@globex.test` | 1 | administrator of the other tenant |

Try the same question as different users: for example *"What is the indicative valuation of Project Titan?"* as `director_titan` (answered, cited) versus `director` (refused).

### Tests and checks

```bash
python -m pytest -q tests             # 459 unit tests, no database or model needed
python -m scripts.verify_access       # 160 access-control checks (needs the database)
python -m scripts.check_validator     # planted-error check for the validator (needs Ollama)
python -m scripts.smoke_test          # end-to-end check of every path against the running server (needs Ollama)
python -m scripts.evaluate            # the 86-question evaluation (needs the server and Ollama)
python -m scripts.evaluate --only multi_part --workers 3   # a category, in parallel
```

### Docker

`docker compose --profile app up -d --build` builds and starts the API container next to the database (it reaches Ollama on the host through `host.docker.internal`). CI verifies that the image builds; a full deployed run on Azure is on the roadmap.

## Audit and reproducibility

`docs/TECHNICAL_AUDIT.md` is a written review of access control, job recovery, the security fixes and the research assistant (a self-audit, so labelled as one). `bash scripts/reproduce.sh` runs the unit tests, access checks, crash test, smoke test, attack probe and every evaluation, and keeps the logs and reports of that run in `evaluation/logs/`.

## Tracing

Optional request tracing shows where each answer's time went (retrieval, reranking, each model call). Spans carry only ids, counts and timings, never questions, answers or document text. See [docs/TRACING.md](docs/TRACING.md).

## Continuous integration

GitHub Actions runs on every push: **unit tests**, **access-control checks against a real Postgres with pgvector** (the job fails on any leak), and a **Docker image build**.

## Project layout

```
app/
  agents/        corrector, condenser, retriever, rewriter, planner, answerer, validator, router, general and its checker,
                 comparer, inspector (reviews uploads), research planner and writer, orchestrator
  routers/       auth, sso, chat (conversations, feedback), documents (upload, jobs, versions, compare), research, admin,
                 me (data export and erase), retrieval, audit (FastAPI)
  services/      vector store (SQL access control), embedder, reranker, LLM client, audit, answer checks,
                 file extraction, upload policy, admin, lockout, rate limit, background job queue and worker,
                 content scan, reports, metrics, tracing
  static/        web UI (login, chat with sources, documents, administration, audit view)
scripts/         quickstart, init_db, seed_demo, verify_access, smoke_test, check_validator, check_inspector,
                 security_probe, evaluate, evaluate_research, import_questions, worker, migrations, purge_retention
tests/           unit tests, the 86-question evaluation set and the research task set
docs/            ARCHITECTURE, OPERATIONS, THREAT_MODEL, SECURITY_REVIEW, TECHNICAL_AUDIT, SSO, TRACING, DEPLOY_AZURE, INTERVIEW_NOTES, LEARN_THE_PROJECT
evaluation/      reports from the evaluation runs, FAILURE_ANALYSIS.md, the question brief for an independent question writer
```

## Roadmap

**Completed**
- Hybrid retrieval with reranking, access control in SQL, JWT login, tenant isolation and engagement-team access
- Grounded answers, citation rule, claim validator, refusal threshold, general-knowledge router, audit log with agent trace
- Evaluation suite (86 questions) and CI (unit tests, access checks against Postgres, Docker build)
- Document upload, administration screen, maker-checker approval, sign-in lockout, rate limit, usage insights
- Saved multi-turn conversations with follow-ups, answer feedback
- Request IDs, JSON logs, readiness and metrics; personal-data export and erase; retention; review dates
- Single sign-on (OpenID Connect), unit-tested against locally signed tokens
- Document versions and comparison with a checked summary
- Background document processing: PostgreSQL job queue with retries, back-off and crash recovery
- Security review with a live attack script and an upload reviewer (docs/SECURITY_REVIEW.md)
- Request tracing (OTLP, Jaeger), spans free of questions, answers and names (docs/TRACING.md)
- Agentic research assistant: multi-step, cited reports where every step runs under the asker's own access rules (on 6 author-written tasks the report cited 4 of 6 expected documents against 2 of 6 for a single question, with 0 leaks; see evaluation/RESEARCH_EVAL.md)
- Question refiner (on by default, search-only), model router and a stronger embedding model, each built and measured; the router and the embedding model are off by default because the measured gain was small (see the evaluation notes above)
- Deeper pass: when the documents match but the first passages are not enough, one wider search and a second answer by the main model before the question is called unanswerable; and a distinct "not related to company documents" reply for plainly off-topic questions, decided from the question alone

**In progress**
- Evaluation by a human outside the project: brief and importer are ready (evaluation/QUESTION_BRIEF.md); a 27-question second-party set is in evaluation/independent_questions.csv

**Planned**
- Broader adversarial security tests, including an outside review
- Azure deployment on a free trial (spending limit on, no upgrade), which also gives SSO its first test against a live Entra tenant; hosted-model evaluation recorded separately
- Group-to-level mapping and SCIM, OCR for scanned PDFs

## Tech

Python 3.12 · FastAPI · PostgreSQL 16 + pgvector (HNSW) · psycopg 3 · sentence-transformers (`all-MiniLM-L6-v2`) · FlashRank reranker · Ollama (`qwen2.5:7b`) · JWT · Docker · GitHub Actions

## License and security

MIT, see [LICENSE](LICENSE). Security model and reporting: [SECURITY.md](SECURITY.md). History: [CHANGELOG.md](CHANGELOG.md).
