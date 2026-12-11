"""Bounded JSON extraction/repair for model output (treated as untrusted text).

Steps (each deterministic, no evaluation of code): strip code fences -> take the first balanced
object/array -> normalize smart quotes -> drop trailing commas -> parse. If parsing still fails
the caller may ask the model for ONE repair pass; after that it fails with a clear error.
"""
from __future__ import annotations

import json
import re

MAX_INPUT = 200_000


class JSONRepairError(ValueError):
    pass


def _balanced(text: str, open_ch: str, close_ch: str) -> str | None:
    start = text.find(open_ch)
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
        start = text.find(open_ch, start + 1)
    return None


def extract_json(text: str, expect: str = "object"):
    if not isinstance(text, str):
        raise JSONRepairError("model output is not text")
    t = text[:MAX_INPUT].strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.IGNORECASE | re.MULTILINE)
    try:
        return json.loads(t)
    except ValueError:
        pass
    o, c = ("{", "}") if expect == "object" else ("[", "]")
    cand = _balanced(t, o, c) or _balanced(t, "{" if o == "[" else "[", "}" if c == "]" else "]")
    if cand is None:
        raise JSONRepairError("no JSON object found in model output")
    fixed = cand.replace("“", '"').replace("”", '"').replace("’", "'")
    fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
    try:
        return json.loads(fixed)
    except ValueError as e:
        raise JSONRepairError(f"invalid JSON after repair: {e}") from e
