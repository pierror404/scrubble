"""Passo 7 (regole): copia il template nell'output, vi aggiunge la lezione e compila il PDF.

Il progetto del libro ha la forma del tuo template:
  index.typ, functions.typ, document-flow.typ, prefazione.typ, title-page.typ, bib.bib, lessons/
Per ogni lezione il passo:
  1. copia tutto il template in output/
  2. scrive output/lessons/<lettera>-<nome>.typ
  3. copia le immagini in output/lessons/images/<lettera>-<nome>/
  4. aggiunge (o aggiorna) il blocco della lezione in output/document-flow.typ
  5. imposta title e subject in output/functions.typ
  6. compila il template copiato in output/

Metadati opzionali della lezione: input/lesson.toml con le chiavi
  title  = "Introduzione ai database"      # titolo del capitolo (predefinito: nome della cartella)
  header = "Modulo 1 - Introduzione"       # testo dell'intestazione di pagina (predefinito: title)
  order  = "a"                             # lettera del file (predefinito: la prima libera)
"""
from __future__ import annotations

import json
import re
import shutil
import string
import tomllib
import unicodedata
from pathlib import Path

from ..context import Context
from ..models import Alignment, Block, Note, Plan, QAData, Slide
from ..utils.domande import dividi_frasi, typst_qa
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


def _img(prefix: str, slide: Slide) -> str:
    return f"{prefix}/{Path(slide.image).name}"


def _with_blocks(ctx: Context, plan: Plan, blocks: list[Block], slides: list[Slide],
                 notes: list[Note], align: Alignment, img_prefix: str,
                 qa: QAData | None = None) -> list[str]:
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

    # Domande e risposte: le frasi si ritrovano con "id_blocco:indice_frase" (stessa divisione del passo plan)
    sent = {f"{b.id}:{k}": s for b in blocks for k, s in enumerate(dividi_frasi(b.final_text))}
    first: dict[str, tuple[str, str]] = {}   # prima frase della domanda -> (domanda, risposta)
    consumed: set[str] = set()
    for p in (qa.pairs if qa else []):
        if p.q and p.a and all(r in sent for r in p.q + p.a):   # se il testo è cambiato, la coppia si ignora
            first[p.q[0]] = (" ".join(sent[r] for r in p.q), " ".join(sent[r] for r in p.a))
            consumed.update(p.q + p.a)
    n_qa = 0

    lines: list[str] = []

    def flush(buf: list[str], terms: list[str]) -> None:
        if buf:
            lines.extend([paragraph(" ".join(buf), terms), ""])
            buf.clear()

    for si, sec in enumerate(plan.sections):
        lines += [t_heading(2, sec.title), ""]
        slides_here = {align.block_to_slide.get(i) for i in sec.block_ids}
        for bid in sec.block_ids:
            for s in placed.get(bid, []):
                lines += [t_image(_img(img_prefix, s), f"Slide {s.index}: {s.title}"), ""]
            b = by_id[bid]
            lines.append(f"// src: {b.id} {fmt_time(b.start)}")
            buf: list[str] = []
            for k, frase in enumerate(dividi_frasi(b.final_text)):
                ref = f"{bid}:{k}"
                if ref in first:
                    flush(buf, sec.bold_terms)
                    n_qa += 1
                    q, a = first[ref]
                    lines += [typst_qa(q, a, n_qa).rstrip("\n"), ""]
                elif ref not in consumed:
                    buf.append(frase)
            flush(buf, sec.bold_terms)
        mine = [n for n in notes if align.note_to_slide.get(n.id) in slides_here]
        if mine:
            lines += [t_bold(esc("Appunti dello studente")), ""]
            for n in mine:
                lines += [f"// src: {n.id}", paragraph(n.text, []), ""]
        for s, c in deferred.get(si, []):
            lines += [f"// IMG slide_{s.index:02d} confidenza {c:.2f}: da collocare",
                      t_image(_img(img_prefix, s), f"Slide {s.index}: {s.title}"), ""]
    return lines


def _slides_only(slides: list[Slide], notes: list[Note], align: Alignment, img_prefix: str) -> list[str]:
    lines: list[str] = []
    for s in slides:
        lines += [t_heading(2, s.title), ""]
        if s.image:
            lines += [t_image(_img(img_prefix, s), f"Slide {s.index}: {s.title}"), ""]
        body = [ln.strip() for ln in s.text.splitlines()[1:] if ln.strip()]
        lines += [paragraph(" ".join(body), []), ""] if body else []
        for n in notes:
            if align.note_to_slide.get(n.id) == s.index:
                lines += [f"// src: {n.id}", paragraph(n.text, []), ""]
    return lines


# ---- Il libro: file della lezione, document-flow.typ, functions.typ -----
def slugify(title: str) -> str:
    """'Introduzione ai database' -> 'introduzioneAiDatabase'."""
    ascii_ = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", ascii_)
    if not words:
        return "lezione"
    return words[0].lower() + "".join(w.capitalize() for w in words[1:])


def read_meta(lesson_root: Path) -> dict:
    p = lesson_root / "input" / "lesson.toml"
    return tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def lesson_filename(ctx: Context, title: str, meta: dict, lessons_dir: Path) -> str:
    """Assegna <lettera>-<nome>.typ e lo ricorda in work/book_entry.json, così rilanciare riusa lo stesso file."""
    cache = ctx.lesson.work_dir / "book_entry.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))["filename"]
    taken = {p.stem.split("-", 1)[0] for p in lessons_dir.glob("*.typ")}
    letter = meta.get("order")
    if letter is not None and letter in taken:
        raise ValueError(f"La lettera '{letter}' è già usata in {lessons_dir}")
    if letter is None:
        letter = next((c for c in string.ascii_lowercase if c not in taken), None)
        if letter is None:
            raise RuntimeError("Lettere a-z esaurite: indica 'order' in lesson.toml")
    filename = f"{letter}-{slugify(title)}.typ"
    cache.write_text(json.dumps({"filename": filename}), encoding="utf-8")
    return filename


_FLOW = re.compile(
    r'#set page\(\s*header:\s*\[#align\(right\)\[#emph\[[^\]]*\]\]\],?\s*\)\s*'
    r'#include "lessons/([^"]+)"\s*#pagebreak\(\)[ \t]*\n?')
_BLOCK_COMMENT = re.compile(r"/\*.*?(?:\*/|$)", re.S)


def flow_block(filename: str, header: str) -> str:
    return (
        "#set page(\n"
        f"  header: [#align(right)[#emph[{esc(header)}]]],\n"
        ")\n\n"
        f'#include "lessons/{filename}"\n\n'
        "#pagebreak()\n"
    )


def register_lesson(text: str, filename: str, header: str) -> str:
    """Aggiorna il blocco della lezione se c'è già, altrimenti lo inserisce in ordine di nome file."""
    block = flow_block(filename, header)
    searchable = _BLOCK_COMMENT.sub(
        lambda m: "".join("\n" if char == "\n" else " " for char in m.group()),
        text,
    )
    matches = list(_FLOW.finditer(searchable))
    for m in matches:
        if m.group(1) == filename:
            return text[: m.start()] + block + text[m.end():]
    for m in matches:
        if m.group(1) > filename:
            return text[: m.start()] + block + "\n" + text[m.start():]
    if matches:
        end = matches[-1].end()
        return text[:end] + "\n" + block + text[end:]
    sep = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    return text + sep + block


def typst_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def set_let(text: str, name: str, value: str) -> str:
    line = f"#let {name} = {typst_str(value)}"
    pat = re.compile(rf"^#let {name}\s*=.*$", re.M)
    if pat.search(text):
        return pat.sub(lambda m: line, text, count=1)
    return text.rstrip("\n") + "\n" + line + "\n"


def run(ctx: Context) -> None:
    cfg = ctx.cfg
    plan = ctx.load("plan.json", Plan)
    blocks = ctx.load("blocks_final.json", Block)
    slides = ctx.load("slides.json", Slide)
    notes = ctx.load("notes.json", Note)
    align = ctx.load("alignment.json", Alignment)
    qa = ctx.load("qa.json", QAData) if (ctx.lesson.work_dir / "qa.json").exists() else None

    template = Path(cfg.book_dir)
    if not (template / cfg.book_main).exists():
        raise FileNotFoundError(
            f"Cartella del template non valida: {template} (deve contenere {cfg.book_main}).")

    book = ctx.lesson.out_dir
    book.mkdir(parents=True, exist_ok=True)
    shutil.copytree(template, book, dirs_exist_ok=True)
    lessons_dir = book / "lessons"
    lessons_dir.mkdir(parents=True, exist_ok=True)

    meta = read_meta(ctx.lesson.root)
    title = meta.get("title") or ctx.lesson.root.name
    header = meta.get("header") or title
    filename = lesson_filename(ctx, title, meta, lessons_dir)
    stem = Path(filename).stem
    img_prefix = f"images/{stem}"

    lines = [t_heading(1, title), ""]
    lines += (_with_blocks(ctx, plan, blocks, slides, notes, align, img_prefix, qa) if blocks
              else _slides_only(slides, notes, align, img_prefix))
    content = "\n".join(lines) + "\n"
    if any(ln.startswith("#qa(") for ln in lines):   # il file della lezione non vede functions.typ da solo
        content = '#import "../functions.typ": qa\n\n' + content
    (lessons_dir / filename).write_text(content, encoding="utf-8")
    (book / "lezione.typ").unlink(missing_ok=True)

    src_images = ctx.lesson.out_dir / "images"
    if src_images.exists():
        shutil.copytree(src_images, lessons_dir / "images" / stem, dirs_exist_ok=True)

    flow = book / "document-flow.typ"
    flow_text = flow.read_text(encoding="utf-8") if flow.exists() else ""
    flow.write_text(register_lesson(flow_text, filename, header), encoding="utf-8")

    functions = book / "functions.typ"
    if functions.exists():
        text = functions.read_text(encoding="utf-8")
        text = set_let(text, "title", title)
        subject = getattr(cfg, "book_subject", "")
        if subject:                                   # prima era sempre "mock"
            text = set_let(text, "subject", subject)
        functions.write_text(text, encoding="utf-8")

    pdf = book / "libro.pdf"
    ctx.ad.typst.compile(book / cfg.book_main, pdf)
    (book / ".render-v2").write_text("2\n", encoding="utf-8")