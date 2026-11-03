"""Passo 2 (regole): segmenti -> blocchi puliti; appunti digitali -> paragrafi."""
from __future__ import annotations

import re

from ..config import Config
from ..context import Context
from ..models import Block, Note, Segment

_FILLERS = re.compile(r"\b(?:ehm+|uhm+|eh+|mmm+|ehh+)\b[,.]?\s*", re.I)
_REPEAT = re.compile(r"\b([^\W\d_]+)(\s+\1\b)+", re.I)


def clean_text(raw: str) -> str:
    t = _FILLERS.sub("", raw)
    t = _REPEAT.sub(r"\1", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([.!?]\s+)([a-zàèéìòù])", lambda m: m.group(1) + m.group(2).upper(), t)
    if t:
        t = t[0].upper() + t[1:]
        if t[-1] not in ".!?…":
            t += "."
    return t


def _needs_rewrite(raw: str, text: str, cfg: Config) -> bool:
    removed = 1 - len(text) / max(len(raw), 1)
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    longest = max((len(s.split()) for s in sentences), default=0)
    return removed > cfg.max_removed_ratio or longest > cfg.long_sentence_words


def build_blocks(segments: list[Segment], cfg: Config) -> list[Block]:
    groups: list[list[Segment]] = []
    cur: list[Segment] = []
    cur_len = 0
    for s in segments:
        text = s.text.strip()
        if not text:
            continue
        if cur:
            gap = s.start - cur[-1].end
            long_pause = gap > cfg.pause_s and cur_len >= cfg.min_block_chars
            too_long = cur_len + len(text) > cfg.max_block_chars and cur_len >= cfg.min_block_chars
            if long_pause or too_long:
                groups.append(cur)
                cur, cur_len = [], 0
        cur.append(s)
        cur_len += len(text) + 1
    if cur:
        groups.append(cur)

    blocks = []
    for n, g in enumerate(groups, start=1):
        raw = " ".join(s.text.strip() for s in g)
        text = clean_text(raw)
        blocks.append(Block(id=f"b{n:03d}", start=g[0].start, end=g[-1].end, raw=raw, text=text,
                            needs_rewrite=_needs_rewrite(raw, text, cfg)))
    return blocks


def load_notes(ctx: Context) -> list[Note]:
    paras: list[str] = []
    for p in sorted(ctx.lesson.input_dir.iterdir()):
        if p.suffix.lower() in {".md", ".txt"}:
            for chunk in re.split(r"\n\s*\n", p.read_text(encoding="utf-8")):
                chunk = re.sub(r"^#+\s*", "", chunk.strip())
                if chunk:
                    paras.append(chunk)
    return [Note(id=f"n{i:03d}", text=t) for i, t in enumerate(paras, start=1)]


def run(ctx: Context) -> None:
    segments = ctx.load("segments.json", Segment)
    ctx.save("blocks.json", build_blocks(segments, ctx.cfg))
    ctx.save("notes.json", load_notes(ctx))