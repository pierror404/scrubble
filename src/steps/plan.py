"""Passo 5 (modello + regole): scarta digressioni, riformula i soli passaggi illeggibili,
decide sezioni, titoli e grassetti. Il modello non riordina nulla: i blocchi restano in ordine cronologico."""
from __future__ import annotations

from ..context import Context
from ..models import Alignment, Block, Plan, QAData, QAPair, Section, Slide
from ..utils.domande import dividi_frasi, rileva_qa
from ..utils.clean_text import riscrittura_sospetta, togli_markdown
from ..utils.text import numbers

# Parametri locali (non servono modifiche a config.py)
FILTRA_DIGRESSIONI = True   # False per saltare la classificazione dei blocchi
RICONOSCI_QA = True         # False per non evidenziare domande e risposte
MAX_REWRITES = 25           # oltre questo numero si tiene il testo ripulito con le regole
BOLD_MAX_CHARS = 2500       # estratto di testo mandato al modello per i grassetti
CAND_STEP = 3               # senza slide: un punto di taglio candidato ogni N blocchi
EXCERPT_CHARS = 110         # senza slide: quanti caratteri dell'inizio del blocco vede il modello

REWRITE_PROMPT = (
    "Riscrivi il testo in italiano corretto e scorrevole. Usa solo le informazioni presenti nel testo, "
    "non aggiungere nulla e non inserire parentesi quadre. Se una parte non è comprensibile, lasciala "
    "com'è. Mantieni invariati numeri, formule e termini tecnici. "
    "Rispondi solo con il testo riscritto, senza formattazione.\nTESTO:\n{text}"
)
CUTS_PROMPT = (
    "Hai l'elenco dei punti di una lezione, in ordine, con l'inizio di ciascun punto. "
    "Scegli in quali punti iniziare una nuova sezione (da {lo} a {hi} sezioni) quando cambia l'argomento, "
    "e dai a ogni sezione un titolo specifico di al massimo 8 parole che dica di cosa si parla. "
    "Evita titoli generici come Introduzione, Analisi, Sviluppo, Approfondimento, Sintesi. "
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

CLASS_LABELS = ["lezione", "digressione", "organizzativo", "incomprensibile"]
CLASS_PROMPT = (
    "Materia del corso: {subject}.\n"
    "Classifica questo passaggio di una lezione universitaria con una sola etichetta:\n"
    "- lezione: spiegazione o contenuto tecnico della materia;\n"
    "- digressione: aneddoti personali, politica, cultura generale o argomenti non legati alla materia;\n"
    "- organizzativo: date, esami, ospiti, saluti, comunicazioni di servizio;\n"
    "- incomprensibile: testo senza senso.\n"
    "PASSAGGIO:\n{text}"
)
CLASS_SCHEMA = {"type": "object",
                "properties": {"label": {"type": "string", "enum": CLASS_LABELS}},
                "required": ["label"]}


def _try_json(llm, prompt: str, schema: dict) -> dict | None:
    for _ in range(2):
        try:
            data = llm.json(prompt, schema)
            if isinstance(data, dict) and data:
                return data
        except Exception:
            continue
    return None


def _maschera_scarti(labels: list[str]) -> list[bool]:
    """Si scarta un blocco solo se non è 'lezione' e anche un vicino non lo è:
    un blocco isolato scambiato per digressione non deve spezzare una spiegazione."""
    n = len(labels)
    out = []
    for i, lab in enumerate(labels):
        vicino = (i > 0 and labels[i - 1] != "lezione") or (i + 1 < n and labels[i + 1] != "lezione")
        out.append(lab != "lezione" and vicino)
    return out


def filtra_digressioni(ctx: Context, blocks: list[Block]) -> list[Block]:
    if not FILTRA_DIGRESSIONI or len(blocks) < 3:
        return blocks
    subject = getattr(ctx.cfg, "book_subject", "") or "non specificata"
    labels: list[str] = []
    falliti = 0
    for n, b in enumerate(blocks, start=1):
        if falliti >= 3:  # il modello non risponde: si tiene tutto
            labels.append("lezione")
            continue
        data = _try_json(ctx.ad.llm, CLASS_PROMPT.format(subject=subject, text=b.text[:700]), CLASS_SCHEMA)
        lab = (data or {}).get("label")
        falliti = 0 if lab in CLASS_LABELS else falliti + 1
        labels.append(lab if lab in CLASS_LABELS else "lezione")
        if n % 10 == 0 or n == len(blocks):
            print(f"classificazione {n}/{len(blocks)}", flush=True)
    if falliti >= 3:
        print("classificazione interrotta: il modello non risponde, nessun blocco scartato", flush=True)
    scarta = _maschera_scarti(labels)
    dropped = [b for b, d in zip(blocks, scarta) if d]
    for b, lab, d in zip(blocks, labels, scarta):
        if d:
            print(f"scartato {b.id} [{lab}] {b.text[:80]}", flush=True)
    ctx.save("scartati.json", dropped)  # da rivedere a mano
    return [b for b, d in zip(blocks, scarta) if not d]


def rewrite_blocks(ctx: Context, blocks: list[Block]) -> None:
    todo = [b for b in blocks if b.needs_rewrite and ctx.cfg.llm_rewrite]
    for n, b in enumerate(todo, start=1):
        if n > MAX_REWRITES:
            b.rewrite_rejected = True  # oltre il tetto: si tiene il testo ripulito con regole
            continue
        print(f"riscrittura {n}/{min(len(todo), MAX_REWRITES)}", flush=True)
        try:
            out = togli_markdown(ctx.ad.llm.text(REWRITE_PROMPT.format(text=b.text)).strip())
        except Exception:
            out = ""
        motivo = riscrittura_sospetta(b.text, out) if out else "risposta vuota"
        if not motivo and numbers(out) == numbers(b.text):
            b.rewritten = out
        else:
            b.rewrite_rejected = True  # si tiene il testo ripulito con regole


def trova_qa(ctx: Context, sections: list[Section], blocks: list[Block]) -> QAData:
    """Coppie domanda/risposta, sezione per sezione. Il modello restituisce solo indici di frasi."""
    by_id = {b.id: b for b in blocks}
    pairs: list[QAPair] = []
    for k, sec in enumerate(sections, start=1):
        rif: list[str] = []
        frasi: list[str] = []
        for bid in sec.block_ids:
            for i, f in enumerate(dividi_frasi(by_id[bid].final_text)):
                rif.append(f"{bid}:{i}")
                frasi.append(f)
        print(f"domande: sezione {k}/{len(sections)}", flush=True)
        for c in rileva_qa(ctx.ad.llm, frasi):
            pairs.append(QAPair(q=rif[c.q0:c.q1 + 1], a=rif[c.a0:c.a1 + 1]))
    print(f"domande: {len(pairs)} coppie trovate", flush=True)
    return QAData(pairs=pairs)


def _groups(blocks: list[Block], slides: list[Slide], align: Alignment) -> list[tuple[str, str]]:
    """Punti candidati per iniziare una sezione: (id del primo blocco, etichetta)."""
    title = {s.index: s.title for s in slides}
    out, last = [], None
    for b in blocks:
        sl = align.block_to_slide.get(b.id)
        if sl is not None and sl != last:
            out.append((b.id, f"Slide {sl}: {title.get(sl, '')}"))
            last = sl
    if out:
        return out
    # Senza slide il modello deve vedere il testo, altrimenti i titoli escono generici
    return [(b.id, b.text[:EXCERPT_CHARS].replace("\n", " ")) for b in blocks[::CAND_STEP]]


def _fallback_cuts(groups: list[tuple[str, str]], blocks: list[Block], size: int) -> list[tuple[str, str]]:
    pos = {b.id: i for i, b in enumerate(blocks)}
    cuts: list[tuple[str, str]] = []
    for bid, label in groups:
        if not cuts or pos[bid] - pos[cuts[-1][0]] >= size:
            title = label.split(": ", 1)[-1] if label.startswith("Slide ") else f"Parte {len(cuts) + 1}"
            cuts.append((bid, title))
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
    blocks = filtra_digressioni(ctx, blocks)
    rewrite_blocks(ctx, blocks)
    ctx.save("blocks_final.json", blocks)
    if not blocks:
        ctx.save("plan.json", Plan())
        return

    groups = _groups(blocks, slides, align)
    outline = "\n".join(f"{bid}\t{label}" for bid, label in groups)
    hi = min(max(len(blocks) // 8, 4), len(groups))
    lo = min(max(2, len(blocks) // 20), hi)
    data = _try_json(ctx.ad.llm, CUTS_PROMPT.format(lo=lo, hi=hi, outline=outline), CUTS_SCHEMA)
    cuts = _valid_cuts(data, groups, blocks) or _fallback_cuts(groups, blocks, ctx.cfg.fallback_section_blocks)

    pos = {b.id: i for i, b in enumerate(blocks)}
    sections: list[Section] = []
    for n, (bid, title) in enumerate(cuts):
        end = pos[cuts[n + 1][0]] if n + 1 < len(cuts) else len(blocks)
        sections.append(Section(title=title, block_ids=[b.id for b in blocks[pos[bid]:end]]))

    if ctx.cfg.llm_bold:
        by_id = {b.id: b for b in blocks}
        for k, sec in enumerate(sections, start=1):
            print(f"grassetti: sezione {k}/{len(sections)}", flush=True)
            full = " ".join(by_id[i].final_text for i in sec.block_ids)
            data = _try_json(ctx.ad.llm, BOLD_PROMPT.format(n=ctx.cfg.max_bold_terms, text=full[:BOLD_MAX_CHARS]),
                             BOLD_SCHEMA)
            terms = [t.strip() for t in (data or {}).get("terms", []) if isinstance(t, str)]
            valid = [t for t in dict.fromkeys(terms) if 2 <= len(t) <= 60 and t in full]  # solo ciò che c'è
            sec.bold_terms = valid[: ctx.cfg.max_bold_terms]

    ctx.save("plan.json", Plan(sections=sections))
    ctx.save("qa.json", trova_qa(ctx, sections, blocks) if RICONOSCI_QA else QAData())