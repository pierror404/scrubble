"""Passo 4 (embedding + algoritmo): abbina blocchi e appunti alle slide, rispettando l'ordine."""
from __future__ import annotations

import numpy as np

from ..context import Context
from ..models import Alignment, Block, Note, Slide, SlideAnchor


def monotonic_assign(S: np.ndarray, jump_penalty: float) -> list[int]:
    """Assegna a ogni blocco una slide, con indici che non diminuiscono mai (programmazione dinamica)."""
    B, K = S.shape
    dp = np.full((B, K), -1e18)
    back = np.zeros((B, K), dtype=int)
    dp[0] = S[0]
    for i in range(1, B):
        for j in range(K):
            ks = np.arange(j + 1)
            cand = dp[i - 1, : j + 1] - jump_penalty * (j - ks)
            k = int(np.argmax(cand))
            dp[i, j] = S[i, j] + cand[k]
            back[i, j] = k
    j = int(np.argmax(dp[-1]))
    path = [j]
    for i in range(B - 1, 0, -1):
        j = int(back[i, j])
        path.append(j)
    return path[::-1]


def run(ctx: Context) -> None:
    blocks = ctx.load("blocks.json", Block)
    slides = ctx.load("slides.json", Slide)
    notes = ctx.load("notes.json", Note)
    align = Alignment()
    if not slides:
        ctx.save("alignment.json", align)
        return

    emb = ctx.ad.embedder
    S_vec = emb.embed([(s.title + "\n" + s.text)[:1000] or f"Slide {s.index}" for s in slides])

    if blocks:
        B_vec = emb.embed([b.text for b in blocks])
        S = B_vec @ S_vec.T
        path = monotonic_assign(S, ctx.cfg.jump_penalty)
        for b, j in zip(blocks, path):
            align.block_to_slide[b.id] = slides[j].index
        conf: dict[int, float] = {}
        for j, s in enumerate(slides):
            idxs = [i for i, p in enumerate(path) if p == j]
            if idxs:
                conf[s.index] = float(np.mean([S[i, j] for i in idxs]))
                align.slide_anchor[s.index] = SlideAnchor(block_id=blocks[idxs[0]].id, confidence=conf[s.index])
        # slide senza blocchi (per esempio solo figure): posizione tra le slide vicine
        anchored = sorted(conf)
        for s in slides:
            if s.index in align.slide_anchor:
                continue
            nxt = next((a for a in anchored if a > s.index), None)
            prv = next((a for a in reversed(anchored) if a < s.index), None)
            if nxt is not None:
                block_id = align.slide_anchor[nxt].block_id
            else:
                block_id = blocks[-1].id
            c = min(conf[prv], conf[nxt]) if prv is not None and nxt is not None else 0.0
            align.slide_anchor[s.index] = SlideAnchor(block_id=block_id, confidence=c, interpolated=True)

    if notes:
        N_vec = emb.embed([n.text for n in notes])
        best = np.argmax(N_vec @ S_vec.T, axis=1)
        for n, j in zip(notes, best):
            align.note_to_slide[n.id] = slides[int(j)].index

    ctx.save("alignment.json", align)