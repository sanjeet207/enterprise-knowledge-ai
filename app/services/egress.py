"""What may be sent to a hosted language model.

With the default local model (Ollama) nothing leaves the machine and this module allows everything. With a hosted
provider (anthropic, groq, openai) every passage a model reads is sent to that company, so only documents at or below
HOSTED_LLM_MAX_LEVEL, and outside engagement teams unless HOSTED_LLM_ALLOW_TEAM_DOCS is set, may be sent.
The check fails closed: a passage whose level is unknown is treated as too sensitive.
"""
from app import config
from app.services import llm


def hosted() -> bool:
    return config.LLM_PROVIDER in llm.HOSTED


def allowed(level, engagement_id) -> bool:
    if not hosted():
        return True
    if not isinstance(level, int) or level > config.HOSTED_LLM_MAX_LEVEL:
        return False
    return not engagement_id or config.HOSTED_LLM_ALLOW_TEAM_DOCS


def filter_hits(hits: list) -> list:
    """Keep only the search results a hosted model may read."""
    if not hosted():
        return hits
    return [h for h in hits if allowed(h.get("classification_level"), h.get("engagement_id"))]
