"""One person's search or comparison must not stop the server from answering everyone else."""
import asyncio
import random
import threading
import time

import pytest
from fastapi import HTTPException

from app.agents import corrector, orchestrator
from app.routers import chat, documents
from app.services import compare, versions
from app.services.users import User

U = User("11111111-1111-1111-1111-111111111111", "t", "a@b.test", 1, True)


def test_search_and_audit_run_off_the_event_loop(monkeypatch):
    seen = {}

    async def same(q):
        return q

    class Retriever:
        def run(self, *args):
            seen["search"] = threading.get_ident()
            return []

    async def refuse(*args, **kwargs):
        return False

    monkeypatch.setattr(corrector, "run", same)
    monkeypatch.setattr(orchestrator, "off_topic", refuse)
    monkeypatch.setattr(orchestrator.config, "REFINER_ENABLED", False)
    monkeypatch.setattr(orchestrator.config, "PLANNER_ENABLED", False)
    monkeypatch.setattr(orchestrator.config, "GENERAL_ENABLED", False)
    monkeypatch.setattr(orchestrator.rewriter, "run", lambda q: asyncio.sleep(0, result=[]))
    monkeypatch.setattr(orchestrator.audit, "log_event", lambda *a: seen.__setitem__("audit", threading.get_ident()))

    async def main():
        await orchestrator.answer_question(U, "a question", 3, Retriever())
        return threading.get_ident()

    loop_thread = asyncio.run(main())
    assert seen["search"] != loop_thread and seen["audit"] != loop_thread


@pytest.fixture
def readable(monkeypatch):
    monkeypatch.setattr(chat.limiter, "allow", lambda key: True)
    monkeypatch.setattr(versions, "readable_text", lambda user, d: {"title": "T", "version": 1, "text": "Same text."})
    monkeypatch.setattr(versions, "info", lambda tenant, d: {"level": 1, "engagement_id": None})
    return documents.CompareRequest(document_a=U.id, document_b=U.id)


def test_comparison_runs_off_the_event_loop(readable, monkeypatch):
    seen, real = {}, compare.diff
    monkeypatch.setattr(compare, "diff", lambda a, b: seen.__setitem__("t", threading.get_ident()) or real(a, b))

    async def main():
        return threading.get_ident(), await documents.compare_documents(readable, U)

    loop_thread, result = asyncio.run(main())
    assert seen["t"] != loop_thread and result["total_changes"] == 0


def test_documents_too_long_to_compare_are_refused_clearly(readable, monkeypatch):
    monkeypatch.setattr(compare, "MAX_SENTENCES", 0)
    with pytest.raises(HTTPException) as err:
        asyncio.run(documents.compare_documents(readable, U))
    assert err.value.status_code == 422 and "too long to compare" in err.value.detail


def test_two_large_unrelated_documents_compare_quickly():
    rnd = random.Random(1)
    words = [f"word{i}" for i in range(3000)]

    def doc():
        return " ".join("The " + " ".join(rnd.choices(words, k=12)) + "." for _ in range(400))

    started = time.perf_counter()
    result = compare.diff(doc(), doc())  # took about a minute before
    assert time.perf_counter() - started < 10 and result["total_changes"] >= 400


def test_edited_sentences_are_still_paired_in_a_large_rewritten_block():
    old = " ".join(f"Rule {i} covers topic{i} and allows {i} days of leave." for i in range(200))
    new = " ".join(f"Rule {i} covers topic{i} and allows {i + 5} days of leave." for i in range(200))
    result = compare.diff(old, new)
    assert result["total_changes"] == 200
    for change in result["changes"]:
        assert change["type"] == "changed" and change["before"].split()[:4] == change["after"].split()[:4]
