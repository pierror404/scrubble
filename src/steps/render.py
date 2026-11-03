"""Passo 7 (regole): genera il file Typst per il tuo template e compila il PDF.
Adatta le tre funzioni t_* alla sintassi del tuo template."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from ..context import Context
from ..models import Alignment, Block, Note, Plan, Slide
from ..utils.text import esc_typst as esc
from ..utils.text import fmt_time


# ---- Sintassi del template: modifica qui -------------------------------
def t_heading(level: int, title: str) -> str:
    return "=" * level + " " + esc(title)


def t_bold(escaped: str) -> str:
    return f"*{escaped}*"


def t_image(path: str, caption: str) -> str:
    return f'#figure(image("{path}", width: 80%), caption: [{esc(caption)}])'
# ------------------------------------------------------------------------


def paragraph(text: str, bold_terms: list[str]) -> str:
    t = esc(text)
    for term in sorted(bold_terms, key=len, reverse=True):
        e = esc(term)
        t = re.sub(rf"(?<!\w){re.escape(e)}(?!\w)", lambda m: t_bold(m.group(0)), t, count=1)
    return t


def _with_blocks(ctx: Context, plan: Plan, blocks: list[Block], slides: list[Slide],
                 notes: list[Note], align: Alignment) -> list[str]:
    cfg = ctx.cfg
    by_id = {b.id: b for b in blocks}
    sec_of = {bid: i for i, s in enumerate(plan.sections) for bid in s.block_ids}
    last = len(plan.sections) - 1
    placed: dict[str, list[Slide]] = {}
    deferred: dict[int, list[tuple[Slide, float]]] = {}
    for s in slides:
        if not s.image:
            continue
        a = align.slide_anchor.get(s.index)
        if a is None:
            deferred.setdefault(last, []).append((s, 0.0))
        elif a.confidence >= cfg.min_confidence:
            placed.setdefault(a.block_id, []).append(s)
        else:
            deferred.setdefault(sec_of.get(a.block_id, last), []).append((s, a.confidence))

    lines: list[str] = []
    for si, sec in enumerate(plan.sections):
        lines += [t_heading(2, sec.title), ""]
        slides_here = {align.block_to_slide.get(i) for i in sec.block_ids}
        for bid in sec.block_ids:
            for s in placed.get(bid, []):
                lines += [t_image(s.image, f"Slide {s.index}: {s.title}"), ""]
            b = by_id[bid]
            lines += [f"// src: {b.id} {fmt_time(b.start)}", paragraph(b.final_text, sec.bold_terms), ""]
        mine = [n for n in notes if align.note_to_slide.get(n.id) in slides_here]
        if mine:
            lines += [t_bold(esc("Appunti dello studente")), ""]
            for n in mine:
                lines += [f"// src: {n.id}", paragraph(n.text, []), ""]
        for s, c in deferred.get(si, []):
            lines += [f"// IMG slide_{s.index:02d} confidenza {c:.2f}: da collocare",
                      t_image(s.image, f"Slide {s.index}: {s.title}"), ""]
    return lines


def _slides_only(slides: list[Slide], notes: list[Note], align: Alignment) -> list[str]:
    lines: list[str] = []
    for s in slides:
        lines += [t_heading(2, s.title), ""]
        if s.image:
            lines += [t_image(s.image, f"Slide {s.index}: {s.title}"), ""]
        body = [ln.strip() for ln in s.text.splitlines()[1:] if ln.strip()]
        lines += [paragraph(" ".join(body), []), ""] if body else []
        for n in notes:
            if align.note_to_slide.get(n.id) == s.index:
                lines += [f"// src: {n.id}", paragraph(n.text, []), ""]
    return lines


def run(ctx: Context) -> None:
    plan = ctx.load("plan.json", Plan)
    blocks = ctx.load("blocks_final.json", Block)
    slides = ctx.load("slides.json", Slide)
    notes = ctx.load("notes.json", Note)
    align = ctx.load("alignment.json", Alignment)

    title = ctx.cfg.chapter_title or ctx.lesson.root.name
    lines = [ctx.cfg.typst_preamble, "", t_heading(1, title), ""]
    lines += _with_blocks(ctx, plan, blocks, slides, notes, align) if blocks else _slides_only(slides, notes, align)

    out = ctx.lesson.out_dir
    out.mkdir(parents=True, exist_ok=True)
    (out / "capitolo.typ").write_text("\n".join(lines) + "\n", encoding="utf-8")
    template = Path(ctx.cfg.template_path)
    if template.exists():
        shutil.copy(template, out / template.name)
    ctx.ad.typst.compile(out / "capitolo.typ", out / "libro.pdf")