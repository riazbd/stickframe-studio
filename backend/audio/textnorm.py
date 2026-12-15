"""Spoken-word normalization shared by the script check and the aligner.

The script says "3:15", "2026", "40%" or "well-being"; the voice says words. Both the script and any transcript go
through the same function, so a comparison counts real differences, not spelling ones. Each normalized word keeps
the index of the display word it came from, so measured times can be put back on the words the captions show.
"""
from __future__ import annotations

import re

from .narration import strip_tags

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_ORD = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth",
        "twelve": "twelfth"}
FILLERS = {"um", "uh", "erm", "hmm", "mm", "ah"}


def int_words(n: int) -> list[str]:
    if n < 0:
        return ["minus"] + int_words(-n)
    if n < 20:
        return [_ONES[n]]
    if n < 100:
        return [_TENS[n // 10]] + ([_ONES[n % 10]] if n % 10 else [])
    if n < 1000:
        return [_ONES[n // 100], "hundred"] + (int_words(n % 100) if n % 100 else [])
    for size, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")):
        if n >= size:
            return int_words(n // size) + [name] + (int_words(n % size) if n % size else [])
    return [str(n)]


def year_words(n: int) -> list[str]:
    """1999 -> nineteen ninety nine; 2026 -> twenty twenty six; 2005 -> two thousand five; 1900 -> nineteen hundred."""
    if 2000 <= n <= 2009:
        return int_words(n)
    hi, lo = divmod(n, 100)
    if lo == 0:
        return int_words(hi) + ["hundred"]
    return int_words(hi) + (["oh"] + int_words(lo) if lo < 10 else int_words(lo))


def ordinal(words: list[str]) -> list[str]:
    last = words[-1]
    if last in _ORD:
        last = _ORD[last]
    elif last.endswith("y"):
        last = last[:-1] + "ieth"
    else:
        last = last + "th"
    return words[:-1] + [last]


_NUM = re.compile(r"^(\d+(?:,\d{3})*)(?:\.(\d+))?$")


def number_words(tok: str) -> list[str] | None:
    """Words for a numeric token, or None when it isn't one."""
    t = tok.lower()
    m = re.match(r"^(\d{1,2}):(\d{2})(am|pm)?$", t)
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(3)
        w = int_words(h) + (["o'clock"] if mi == 0 and not ap else [] if mi == 0
                            else (["oh"] + int_words(mi) if mi < 10 else int_words(mi)))
        return w + ([ap[0], ap[1]] if ap else [])
    m = re.match(r"^(\d+)(am|pm)$", t)
    if m:
        return int_words(int(m.group(1))) + [m.group(2)[0], m.group(2)[1]]
    m = re.match(r"^(\d+)(st|nd|rd|th)$", t)
    if m:
        return ordinal(int_words(int(m.group(1))))
    m = re.match(r"^(\d+)s$", t)                       # 1990s, 20s
    if m:
        n = int(m.group(1))
        w = year_words(n) if 1100 <= n <= 2099 else int_words(n)
        return w[:-1] + [w[-1][:-1] + "ies" if w[-1].endswith("y") else w[-1] + "s"]
    m = _NUM.match(t)
    if not m:
        return None
    whole = m.group(1).replace(",", "")
    n = int(whole)
    if m.group(2) is not None:
        return int_words(n) + ["point"] + [_ONES[int(d)] for d in m.group(2)]
    if len(whole) == 4 and "," not in m.group(1) and 1100 <= n <= 2099:
        return year_words(n)
    return int_words(n)


_SPLIT = re.compile(r"[\s—–/]+|(?<=[A-Za-z])-(?=[A-Za-z])")


def spoken_tokens(word: str) -> list[str]:
    """One display word -> the lower-case words a voice says for it (often one, sometimes none or several)."""
    w = word.replace("’", "'").replace("‘", "'")
    w = w.replace("&", " and ").replace("%", " percent ").replace("+", " plus ").replace("$", " dollar ")
    out: list[str] = []
    for part in _SPLIT.split(w):
        part = part.strip(".,!?;:\"()[]{}*_~`<>…").strip("'")
        if not part:
            continue
        nw = number_words(part)
        if nw is not None:
            out.extend(nw)
            continue
        m = re.match(r"^(\d[\d,.]*)([a-z]+)$", part.lower())  # 3x, 10k
        if m and number_words(m.group(1)):
            out.extend(number_words(m.group(1)) + [m.group(2)])
            continue
        clean = re.sub(r"[^a-z0-9']", " ", part.lower())
        for c in clean.split():
            c = c.strip("'")
            if not c:
                continue
            nw = number_words(c)
            out.extend(nw if nw is not None else [c])
    return out


def display_words(text: str) -> list[str]:
    """The words the captions show for a line (same split as captions.engine.word_timings)."""
    return strip_tags(text or "").split()


def normalize(text: str) -> tuple[list[str], list[int]]:
    """Text -> (spoken words, index of the display word each came from)."""
    toks: list[str] = []
    owner: list[int] = []
    for i, w in enumerate(display_words(text)):
        for t in spoken_tokens(w):
            toks.append(t)
            owner.append(i)
    return toks, owner


def words(text: str) -> list[str]:
    return normalize(text)[0]
