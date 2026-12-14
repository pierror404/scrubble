"""Metadati PDF generati, file .typ, sezioni e inserimento immagini."""
from __future__ import annotations

import json
import re
import shutil
import string
import tomllib
import unicodedata
from pathlib import Path

from . import config_ui as C
from ...config import load_config
from ...context import Context, Lesson
from ...pipeline import STEP_NAMES
from ...models import Alignment, Block, Note, Plan, QAData, Slide
from ...utils.domande import dividi_frasi, typst_qa
from ...utils.text import esc_typst as esc, fmt_time


def _percorso_meta_pdf(materia: str, nome_pdf: str) -> Path:
    cartella = (C.PDF_DIR / materia).resolve()
    if cartella.parent != C.PDF_DIR or not cartella.is_dir():
        raise ValueError("Materia non trovata")
    return cartella / f".{nome_pdf}.meta.json"


def leggi_meta_pdf(materia: str, nome_pdf: str) -> dict:
    """Restituisce i metadati salvati alla generazione del PDF, se esistono."""
    path = _percorso_meta_pdf(materia, nome_pdf)
    if not path.is_file():
        raise ValueError("Nessun metadato trovato per questo PDF")
    return json.loads(path.read_text(encoding="utf-8"))


def _percorso_file_typst(lesson_root: Path) -> Path | None:
    """Restituisce il percorso del file .typ della lezione dentro output/lessons/."""
    cache = lesson_root / "work" / "book_entry.json"
    if cache.is_file():
        try:
            dati = json.loads(cache.read_text(encoding="utf-8"))
            nome = dati.get("filename")
            if nome:
                p = lesson_root / "output" / "lessons" / nome
                if p.is_file():
                    return p
        except (OSError, ValueError):
            pass
    # fallback: cerca qualsiasi .typ in output/lessons/
    lezioni = lesson_root / "output" / "lessons"
    if lezioni.is_dir():
        trovati = sorted(lezioni.glob("*.typ"))
        if trovati:
            return trovati[0]
    return None


def _contesto_lezione(lesson_root: Path, cfg: Config) -> Context:
    """Crea un Context minimo per operare su una lezione già esistente.

    Serve solo a ricompilare il PDF: ASR, embedder e LLM non vengono costruiti,
    così non servono dipendenze pesanti (es. faster_whisper) per modificare le immagini.
    """
    from ...adapters import Adapters, fake, real

    lesson = Lesson(lesson_root)
    lesson.ensure()
    if cfg.typst_backend == "fake":
        typst = fake.FakeTypst()
    else:
        typst = real.TypstCLI(
            ignore_system_fonts=getattr(cfg, "typst_ignore_system_fonts", False)
        )
    adapters = Adapters(
        asr=fake.FakeASR(),
        embedder=fake.FakeEmbedder(),
        llm=fake.FakeLLM(),
        checker=fake.FakeChecker(),
        typst=typst,
    )
    return Context(lesson, cfg, adapters)


def _ricompila_pdf(lesson_root: Path, cfg: Config, pdf_output: Path) -> None:
    """Ricompila il libro.pdf di una lezione a partire dal template già copiato in output/."""
    ctx = _contesto_lezione(lesson_root, cfg)
    template = Path(cfg.book_dir)
    if not (template / cfg.book_main).exists():
        raise FileNotFoundError(f"Template non valido: {template}")
    book = lesson_root / "output"
    ctx.ad.typst.compile(book / cfg.book_main, pdf_output)


# ---- Sintassi del template: modifica qui -------------------------------
def t_heading(level: int, title: str) -> str:
    return "=" * level + " " + esc(title)


def t_bold(escaped: str) -> str:
    return f"*{escaped}*"


def t_image(path: str, caption: str) -> str:
    return f'#figure(image("{path}", width: 80%), caption: [{esc(caption)}])'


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


def _estrai_sezioni_typst(contenuto: str) -> list[dict]:
    """Estrae le sezioni (heading Typst) da un file .typ con indice di riga."""
    sezioni = []
    righe = contenuto.splitlines()
    for i, linea in enumerate(righe):
        m = re.match(r'^(=+)\s+(.+)$', linea.strip())
        if m:
            sezioni.append({
                "riga": i,
                "livello": len(m.group(1)),
                "titolo": m.group(2).strip(),
            })
    return sezioni


def _inserisci_immagine_typst(contenuto: str, sezione_titolo: str, posizione: str,
                               percorso_immagine: str, didascalia: str) -> str:
    """Inserisce una riga #figure(...) nel .typ dentro la sezione indicata."""
    righe = contenuto.splitlines()
    # Trova la riga del heading della sezione
    idx_sezione = None
    for i, linea in enumerate(righe):
        m = re.match(r'^(=+)\s+(.+)$', linea.strip())
        if m and m.group(2).strip() == sezione_titolo:
            idx_sezione = i
            break
    if idx_sezione is None:
        raise ValueError(f"Sezione '{sezione_titolo}' non trovata")

    # Costruisce la riga Typst
    if didascalia:
        riga_figura = f'#figure(image("{percorso_immagine}", width: 80%), caption: [{didascalia}])'
    else:
        riga_figura = f'#figure(image("{percorso_immagine}", width: 80%))'

    # Trova dove inserire: inizio (dopo il heading) o fine (prima del prossimo heading dello stesso livello o superiore)
    if posizione == "inizio":
        insert_at = idx_sezione + 1
    else:  # "fine"
        insert_at = len(righe)
        livello_sezione = len(re.match(r'^(=+)', righe[idx_sezione]).group(1))
        for j in range(idx_sezione + 1, len(righe)):
            m2 = re.match(r'^(=+)\s+', righe[j].strip())
            if m2 and len(m2.group(1)) <= livello_sezione:
                insert_at = j
                break

    righe.insert(insert_at, riga_figura)
    return "\n".join(righe) + "\n"


def _trova_posizione_immagine(contenuto: str, immagine: str) -> str:
    """Trova il heading di sezione più vicino sopra l'immagine nel file .typ."""
    righe = contenuto.splitlines()
    pattern = 'image("' + immagine + '"'
    for i, linea in enumerate(righe):
        if pattern in linea:
            for j in range(i - 1, -1, -1):
                r = righe[j].strip()
                if r.startswith('=') and not r.startswith('//'):
                    titolo = r.lstrip('=').strip()
                    if titolo:
                        return titolo
            return "posizione sconosciuta"
    return "non trovata nel documento"
