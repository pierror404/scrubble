"""Passo 6 (regole + modello): segnala ciò che non è sicuro. Non corregge nulla."""
from __future__ import annotations

from ..context import Context
from ..models import Alignment, Block, CheckReport, Flag, Note, Slide
from ..utils.text import fmt_time, negations, numbers


def run(ctx: Context) -> None:
    cfg = ctx.cfg
    blocks = ctx.load("blocks_final.json", Block)
    slides = ctx.load("slides.json", Slide)
    notes = ctx.load("notes.json", Note)
    align = ctx.load("alignment.json", Alignment)
    flags: list[Flag] = []

    for b in blocks:
        ref = f"{b.id} {fmt_time(b.start)}"
        if b.rewrite_rejected:
            flags.append(Flag(kind="rewrite_rejected", ref=ref, detail="Riformulazione scartata: si usa il testo ripulito."))
        if b.rewritten:
            if numbers(b.text) != numbers(b.rewritten):
                flags.append(Flag(kind="numbers_changed", ref=ref, detail="I numeri non coincidono con la fonte."))
            if negations(b.text) != negations(b.rewritten):
                flags.append(Flag(kind="negation_changed", ref=ref, detail="Le negazioni non coincidono con la fonte."))
            score = ctx.ad.checker.support(b.text, b.rewritten)
            if score < cfg.min_support:
                flags.append(Flag(kind="unsupported", ref=ref, detail=f"Supporto basso ({score:.2f})."))

    for s in slides:
        a = align.slide_anchor.get(s.index)
        if s.image and a and (a.interpolated or a.confidence < cfg.min_confidence):
            flags.append(Flag(kind="image_uncertain", ref=f"slide {s.index}",
                              detail=f"Posizione incerta (confidenza {a.confidence:.2f})."))

    if not blocks:
        flags.append(Flag(kind="missing_source", ref="registrazione", detail="Manca la registrazione: libro incompleto."))
    if not notes:
        flags.append(Flag(kind="missing_source", ref="appunti", detail="Mancano gli appunti."))
    if not slides:
        flags.append(Flag(kind="missing_source", ref="slide", detail="Mancano le slide."))

    stats = {"blocks": len(blocks), "rewritten": sum(1 for b in blocks if b.rewritten),
             "slides": len(slides), "flags": len(flags)}
    ctx.save("check.json", CheckReport(flags=flags, stats=stats))