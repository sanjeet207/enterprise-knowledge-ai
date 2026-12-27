# What is sent to the language model

The default setup runs the model locally (Ollama), so nothing leaves the machine. Search models (embedding and reranking)
also run locally. If `LLM_PROVIDER` is `anthropic`, `groq` or `openai`, the text below is sent to that provider.

| Step | What the model receives | When |
|---|---|---|
| Typo fix, router, refiner, rewriter | The person's question only | Every question |
| Planner | The question, plus the title and first 110 characters of up to 3 allowed results per search | Every question |
| Answerer | The question and up to 5 allowed passages (2,000 characters each) | When a passage matches |
| Validator, fit check | The question, the draft answer and the same passages | When an answer is drafted |
| Follow-up condenser | The person's earlier questions in the same conversation | Follow-up questions |
| Upload inspector | The whole text of an uploaded document, in 150-word pieces | At upload, before approval |
| Compare summary | The list of sentence changes between two documents | When a person compares versions |
| Research report | Answers already produced by the steps above | Research requests |

Passages are chosen by the SQL access filter first (company, reading level, team membership), so a model never receives
text the asker may not read. See SECURITY_MODEL.md.

## Limits for a hosted model

Because the provider is a third party, hosted use adds a second filter (`app/services/egress.py`):

- `HOSTED_LLM_MAX_LEVEL` (default 1): only text from documents at or below this level is sent.
- `HOSTED_LLM_ALLOW_TEAM_DOCS` (default false): documents that belong to an engagement team are not sent.
- A passage with an unknown level is not sent.
- A document above the limit is not sent to the upload inspector either. It is held for a person to read.
- The compare summary is switched off for such documents. The list of changes is still shown.

Questions are always sent to the provider, so people must not type client secrets into them. The audit view shows step
names and timings only, never answer text.

## Not covered

The provider's own retention and training terms are outside this code. Use a provider with zero-retention terms and a
signed data-processing agreement before putting real client data through a hosted model.
