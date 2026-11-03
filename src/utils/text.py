from __future__ import annotations

import re

_SPECIAL = set("\\#$*_`<>@[]~/")


def esc_typst(text: str) -> str:
    """Protegge i caratteri speciali del markup di Typst."""
    out = "".join("\\" + c if c in _SPECIAL else c for c in text)
    out = re.sub(r"^(\s*)([-+=])", r"\1\\\2", out, flags=re.M)      # liste, titoli
    out = re.sub(r"^(\s*)(\d+)\.", r"\1\2\\.", out, flags=re.M)      # "1." a inizio riga
    return out


_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_NEG = {"non", "mai", "nessun", "nessuno", "nessuna", "senza", "né", "neanche", "nemmeno"}


def numbers(text: str) -> list[str]:
    return sorted(_NUM.findall(text))


def negations(text: str) -> list[str]:
    words = re.findall(r"\w+", text.lower())
    return sorted(w for w in words if w in _NEG)


def tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"