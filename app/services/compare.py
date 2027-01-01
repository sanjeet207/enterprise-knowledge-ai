"""Compare two documents sentence by sentence in plain code. The model only summarises what this finds."""
import difflib
import re
from collections import Counter, defaultdict
from typing import Dict, List

SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])")
WORD = re.compile(r"\w+")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
MIN_PAIR_SIMILARITY = 0.45
MAX_CHANGES = 60
MAX_SENTENCES = 12_000   # per document; beyond this the comparison itself would take minutes
FULL_PAIRING = 2_500     # blocks up to this many old x new sentences compare every pair
SHORTLIST = 5            # in larger blocks, each old sentence is compared only with the new ones sharing most of its rarer words
COMMON_WORD = 50         # a word in more new sentences than this says nothing about which one matches


class TooLarge(ValueError):
    """The documents are too long to compare. The message is safe to show."""


def split_sentences(text: str) -> List[str]:
    return [s.strip() for s in SENTENCE.split(" ".join((text or "").split())) if s.strip()]


def numbers(text: str) -> set:
    return {n.rstrip(".,") for n in NUMBER.findall(text or "")}


def _shortlister(sentences: List[str]):
    """Finds the few sentences worth comparing with a given one, so a large rewritten block takes seconds, not hours."""
    index = defaultdict(list)
    for j, sentence in enumerate(sentences):
        for word in set(WORD.findall(sentence)):
            index[word].append(j)

    def candidates(text: str, free) -> List[int]:
        shared = Counter()
        for word in set(WORD.findall(text)):
            places = index.get(word, ())
            if len(places) <= COMMON_WORD:
                shared.update(j for j in places if j in free)
        return [j for j, _ in sorted(shared.items(), key=lambda kv: (-kv[1], kv[0]))[:SHORTLIST]]

    return candidates


def _pair(old: List[str], new: List[str]) -> List[Dict[str, str]]:
    """Inside one replaced block, pair each old sentence with its most similar new one."""
    out, free = [], dict.fromkeys(range(len(new)))  # a dict keeps the order and removes in one step
    lowered = [s.lower() for s in new]
    candidates = _shortlister(lowered) if len(old) * len(new) > FULL_PAIRING else None
    for before in old:
        best, best_ratio = None, MIN_PAIR_SIMILARITY
        text = before.lower()
        for j in (candidates(text, free) if candidates else free):
            matcher = difflib.SequenceMatcher(None, text, lowered[j])
            # The first two are cheap upper bounds of ratio(), so skipping on them never changes the result.
            if matcher.real_quick_ratio() <= best_ratio or matcher.quick_ratio() <= best_ratio:
                continue
            ratio = matcher.ratio()
            if ratio > best_ratio:
                best, best_ratio = j, ratio
        if best is None:
            out.append({"type": "removed", "before": before, "after": ""})
        else:
            del free[best]
            out.append({"type": "changed", "before": before, "after": new[best]})
    out.extend({"type": "added", "before": "", "after": new[j]} for j in free)
    return out


def diff(old_text: str, new_text: str) -> Dict:
    a, b = split_sentences(old_text), split_sentences(new_text)
    if max(len(a), len(b)) > MAX_SENTENCES:
        raise TooLarge(f"These documents are too long to compare (limit {MAX_SENTENCES:,} sentences each).")
    changes, unchanged = [], 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            unchanged += i2 - i1
        elif op == "delete":
            changes += [{"type": "removed", "before": s, "after": ""} for s in a[i1:i2]]
        elif op == "insert":
            changes += [{"type": "added", "before": "", "after": s} for s in b[j1:j2]]
        else:
            changes += _pair(a[i1:i2], b[j1:j2])
    return {"changes": changes[:MAX_CHANGES], "total_changes": len(changes), "unchanged": unchanged,
            "sentences": {"old": len(a), "new": len(b)}}


def changes_prompt(changes: List[Dict[str, str]]) -> str:
    lines = []
    for i, c in enumerate(changes, start=1):
        lines.append(f"{i}. {c['type'].upper()}\n   before: {c['before'] or '(none)'}\n   after: {c['after'] or '(none)'}")
    return "<changes>\n" + "\n".join(lines) + "\n</changes>"


def numbers_grounded(summary: str, changes: List[Dict[str, str]]) -> bool:
    """Every number in the summary must appear in the changes it describes (no invented figures)."""
    allowed = set()
    for c in changes:
        allowed |= numbers(c["before"]) | numbers(c["after"])
    return numbers(summary) <= allowed | {str(i) for i in range(1, len(changes) + 1)}
