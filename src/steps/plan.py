"""Passo 5 (modello + regole): riformula i soli passaggi illeggibili, decide sezioni, titoli e grassetti.
Il modello non riordina nulla: i blocchi restano in ordine cronologico."""
from __future__ import annotations

from ..context import Context
from ..models import Alignment, Block, Plan, Section, Slide
from ..utils.text import numbers

REWRITE_PROMPT = (
    "Riscrivi il testo in italiano corretto e scorrevole. Usa solo le informazioni presenti nel testo, "
    "non aggiungere nulla. Mantieni invariati numeri, formule e termini tecnici. "
    "Rispondi solo con il testo riscritto.\nTESTO:\n{text}"
)
CUTS_PROMPT = (
    "Hai l'elenco dei punti di una lezione, in ordine. Scegli in quali punti iniziare una nuova sezione "
    "(da 2 a 8 sezioni) e dai a ogni sezione un titolo breve in italiano. "
    "Usa solo gli identificativi elencati; il primo punto deve iniziare la prima sezione.\n{outline}"
)
CUTS_SCHEMA = {
    "type": "object",
    "properties": {"sections": {"type": "array", "items": {
        "type": "object",
        "properties": {"start_block": {"type": "string"}, "title": {"type": "string"}},
        "required": ["start_block", "title"]}}},
    "required": ["sections"],
}
BOLD_PROMPT = (
    "Elenca al massimo {n} termini chiave del testo. Copiali esattamente come compaiono nel testo.\n"
    "TESTO:\n{text}"
)
BOLD_SCHEMA = {"type": "object", "properties": {"terms": {"type": "array", "items": {"type": "string"}}},
               "required": ["terms"]}


def _try_json(llm, prompt: str, schema: dict) -> dict | None:
    for _ in range(2):
        try:
            data = llm.json(prompt, schema)
            if isinstance(data, dict) and data:
                return data
        except Exception:
            continue
    return None


def rewrite_blocks(ctx: Context, blocks: list[Block]) -> None:
    for b in blocks:
        if not (b.needs_rewrite and ctx.cfg.llm_rewrite):
            continue
        try:
            out = ctx.ad.llm.text(REWRITE_PROMPT.format(text=b.text)).strip()
        except Exception:
            out = ""
        ratio = len(out) / max(len(b.text), 1)
        if out and numbers(out) == numbers(b.text) and 0.5 <= ratio <= 1.3:
            b.rewritten = out
        else:
            b.rewrite_rejected = True  # si tiene il testo ripulito con regole


def _groups(blocks: list[Block], slides: list[Slide], align: Alignment) -> list[tuple[str, str]]:
    """Punti candidati per iniziare una sezione: (id del primo blocco, etichetta)."""
    title = {s.index: s.title for s in slides}
    out, last = [], None
    for b in blocks:
        sl = align.block_to_slide.get(b.id)
        if sl is not None and sl != last:
            out.append((b.id, f"Slide {sl}: {title.get(sl, '')}"))
            last = sl
    return out or [(b.id, f"Parte {i}") for i, b in enumerate(blocks[::8], start=1)]


def _fallback_cuts(groups: list[tuple[str, str]], blocks: list[Block], size: int) -> list[tuple[str, str]]:
    pos = {b.id: i for i, b in enumerate(blocks)}
    cuts: list[tuple[str, str]] = []
    for bid, label in groups:
        if not cuts or pos[bid] - pos[cuts[-1][0]] >= size:
            cuts.append((bid, label.split(": ", 1)[-1]))
    return cuts


def _valid_cuts(data: dict | None, groups, blocks) -> list[tuple[str, str]] | None:
    if not data:
        return None
    allowed = {g[0] for g in groups}
    pos = {b.id: i for i, b in enumerate(blocks)}
    cuts = [(s.get("start_block"), str(s.get("title", "")).strip()) for s in data.get("sections", [])]
    if not cuts or any(c[0] not in allowed or not c[1] for c in cuts):
        return None
    if [pos[c[0]] for c in cuts] != sorted({pos[c[0]] for c in cuts}):
        return None
    if cuts[0][0] != blocks[0].id:
        cuts.insert(0, (blocks[0].id, cuts[0][1]))
    return cuts


def run(ctx: Context) -> None:
    blocks = ctx.load("blocks.json", Block)
    slides = ctx.load("slides.json", Slide)
    align = ctx.load("alignment.json", Alignment)
    rewrite_blocks(ctx, blocks)
    ctx.save("blocks_final.json", blocks)
    if not blocks:
        ctx.save("plan.json", Plan())
        return

    groups = _groups(blocks, slides, align)
    outline = "\n".join(f"{bid}\t{label}" for bid, label in groups)
    data = _try_json(ctx.ad.llm, CUTS_PROMPT.format(outline=outline), CUTS_SCHEMA)
    cuts = _valid_cuts(data, groups, blocks) or _fallback_cuts(groups, blocks, ctx.cfg.fallback_section_blocks)

    pos = {b.id: i for i, b in enumerate(blocks)}
    sections: list[Section] = []
    for n, (bid, title) in enumerate(cuts):
        end = pos[cuts[n + 1][0]] if n + 1 < len(cuts) else len(blocks)
        sections.append(Section(title=title, block_ids=[b.id for b in blocks[pos[bid]:end]]))

    if ctx.cfg.llm_bold:
        by_id = {b.id: b for b in blocks}
        for sec in sections:
            text = " ".join(by_id[i].final_text for i in sec.block_ids)
            data = _try_json(ctx.ad.llm, BOLD_PROMPT.format(n=ctx.cfg.max_bold_terms, text=text), BOLD_SCHEMA)
            terms = [t.strip() for t in (data or {}).get("terms", []) if isinstance(t, str)]
            valid = [t for t in dict.fromkeys(terms) if 2 <= len(t) <= 60 and t in text]  # solo ciò che c'è
            sec.bold_terms = valid[: ctx.cfg.max_bold_terms]

    ctx.save("plan.json", Plan(sections=sections))