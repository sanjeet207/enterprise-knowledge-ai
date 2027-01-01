# Changelog

## Unreleased

- Production start guard: with `APP_ENV=production` the server refuses to start while accounts on demo domains (`acme.test`, `northwind.test`, `example.test`) exist, unless `ALLOW_DEMO_DATA=1`.
- Northwind hard corpus and benchmark (67 questions). Passages show their document title only when retrieved passages are versions of one document (`SOURCE_TITLES`, on by default). Results and what was learned: evaluation/HARDCORP_FINDINGS.md.

- Saved conversations now respect access taken away later (security matrix finding M5). When a conversation is loaded or
  exported, an answer built on a document the person can no longer open is replaced by a notice and its sources are
  emptied. New answers store the document id with each source; older ones are matched by title and hidden if unsure.
  Matrix M5a and M5 are now pass/fail checks. Saved research reports follow the same rule: a finding that cites a closed document is hidden, and so are the summary and consistency notes (matrix M5c, M5r).

### Added
- Single sign-on can let the company directory decide access: Entra groups map to reading levels and the administrator flag on every sign-in (`OIDC_GROUP_LEVELS`, `OIDC_ADMIN_GROUP`), with optional account creation on first sign-in (`OIDC_AUTO_PROVISION`). No mapped group means no sign-in; an incomplete group list (overage) fails closed. See docs/SSO.md.

### Changed
- The reranker's order is fused with the search order by default (`RERANK_BLEND=rrf`; `none` restores the old behaviour). Retrieval check: right document in the top 5 92% -> 100% on the 86-question set; full evaluations unchanged or better. The relevance gate now uses the best rerank score among the kept passages.

### Security
- In production an administrator can no longer reach an engagement team's documents through another account: they cannot make administrators, reset the password of an administrator or a team member, or add someone whose password they set. Use the directory's administrator group, or `python -m scripts.manage_account` on the server. Run `python -m scripts.init_db` before starting this version: it adds a column the app needs.
- transformers 5.25.0 (CVE-2026-145808), with sentence-transformers 6.3.0 and huggingface_hub 2.5.0.

### Fixed
- First sign-in with Microsoft Entra works for accounts an administrator created, when the app registration sends the optional claims `email` and `xms_edov` (docs/SSO.md). Unconfirmed emails are still refused.
- "Erase my data" has a button, and the add-person form accepts an empty password for single-sign-on-only accounts. Errors when changing a team are shown.
- One search or document comparison no longer stops the server for everyone: searches, comparisons and database writes run outside the event loop, and comparing large rewritten documents takes seconds instead of minutes (limit 12,000 sentences per document).
- Search finds documents a person may read even when many restricted passages match the question more closely: when the vector index leaves too few results after the access filter, the same query runs again over everything the person may read. Re-run `python -m scripts.init_db` to add the new index that keeps this fast.
- Only one version of a document can be live. Approving a second replacement for the same version is refused (409), also when two administrators approve at the same moment.
- People who only use single sign-on can erase their data. Passwords over 72 bytes are refused with a message instead of causing a server error.
- A locked account can no longer be used to keep guessing the password through "change password" or "erase my data".
- Erasing your data also removes the text of your access requests, and your email on their decisions, from the change history.
- The Azure guide sets `HOSTED_LLM_MAX_LEVEL`, without which the server refuses to start, and `TRUSTED_PROXY`.
- The dependency scan stopped before scanning anything because `psycopg-pool` was not pinned; it is pinned now. `orjson`, which nothing used and which has known vulnerabilities, is removed.
- Security review of every route (docs/security/AUTHORIZATION_COVERAGE.md): the duplicate-content error no longer names a document the uploader cannot read, and an uploader who lost access to a document (level lowered or removed from its team) can no longer delete or re-version it. Live checks M15 to M22 cover approval, versions, compare, upload jobs, duplicates, deletion, and conversation delete and feedback.
- The digits shown next to number words were copied into answers (like twenty-five (25) lakh) and broke the citation overlap check; they are now stripped from every draft before any check or display.
- Found with a 45-question harder set (evaluation/hard_questions.csv): a Yes/No lead sentence with no citation, followed by a cited sentence, now shares that citation (it was rejected three times in a row); models are shown the digits next to number words in the passages (twenty-five (25) lakh), so 40 lakh can be compared with a threshold written in words; the refiner runs before a weak match is refused, and its rewrite may reword freely because it only drives the search.
- An answer made only of citation markers (like [1]) passed every check, because the citation rule and the claim validator both had nothing to judge. Such an answer is now treated as hollow: rewritten by the main model, else not shown.

### Added
- Fit checker (used on smaller-model answers): an answer that does not address the question sends it to the main model.
- Model router for answers: the question's depth (quick, standard, deep) can pick the answering model (`ANSWERER_QUICK_MODEL`, `ANSWERER_STANDARD_MODEL`, `ANSWERER_DEEP_MODEL`). Unset by default; measured with qwen2.5:3b: faster (19.3 s -> 14.4 s median) but answer accuracy 37/37 -> 35/37 and a weaker refusal of uncovered questions, so it stays off. The validator keeps its own model, and any retry or an "insufficient" from a smaller model goes to the main model.
- Embedding provider switch: `EMBEDDING_PROVIDER=ollama` serves embeddings (e.g. nomic-embed-text, bge-m3) from Ollama; `scripts/reindex_embeddings.py` re-embeds stored chunks without re-uploading; `scripts/retrieval_eval.py` measures retrieval alone (right document in the top results, MRR).
- Refiner agent (off by default, `REFINER_ENABLED=true`): after a question is accepted as being about the company, the model rewrites it into its clearest form; plain code rejects a rewrite that adds or drops a number, loses part of the question, or looks like an answer. A search with the refined wording is merged into the passages. Measured: no gain (86-question answerable 37/37 -> 36/37, +4 s per answer), so it stays off.

### Changed
- Questions not about the company are refused by default. `GENERAL_ENABLED` now defaults to false; smoke test and evaluation expect a refusal unless it is set to true.

### Added
- Technical self-audit (`docs/TECHNICAL_AUDIT.md`). Fixed: a worker killed mid-upload could leave half a document searchable and the retry reported it done (chunks are now written hidden and published in one statement); a slow worker could overwrite a job another worker owned. `scripts/crash_test.py` simulates the kill. `scripts/reproduce.sh` runs every check and saves logs to `evaluation/logs/`.
- Found by the second question set: pay questions are now treated as company questions (never answered from general knowledge); the citation check no longer penalises words the question itself used; one quick retry when the model server drops a request. `scripts/diagnose.py` shows every step for one question. A prompt rule for comparing amounts was tried and removed because it lowered accuracy.
- Independent evaluation kit: `evaluation/QUESTION_BRIEF.md` for a person who writes questions, a CSV template, `scripts/import_questions.py` (checks the sheet and builds the set), `scripts/export_documents.py`, and `evaluate --tag` for a separate report.
- Tracing: every request, model call, retrieval step and upload job becomes a span in a trace, sent as standard OTLP to Jaeger or any compatible backend (`app/tracing.py`, `docs/TRACING.md`, `docker-compose.tracing.yml`). Off by default. Spans never contain questions, answers, document text or names. `X-Trace-ID` header and `trace_id` in request logs.
- Security review and hardening: prompt-wrapper breakout fixed, zip/PDF bomb limits, administrator grant ceiling (`ADMIN_MAX_GRANT_LEVEL`), upload scan and reviewer model (`agents/inspector.py`, `INSPECT_UPLOADS`, `scripts/check_inspector.py`) for planted instructions, rate limit on search, browser security headers, `API_DOCS_ENABLED`. New `scripts/security_probe.py` (live attacks) and `docs/SECURITY_REVIEW.md`.
- Background document processing: uploads return 202 with a job id and are indexed by a worker (PostgreSQL job queue with SKIP LOCKED, retries with back-off, stuck-job recovery, permissions re-checked when the job runs, idempotent retries). `GET /documents/jobs`, `scripts/worker.py`, `INGEST_ASYNC`, `INGEST_WORKER_ENABLED`.
- Research assistant: a planner splits a broad request into questions, each answered under the asker's own access rules; cited, checked draft report with evidence gaps and possible inconsistencies; saved privately; included in data export and erase. `scripts/evaluate_research.py` and `tests/research_set.json`.
- Document versions (a new version inherits level and team and archives the old one) and a comparison of any two readable documents: changes found by code, summary checked for invented figures.
- Single sign-on (OpenID Connect with PKCE) for Entra ID and compatible providers, account linking by stable subject id, SSO-only accounts, `PASSWORD_LOGIN_ENABLED`. See docs/SSO.md.
- Observability: request ids, JSON request logs, `/ready`, token-protected `/metrics`.
- Data governance: personal data download and erase, retention purge script, document review dates with overdue counts.
- Saved multi-turn conversations with follow-up understanding (the condenser sees only the person's earlier questions) and Helpful / Not helpful feedback on answers, with ratings in administrator insights.
- Document upload (PDF, Word, text, Markdown, CSV) and an administration screen: people, levels, teams, documents, and an administrator activity log. Administrators publish company-wide documents; engagement managers add to their own team only.
- Administrator flag on users, separate from the reading level (`users.is_admin`, `admin_events` table). Run `python -m scripts.init_db` to upgrade an existing database.
- Demo accounts `admin@acme.test` and `admin@globex.test`.
- Maker-checker approval for uploads by engagement managers; sign-in lockout (5 failures, 15 minutes); per-person question limit; administrator insights (usage, content gaps).
- Smoke test grows to cover publishing rules.
- Question router: document questions go to retrieval; general questions are answered by the model and
  clearly labelled "General knowledge" with no sources; company, live-information and override questions are refused.
- Plain-code question analysis: answer depth (quick, standard, deep) and format (short, list, steps, compare).
- One-command setup (`scripts/quickstart.sh`) and an end-to-end smoke test (`scripts/smoke_test.py`, 17 checks).
- Persistent reranker model cache with self-healing and warm-up.
- LICENSE (MIT), SECURITY.md and this changelog.

### Changed
- Evaluation set grew from 80 to 86 questions; result 86/86 with 0 access leaks.
- Evaluation outputs moved to `evaluation/`.
- Unit tests: 189.
- `POST /documents/ingest` now follows the same publishing rules as an upload.

### Removed
- Unused API-key setting. The system runs on a local Ollama model.

## Earlier

- Hybrid search (vector + keyword, RRF) with reranking.
- Access control by tenant, level and engagement team; JWT login; audit log.
- Grounded answers with citations, per-claim validator, refusal threshold, bounded retries.
- CI: unit tests, access checks against Postgres + pgvector, Docker build.
