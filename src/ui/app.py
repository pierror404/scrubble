"""Interfaccia locale per generare e consultare i capitoli delle lezioni.

Avvio diretto: ``python -m src.ui.app``. Su Windows si può usare ``avvia-ui.bat``.
"""
import json
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE = Path(__file__).parent.resolve()
PROJECT_ROOT = BASE.parents[1]
if __package__:
    from . import bozze
    from ..adapters import build_adapters
    from ..config import load_config
    from ..context import Context, Lesson
    from ..pipeline import STEP_NAMES, run_pipeline
else:
    sys.path.insert(0, str(PROJECT_ROOT))
    import bozze
    from src.adapters import build_adapters
    from src.config import load_config
    from src.context import Context, Lesson
    from src.pipeline import STEP_NAMES, run_pipeline

PDF_DIR = BASE / "pdf"
LESSONS_DIR = PROJECT_ROOT / "data" / "lezioni"
CONFIG_FILE = PROJECT_ROOT / "config" / "default.toml"
HOST = "127.0.0.1"
PORT = 8000

INDEX_FILE = BASE / "index.html"
# File statici serviti in automatico: basta mettere un file con una di queste estensioni nella cartella
# di app.py (o in una sua sottocartella) e il browser lo trova, senza registrarlo da nessuna parte.
TIPI_STATICI = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",  # i caratteri in fonts/, caricati da style.css senza passare da internet
}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}
NOTE_EXT = {".md", ".txt"}
GENERATION_ID = re.compile(r"^[0-9a-f]{16}$")
MODULE_PATH = re.compile(r"""(['"])(\.\.?/[^'"]+\.(?:js|mjs))\1""")
ASSET_VERSION = secrets.token_hex(8)
JOBS: dict[str, dict] = {}
ACTIVE_JOBS: dict[tuple[str, str], str] = {}
JOBS_LOCK = threading.Lock()


def _draft_source_files(materia: str, draft_id: str) -> dict:
    cartella = (PDF_DIR / materia).resolve()
    if not materia or cartella.parent != PDF_DIR or not cartella.is_dir():
        raise ValueError("Materia non trovata")
    draft = next((b for b in bozze.elenca(cartella) if b["id"] == draft_id), None)
    if draft is None:
        raise ValueError("Bozza non trovata")

    files_dir = (cartella / bozze.NOME_CARTELLA / draft_id / "files").resolve()
    if files_dir.parent != (cartella / bozze.NOME_CARTELLA / draft_id).resolve():
        raise ValueError("Bozza non valida")
    sources = []
    for f in draft["files"]:
        if not f["presente"]:
            raise ValueError(f'Il file "{f["nome"]}" non è disponibile: ricaricalo')
        source = (files_dir / f["chiave"]).resolve()
        if source.parent != files_dir or not source.is_file():
            raise ValueError(f'Il file "{f["nome"]}" non è disponibile: ricaricalo')
        sources.append((f["nome"], source))
    if not sources:
        raise ValueError("Aggiungi una registrazione audio o un PDF di slide; gli appunti sono facoltativi")

    audio = [(name, path) for name, path in sources if path.suffix.lower() in AUDIO_EXT]
    slides = [(name, path) for name, path in sources if path.suffix.lower() == ".pdf"]
    notes = [(name, path) for name, path in sources if path.suffix.lower() in NOTE_EXT]
    unsupported = [name for name, path in sources
                   if path.suffix.lower() not in AUDIO_EXT | NOTE_EXT | {".pdf"}]
    if unsupported:
        raise ValueError("Formato non supportato: " + ", ".join(unsupported))
    if len(audio) > 1:
        raise ValueError("Per ogni lezione puoi caricare una sola registrazione audio")
    if len(slides) > 1:
        raise ValueError("Per ogni lezione puoi caricare un solo PDF di slide")
    if not audio and not slides:
        raise ValueError("Per generare il capitolo serve una registrazione audio o un PDF di slide")
    return {"audio": audio, "slides": slides, "notes": notes}


def _set_job(job_id: str, **updates) -> None:
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(updates)


def _version_modules(source: str) -> str:
    return MODULE_PATH.sub(
        lambda match: f"{match.group(1)}{match.group(2)}?v={ASSET_VERSION}{match.group(1)}",
        source,
    )


def _run_generation(job_id: str, materia: str, draft_id: str) -> None:
    try:
        with JOBS_LOCK:
            job = JOBS[job_id]
            job.update(state="running", step="", i=0, n=len(STEP_NAMES))
            nome = job["nome"]

        groups = _draft_source_files(materia, draft_id)
        lesson_root = LESSONS_DIR / f"ui-{draft_id}"
        marker = lesson_root / ".ui-draft"
        retry = lesson_root.exists()
        if retry:
            if not marker.is_file() or marker.read_text(encoding="utf-8") != draft_id:
                raise FileExistsError("La cartella di questa lezione esiste già")
        else:
            lesson_root.mkdir(parents=True)
            marker.write_text(draft_id, encoding="utf-8")
        lesson = Lesson(lesson_root)
        lesson.ensure()
        for kind, entries in groups.items():
            for index, (_, source) in enumerate(entries, start=1):
                suffix = source.suffix.lower()
                if kind == "audio":
                    target_name = f"registrazione{suffix}"
                elif kind == "slides":
                    target_name = f"slide{suffix}"
                else:
                    target_name = f"appunti-{index:02d}{suffix}"
                shutil.copy2(source, lesson.input_dir / target_name)
        (lesson.input_dir / "lesson.toml").write_text(
            "title = " + json.dumps(nome, ensure_ascii=False) + "\n"
            "header = " + json.dumps(nome, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        cfg = load_config(CONFIG_FILE)
        template = Path(cfg.book_dir)
        cfg.book_dir = str(template if template.is_absolute() else PROJECT_ROOT / template)
        cfg.book_subject = materia

        def progress(step: str, _step_state: str, i: int, n: int) -> None:
            _set_job(job_id, state="running", step=step, i=i, n=n)

        run_pipeline(lesson, cfg, force=retry, on_progress=progress)
        generated_pdf = lesson.out_dir / "libro.pdf"
        if not generated_pdf.is_file():
            raise FileNotFoundError("La pipeline è terminata ma non ha prodotto il PDF")

        target_dir = (PDF_DIR / materia).resolve()
        if target_dir.parent != PDF_DIR or not target_dir.is_dir():
            raise ValueError("La materia non è più disponibile")
        target = target_dir / f"{nome}.pdf"
        created_target = False
        try:
            with target.open("xb") as destination:
                created_target = True
                with generated_pdf.open("rb") as source:
                    shutil.copyfileobj(source, destination)
        except FileExistsError:
            raise FileExistsError(f'Esiste già un PDF chiamato "{nome}.pdf" in questa materia')
        except OSError:
            if created_target:
                target.unlink(missing_ok=True)
            raise

        try:
            bozze.elimina(PDF_DIR, materia, draft_id)
        except (OSError, bozze.ErroreBozza):
            target.unlink(missing_ok=True)
            raise

        # ---- Metadati per permettere modifiche successive al PDF già generato ----
        meta = {
            "draft_id": draft_id,
            "lezione_root": str(lesson_root),
            "nome": nome,
            "materia": materia,
            "materiali": {
                "audio": [n for n, _ in groups["audio"]],
                "slides": [n for n, _ in groups["slides"]],
                "notes": [n for n, _ in groups["notes"]],
            },
            "generato": time.time(),
        }
        meta_path = target_dir / f".{target.name}.meta.json"
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

        _set_job(job_id, state="done", step="render", i=len(STEP_NAMES), n=len(STEP_NAMES),
                 pdf=target.name, error="")
    except Exception as e:
        _set_job(job_id, state="error", error=str(e) or e.__class__.__name__)
    finally:
        with JOBS_LOCK:
            key = (materia, draft_id)
            if ACTIVE_JOBS.get(key) == job_id:
                ACTIVE_JOBS.pop(key, None)


def start_generation(materia: str, draft_id: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{8}", draft_id or ""):
        raise ValueError("Bozza non trovata")
    _draft_source_files(materia, draft_id)
    cartella = (PDF_DIR / materia).resolve()
    draft = next(b for b in bozze.elenca(cartella) if b["id"] == draft_id)
    nome = str(draft["nome"]).strip()
    errore = valida_nome(nome)
    if errore:
        raise ValueError(errore)
    if (cartella / f"{nome}.pdf").exists():
        raise FileExistsError(f'Esiste già un PDF chiamato "{nome}.pdf" in questa materia')

    key = (materia, draft_id)
    with JOBS_LOCK:
        existing_id = ACTIVE_JOBS.get(key)
        if existing_id:
            return {"id": existing_id}
        job_id = secrets.token_hex(8)
        JOBS[job_id] = {
            "id": job_id, "state": "queued", "step": "", "i": 0, "n": len(STEP_NAMES),
            "error": "", "pdf": "", "nome": nome,
        }
        ACTIVE_JOBS[key] = job_id
    threading.Thread(target=_run_generation, args=(job_id, materia, draft_id), daemon=True).start()
    return {"id": job_id}


def file_statico(path):
    """Il file .js/.mjs/.css richiesto, se sta dentro la cartella di app.py; altrimenti None."""
    try:
        file = (BASE / unquote(path).lstrip("/")).resolve()
    except (OSError, ValueError):
        return None
    # solo dentro BASE (niente "..", niente collegamenti simbolici verso l'esterno)
    if BASE not in file.parents or not file.is_file():
        return None
    # esclusa la cartella dei PDF e tutto cio che e nascosto (nomi che iniziano con un punto)
    if PDF_DIR in file.parents or any(parte.startswith(".") for parte in file.relative_to(BASE).parts):
        return None
    return file


def make_sample_pdf(title: str, pages: int = 4) -> bytes:
    """Genera un piccolo PDF di esempio (solo testo ASCII)."""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        None,  # segnaposto per /Pages
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids = []
    for i in range(pages):
        page_num = 4 + 2 * i
        kids.append(f"{page_num} 0 R")
        stream = f"BT /F1 28 Tf 72 760 Td ({title} - pagina {i + 1}) Tj ET"
        objs.append(
            (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
             f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_num + 1} 0 R >>").encode()
        )
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream".encode())
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {pages} >>".encode()

    out = b"%PDF-1.4\n"
    offsets = []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    return out


def ensure_sample_data():
    """Alla prima esecuzione crea la cartella pdf con qualche materia di esempio."""
    if PDF_DIR.exists():
        return
    for materia in ("Matematica", "Italiano", "Storia"):
        d = PDF_DIR / materia
        d.mkdir(parents=True)
        (d / "Esempio.pdf").write_bytes(make_sample_pdf(materia))
    print(f"Creata la cartella di esempio: {PDF_DIR}")


ORDINE_FILE = PDF_DIR / ".ordine.json"   # ordine scelto con il trascinamento (file nascosto dentro "pdf")


def leggi_ordine():
    """Legge l'ordine salvato: {"materie": [nomi], "pdf": {materia: [file]}}."""
    vuoto = {"materie": [], "pdf": {}}
    try:
        dati = json.loads(ORDINE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return vuoto
    if not isinstance(dati, dict):
        return vuoto
    materie, pdf = dati.get("materie"), dati.get("pdf")
    return {
        "materie": [n for n in materie if isinstance(n, str)] if isinstance(materie, list) else [],
        "pdf": ({k: [n for n in v if isinstance(n, str)] for k, v in pdf.items() if isinstance(v, list)}
                if isinstance(pdf, dict) else {}),
    }


def salva_ordine(dati):
    PDF_DIR.mkdir(exist_ok=True)
    ORDINE_FILE.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")


def ordina(nomi, preferito):
    """Ordina secondo l'ordine salvato; i nomi non presenti vanno in fondo, in ordine alfabetico."""
    pos = {n: i for i, n in enumerate(preferito)}
    return sorted(nomi, key=lambda n: (pos.get(n, len(pos)), n.lower()))


def ordine_rinomina_materia(vecchio, nuovo):
    try:
        dati = leggi_ordine()
        dati["materie"] = [nuovo if n == vecchio else n for n in dati["materie"]]
        if vecchio in dati["pdf"]:
            dati["pdf"][nuovo] = dati["pdf"].pop(vecchio)
        salva_ordine(dati)
    except OSError:
        pass


def ordine_rinomina_pdf(materia, vecchio, nuovo):
    try:
        dati = leggi_ordine()
        if materia in dati["pdf"]:
            dati["pdf"][materia] = [nuovo if n == vecchio else n for n in dati["pdf"][materia]]
            salva_ordine(dati)
    except OSError:
        pass


def ordine_elimina_materia(nome):
    try:
        dati = leggi_ordine()
        dati["materie"] = [n for n in dati["materie"] if n != nome]
        dati["pdf"].pop(nome, None)
        salva_ordine(dati)
    except OSError:
        pass


def ordine_elimina_pdf(materia, nome):
    try:
        dati = leggi_ordine()
        if materia in dati["pdf"]:
            dati["pdf"][materia] = [n for n in dati["pdf"][materia] if n != nome]
            salva_ordine(dati)
    except OSError:
        pass


def scan():
    """Elenca le materie (sottocartelle) e i PDF che contengono, nell'ordine scelto dall'utente."""
    ordine = leggi_ordine()
    nomi = [p.name for p in PDF_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")]
    materie = []
    for nome in ordina(nomi, ordine["materie"]):
        files = [f.name for f in (PDF_DIR / nome).iterdir() if f.is_file() and f.suffix.lower() == ".pdf"]
        materie.append({"nome": nome, "file": ordina(files, ordine["pdf"].get(nome, [])),
                        "bozze": bozze.elenca(PDF_DIR / nome)})
    return materie


CARATTERI_NON_VALIDI = set('<>:"/\\|?*') | {chr(i) for i in range(32)}


def valida_nome(nome: str):
    """Restituisce un messaggio di errore se il nome non e valido, altrimenti None."""
    if not nome:
        return "Inserisci un nome"
    if len(nome) > 100:
        return "Nome troppo lungo (massimo 100 caratteri)"
    if nome.startswith(".") or nome.endswith("."):
        return "Il nome non puo iniziare o finire con un punto"
    if any(c in CARATTERI_NON_VALIDI for c in nome):
        return 'Il nome contiene caratteri non validi ( < > : " / \\ | ? * )'
    return None


# ---- Metadati PDF generati ----------------------------------------------------

def _percorso_meta_pdf(materia: str, nome_pdf: str) -> Path:
    cartella = (PDF_DIR / materia).resolve()
    if cartella.parent != PDF_DIR or not cartella.is_dir():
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


def _parse_multipart(self) -> tuple[dict, list]:
    """Parsa il body multipart/form-data usando il modulo email della stdlib."""
    import email
    from email import policy

    content_type = self.headers.get('Content-Type', '')
    if not content_type.startswith('multipart/form-data'):
        return {}, {}

    content_length = int(self.headers.get('Content-Length', 0))
    body = self.rfile.read(content_length)

    # Costruisci un messaggio email completo: header + body
    msg_str = f"Content-Type: {content_type}\r\n\r\n".encode() + body
    msg = email.message_from_bytes(msg_str, policy=policy.default)

    campi: dict = {}
    files: list = []

    for parte in msg.iter_parts():
        nome = None
        filename = parte.get_filename()
        cd = parte.get('Content-Disposition', '')
        if cd:
            for token in cd.split(';'):
                token = token.strip()
                if token.startswith('name='):
                    nome = token.split('=', 1)[1].strip('"')
        if nome is None:
            continue
        payload = parte.get_payload(decode=True)
        if payload is None:
            payload = b''

        if filename:
            files.append({
                'nome': nome,
                'filename': filename,
                'corpo': payload,
            })
        else:
            campi[nome] = payload.decode('utf-8', errors='replace')

    return campi, files


def _contesto_lezione(lesson_root: Path, cfg: Config) -> Context:
    """Crea un Context pronto per operare su una lezione già esistente."""
    lesson = Lesson(lesson_root)
    lesson.ensure()
    return Context(lesson, cfg, build_adapters(cfg))


def _ricompila_pdf(lesson_root: Path, cfg: Config, pdf_output: Path) -> None:
    """Ricompila il libro.pdf di una lezione a partire dal template già copiato in output/."""
    ctx = _contesto_lezione(lesson_root, cfg)
    template = Path(cfg.book_dir)
    if not (template / cfg.book_main).exists():
        raise FileNotFoundError(f"Template non valido: {template}")
    book = lesson_root / "output"
    ctx.ad.typst.compile(book / cfg.book_main, pdf_output)


# ---- Endpoint per modificare PDF esistenti -----------------------------------

class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype, extra=None):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
            # Il client ha chiuso la connessione (ricarica pagina, scheda chiusa): non è un errore del server
            pass

    def do_GET(self):
        path = urlparse(self.path).path

        if path.startswith("/api/generazioni/"):
            job_id = path.removeprefix("/api/generazioni/")
            if not GENERATION_ID.fullmatch(job_id):
                return self._json(404, {"errore": "Elaborazione non trovata"})
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                result = dict(job) if job else None
            if result is None:
                return self._json(404, {"errore": "Elaborazione non trovata"})
            result.pop("nome", None)
            body = json.dumps(result).encode("utf-8")
            return self._send(200, body, "application/json", {"Cache-Control": "no-store"})

        if path == "/":
            if not INDEX_FILE.is_file():
                return self._send(500, b"File index.html mancante", "text/plain; charset=utf-8")
            html = INDEX_FILE.read_text(encoding="utf-8")
            html = html.replace('href="style.css"', f'href="style.css?v={ASSET_VERSION}"')
            html = html.replace('src="app.js"', f'src="app.js?v={ASSET_VERSION}"')
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8",
                              {"Cache-Control": "no-store"})

        if path == "/api/materie":
            body = json.dumps(scan()).encode("utf-8")
            return self._send(200, body, "application/json", {"Cache-Control": "no-store"})

        if path.startswith("/api/lezione/meta"):
            qs = parse_qs(urlparse(self.path).query)
            materia = (qs.get("materia") or [""])[0]
            pdf = (qs.get("pdf") or [""])[0]
            try:
                meta = leggi_meta_pdf(materia, pdf)
                body = json.dumps(meta).encode("utf-8")
                return self._send(200, body, "application/json", {"Cache-Control": "no-store"})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})

        if path.startswith("/api/lezione/typst"):
            qs = parse_qs(urlparse(self.path).query)
            materia = (qs.get("materia") or [""])[0]
            pdf = (qs.get("pdf") or [""])[0]
            try:
                meta = leggi_meta_pdf(materia, pdf)
                lezione_root = Path(meta["lezione_root"])
                typst_path = _percorso_file_typst(lezione_root)
                if typst_path is None:
                    raise ValueError("File .typ della lezione non trovato")
                contenuto = typst_path.read_text(encoding="utf-8")
                body = json.dumps({"contenuto": contenuto, "file": typst_path.name}).encode("utf-8")
                return self._send(200, body, "application/json", {"Cache-Control": "no-store"})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})

        if path.startswith("/api/lezione/immagini"):
            qs = parse_qs(urlparse(self.path).query)
            materia = (qs.get("materia") or [""])[0]
            pdf = (qs.get("pdf") or [""])[0]
            try:
                meta = leggi_meta_pdf(materia, pdf)
                lezione_root = Path(meta["lezione_root"])
                typst_path = _percorso_file_typst(lezione_root)
                if typst_path is None:
                    raise ValueError("File .typ della lezione non trovato")
                contenuto = typst_path.read_text(encoding="utf-8")
                immagini = []
                for m in re.finditer(r'image\(\s*"([^"]+)"', contenuto):
                    percorso = m.group(1)
                    posizione = _trova_posizione_immagine(contenuto, percorso)
                    immagini.append({"percorso": percorso, "posizione": posizione})
                body = json.dumps({"immagini": immagini}).encode("utf-8")
                return self._send(200, body, "application/json", {"Cache-Control": "no-store"})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})

        if path.startswith("/api/lezione/sezioni"):
            qs = parse_qs(urlparse(self.path).query)
            materia = (qs.get("materia") or [""])[0]
            pdf = (qs.get("pdf") or [""])[0]
            try:
                meta = leggi_meta_pdf(materia, pdf)
                lezione_root = Path(meta["lezione_root"])
                typst_path = _percorso_file_typst(lezione_root)
                if typst_path is None:
                    return self._json(400, {"errore": "File .typ della lezione non trovato"})
                contenuto = typst_path.read_text(encoding="utf-8")
                sezioni = _estrai_sezioni_typst(contenuto)
                body = json.dumps({"sezioni": sezioni}).encode("utf-8")
                return self._send(200, body, "application/json", {"Cache-Control": "no-store"})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})

        if path.startswith("/api/lezione/immagine"):
            qs = parse_qs(urlparse(self.path).query)
            materia = (qs.get("materia") or [""])[0]
            pdf = (qs.get("pdf") or [""])[0]
            immagine = (qs.get("immagine") or [""])[0]
            try:
                meta = leggi_meta_pdf(materia, pdf)
                lezione_root = Path(meta["lezione_root"])
                typst_path = _percorso_file_typst(lezione_root)
                if typst_path is None:
                    return self._json(404, {"errore": "File .typ della lezione non trovato"})
                lessons_dir = typst_path.parent
                stem = typst_path.stem
                nome_file = Path(immagine).name
                target = (lessons_dir / "images" / stem / nome_file).resolve()
                # sicurezza: deve stare dentro lessons_dir della lezione
                if lessons_dir not in target.parents or not target.is_file():
                    return self._json(404, {"errore": "Immagine non trovata"})
                ctype, _ = mimetypes.guess_type(str(target))
                if not ctype:
                    ctype = "application/octet-stream"
                body = target.read_bytes()
                return self._send(200, body, ctype, {"Cache-Control": "no-store"})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})

        tipo = TIPI_STATICI.get(Path(path).suffix.lower())
        if tipo:
            file = file_statico(path)
            if file:
                body = file.read_bytes()
                if Path(path).suffix.lower() in {".js", ".mjs"}:
                    body = _version_modules(body.decode("utf-8")).encode("utf-8")
                cache = "no-store" if Path(path).suffix.lower() in {".js", ".css"} else "max-age=86400"
                return self._send(200, body, tipo, {"Cache-Control": cache})

        if path.startswith("/pdf/"):
            parts = unquote(path[len("/pdf/"):]).split("/")
            if len(parts) == 2:
                target = (PDF_DIR / parts[0] / parts[1]).resolve()
                # impedisce di uscire dalla cartella pdf (path traversal)
                if (PDF_DIR in target.parents and target.is_file()
                        and target.suffix.lower() == ".pdf"):
                    return self._send(200, target.read_bytes(), "application/pdf",
                                      {"Content-Disposition": "inline"})

        self._send(404, b"Non trovato", "text/plain; charset=utf-8")

    def _json(self, code, obj):
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

    def do_POST(self):
        """POST /api/materie           {"nome": "Fisica"}                     -> crea pdf/Fisica
        POST /api/materie/rinomina  {"vecchio": "Fisica", "nome": "Chimica"} -> rinomina la cartella
        POST /api/pdf/rinomina      {"materia": "Fisica", "vecchio": "a.pdf", "nome": "b"} -> rinomina il file"""
        parsed = urlparse(self.path)
        route = parsed.path
        #print(f"POST {route} from {self.client_address}")
        if route not in ("/api/materie", "/api/materie/rinomina", "/api/pdf/rinomina",
                         "/api/materie/ordine", "/api/pdf/ordine",
                         "/api/materie/elimina", "/api/pdf/elimina",
                         "/api/bozze/salva", "/api/bozze/elimina", "/api/bozze/file",
                         "/api/bozze/genera",
                         "/api/lezione/modifica-typst", "/api/lezione/rigenera-da-bozza",
                         "/api/lezione/rimuovi-immagine", "/api/lezione/rimuovi-immagini",
                         "/api/lezione/sezioni", "/api/lezione/aggiungi-immagine"):
            return self._send(404, b"Non trovato", "text/plain; charset=utf-8")
        if route == "/api/bozze/file":                 # file grezzo (non JSON): si legge a blocchi
            return self._bozza_file(parse_qs(parsed.query))
        if route == "/api/lezione/aggiungi-immagine":
            print(f"POST {route} from {self.client_address}")
            return self._aggiungi_immagine()
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(min(length, 1_000_000)) or b"{}")
            nome = str(data.get("nome", "")).strip()
            vecchio = str(data.get("vecchio", "")).strip()
            materia = str(data.get("materia", "")).strip()
            ordine = data.get("ordine")
        except (ValueError, AttributeError):
            return self._json(400, {"errore": "Richiesta non valida"})

        if route == "/api/materie/rinomina":
            return self._rinomina(vecchio, nome)
        if route == "/api/pdf/rinomina":
            return self._rinomina_pdf(materia, vecchio, nome)
        if route == "/api/materie/ordine":
            return self._ordine_materie(ordine)
        if route == "/api/pdf/ordine":
            return self._ordine_pdf(materia, ordine)
        if route == "/api/materie/elimina":
            return self._elimina_materia(nome)
        if route == "/api/pdf/elimina":
            return self._elimina_pdf(materia, nome)
        if route == "/api/bozze/salva":
            return self._bozza_salva(data)
        if route == "/api/bozze/elimina":
            return self._bozza_elimina(materia, str(data.get("id", "")))
        if route == "/api/bozze/genera":
            try:
                return self._json(202, start_generation(materia, str(data.get("id", ""))))
            except ValueError as e:
                return self._json(400, {"errore": str(e)})
            except FileExistsError as e:
                return self._json(409, {"errore": str(e)})

        if route == "/api/lezione/modifica-typst":
            try:
                contenuto = str(data.get("contenuto", ""))
                materia = str(data.get("materia", "")).strip()
                pdf = str(data.get("pdf", "")).strip()
                meta = leggi_meta_pdf(materia, pdf)
                lezione_root = Path(meta["lezione_root"])
                typst_path = _percorso_file_typst(lezione_root)
                if typst_path is None:
                    return self._json(400, {"errore": "File .typ della lezione non trovato"})
                typst_path.write_text(contenuto, encoding="utf-8")
                cfg = load_config(CONFIG_FILE)
                template = Path(cfg.book_dir)
                cfg.book_dir = str(template if template.is_absolute() else PROJECT_ROOT / template)
                pdf_output = lezione_root / "output" / "libro.pdf"
                _ricompila_pdf(lezione_root, cfg, pdf_output)
                target_dir = (PDF_DIR / materia).resolve()
                target = target_dir / pdf
                with target.open("wb") as destinazione:
                    with pdf_output.open("rb") as sorgente:
                        shutil.copyfileobj(sorgente, destinazione)
                return self._json(200, {"ok": True})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})
            except Exception as e:
                return self._json(500, {"errore": str(e)})

        if route == "/api/lezione/rigenera-da-bozza":
            try:
                materia = str(data.get("materia", "")).strip()
                pdf = str(data.get("pdf", "")).strip()
                bozza_id = str(data.get("bozza_id", "")).strip()
                if not bozza_id:
                    return self._json(400, {"errore": "Bozza non specificata"})
                meta = leggi_meta_pdf(materia, pdf)
                lezione_root = Path(meta["lezione_root"])
                cartella = (PDF_DIR / materia).resolve()
                draft = next((b for b in bozze.elenca(cartella) if b["id"] == bozza_id), None)
                if draft is None:
                    return self._json(404, {"errore": "Bozza non trovata"})
                groups = _draft_source_files(materia, bozza_id)
                lesson = Lesson(lezione_root)
                lesson.ensure()
                for kind, entries in groups.items():
                    for index, (_, source) in enumerate(entries, start=1):
                        suffix = source.suffix.lower()
                        if kind == "audio":
                            target_name = f"registrazione{suffix}"
                        elif kind == "slides":
                            target_name = f"slide{suffix}"
                        else:
                            target_name = f"appunti-{index:02d}{suffix}"
                        shutil.copy2(source, lesson.input_dir / target_name)
                (lesson.input_dir / "lesson.toml").write_text(
                    "title = " + json.dumps(draft["nome"], ensure_ascii=False) + "\n"
                    "header = " + json.dumps(draft["nome"], ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                cfg = load_config(CONFIG_FILE)
                template = Path(cfg.book_dir)
                cfg.book_dir = str(template if template.is_absolute() else PROJECT_ROOT / template)
                cfg.book_subject = materia
                run_pipeline(lesson, cfg, force=True)
                generated_pdf = lesson.out_dir / "libro.pdf"
                if not generated_pdf.is_file():
                    raise FileNotFoundError("La pipeline non ha prodotto il PDF")
                target_dir = (PDF_DIR / materia).resolve()
                target = target_dir / pdf
                with target.open("wb") as destinazione:
                    with generated_pdf.open("rb") as sorgente:
                        shutil.copyfileobj(sorgente, destinazione)
                meta["materiali"] = {
                    "audio": [n for n, _ in groups["audio"]],
                    "slides": [n for n, _ in groups["slides"]],
                    "notes": [n for n, _ in groups["notes"]],
                }
                meta["rigenerato"] = time.time()
                _percorso_meta_pdf(materia, pdf).write_text(
                    json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
                try:
                    bozze.elimina(PDF_DIR, materia, bozza_id)
                except (OSError, bozze.ErroreBozza):
                    pass
                return self._json(200, {"ok": True})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})
            except FileExistsError as e:
                return self._json(409, {"errore": str(e)})
            except Exception as e:
                return self._json(500, {"errore": str(e)})

        if route == "/api/lezione/rimuovi-immagine":
            try:
                materia = str(data.get("materia", "")).strip()
                pdf = str(data.get("pdf", "")).strip()
                immagine = str(data.get("immagine", "")).strip()
                meta = leggi_meta_pdf(materia, pdf)
                lezione_root = Path(meta["lezione_root"])
                typst_path = _percorso_file_typst(lezione_root)
                if typst_path is None:
                    return self._json(400, {"errore": "File .typ della lezione non trovato"})
                contenuto = typst_path.read_text(encoding="utf-8")
                linee = contenuto.splitlines()
                pattern = 'image("' + immagine + '"'
                nuove_linee = [l for l in linee if pattern not in l]
                if len(nuove_linee) == len(linee):
                    return self._json(404, {"errore": "Immagine non trovata nel documento"})
                typst_path.write_text("\n".join(nuove_linee) + "\n", encoding="utf-8")
                cfg = load_config(CONFIG_FILE)
                template = Path(cfg.book_dir)
                cfg.book_dir = str(template if template.is_absolute() else PROJECT_ROOT / template)
                pdf_output = lezione_root / "output" / "libro.pdf"
                _ricompila_pdf(lezione_root, cfg, pdf_output)
                target_dir = (PDF_DIR / materia).resolve()
                target = target_dir / pdf
                with target.open("wb") as destinazione:
                    with pdf_output.open("rb") as sorgente:
                        shutil.copyfileobj(sorgente, destinazione)
                return self._json(200, {"ok": True})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})
            except Exception as e:
                return self._json(500, {"errore": str(e)})

        if route == "/api/lezione/rimuovi-immagini":
            # Elimina più immagini in una volta e ricompila il PDF una sola volta
            try:
                materia = str(data.get("materia", "")).strip()
                pdf = str(data.get("pdf", "")).strip()
                immagini = data.get("immagini")
                if not isinstance(immagini, list) or not immagini:
                    return self._json(400, {"errore": "Nessuna immagine specificata"})
                meta = leggi_meta_pdf(materia, pdf)
                lezione_root = Path(meta["lezione_root"])
                typst_path = _percorso_file_typst(lezione_root)
                if typst_path is None:
                    return self._json(400, {"errore": "File .typ della lezione non trovato"})
                contenuto = typst_path.read_text(encoding="utf-8")
                linee = contenuto.splitlines()
                totale_rimosse = 0
                nuove_linee = []
                for linea in linee:
                    contiene = any(('image("' + img + '"') in linea for img in immagini)
                    if contiene:
                        totale_rimosse += 1
                    else:
                        nuove_linee.append(linea)
                if totale_rimosse == 0:
                    return self._json(404, {"errore": "Nessuna immagine trovata nel documento"})
                typst_path.write_text("\n".join(nuove_linee) + "\n", encoding="utf-8")
                cfg = load_config(CONFIG_FILE)
                template = Path(cfg.book_dir)
                cfg.book_dir = str(template if template.is_absolute() else PROJECT_ROOT / template)
                pdf_output = lezione_root / "output" / "libro.pdf"
                _ricompila_pdf(lezione_root, cfg, pdf_output)
                target_dir = (PDF_DIR / materia).resolve()
                target = target_dir / pdf
                with target.open("wb") as destinazione:
                    with pdf_output.open("rb") as sorgente:
                        shutil.copyfileobj(sorgente, destinazione)
                return self._json(200, {"ok": True, "rimosse": totale_rimosse})
            except ValueError as e:
                return self._json(400, {"errore": str(e)})
            except Exception as e:
                return self._json(500, {"errore": str(e)})
        errore = valida_nome(nome)
        if errore:
            return self._json(400, {"errore": errore})

        try:
            PDF_DIR.mkdir(exist_ok=True)
            if any(d.name.lower() == nome.lower() for d in PDF_DIR.iterdir() if d.is_dir()):
                return self._json(409, {"errore": "Esiste gia una materia con questo nome"})
            (PDF_DIR / nome).mkdir()
        except FileExistsError:
            return self._json(409, {"errore": "Esiste gia una materia con questo nome"})
        except OSError:
            return self._json(500, {"errore": "Impossibile creare la cartella"})
        self._json(201, {"ok": True, "nome": nome})

    def _rinomina(self, vecchio, nuovo):
        errore = valida_nome(nuovo)
        if errore:
            return self._json(400, {"errore": errore})
        sorgente = (PDF_DIR / vecchio).resolve()
        # la materia da rinominare deve essere una cartella direttamente dentro "pdf"
        if sorgente.parent != PDF_DIR or not sorgente.is_dir():
            return self._json(404, {"errore": "Materia non trovata"})
        try:
            if any(d.name.lower() == nuovo.lower() and d.name != vecchio
                   for d in PDF_DIR.iterdir() if d.is_dir()):
                return self._json(409, {"errore": "Esiste gia una materia con questo nome"})
            sorgente.rename(PDF_DIR / nuovo)
            ordine_rinomina_materia(vecchio, nuovo)
        except OSError:
            return self._json(500, {"errore": "Impossibile rinominare la cartella"})
        self._json(200, {"ok": True, "nome": nuovo})

    def _rinomina_pdf(self, materia, vecchio, nuovo):
        if nuovo.lower().endswith(".pdf"):  # l'estensione viene mantenuta in automatico
            nuovo = nuovo[:-4].strip()
        errore = valida_nome(nuovo)
        if errore:
            return self._json(400, {"errore": errore})
        cartella = (PDF_DIR / materia).resolve()
        if cartella.parent != PDF_DIR or not cartella.is_dir():
            return self._json(404, {"errore": "Materia non trovata"})
        sorgente = (cartella / vecchio).resolve()
        if (sorgente.parent != cartella or not sorgente.is_file()
                or sorgente.suffix.lower() != ".pdf"):
            return self._json(404, {"errore": "PDF non trovato"})
        nuovo_file = nuovo + sorgente.suffix
        try:
            if any(f.name.lower() == nuovo_file.lower() and f.name != vecchio
                   for f in cartella.iterdir() if f.is_file()):
                return self._json(409, {"errore": "Esiste gia un file con questo nome"})
            sorgente.rename(cartella / nuovo_file)
            ordine_rinomina_pdf(materia, vecchio, nuovo_file)
        except OSError:
            return self._json(500, {"errore": "Impossibile rinominare il file"})
        self._json(200, {"ok": True, "nome": nuovo_file})

    def _ordine_materie(self, ordine):
        """POST /api/materie/ordine  {"ordine": ["Storia", "Italiano", ...]}"""
        if not isinstance(ordine, list):
            return self._json(400, {"errore": "Richiesta non valida"})
        try:
            esistenti = {d.name for d in PDF_DIR.iterdir() if d.is_dir()}
            dati = leggi_ordine()
            dati["materie"] = [n for n in ordine if isinstance(n, str) and n in esistenti]
            salva_ordine(dati)
        except OSError:
            return self._json(500, {"errore": "Impossibile salvare l'ordine"})
        self._json(200, {"ok": True})

    def _ordine_pdf(self, materia, ordine):
        """POST /api/pdf/ordine  {"materia": "Storia", "ordine": ["b.pdf", "a.pdf"]}"""
        cartella = (PDF_DIR / materia).resolve()
        if not isinstance(ordine, list):
            return self._json(400, {"errore": "Richiesta non valida"})
        if cartella.parent != PDF_DIR or not cartella.is_dir():
            return self._json(404, {"errore": "Materia non trovata"})
        try:
            esistenti = {f.name for f in cartella.iterdir() if f.is_file()}
            dati = leggi_ordine()
            dati["pdf"][materia] = [n for n in ordine if isinstance(n, str) and n in esistenti]
            salva_ordine(dati)
        except OSError:
            return self._json(500, {"errore": "Impossibile salvare l'ordine"})
        self._json(200, {"ok": True})

    def _elimina_materia(self, nome):
        """POST /api/materie/elimina  {"nome": "Fisica"}  ->  cancella la cartella pdf/Fisica e tutto il suo contenuto."""
        cartella = (PDF_DIR / nome).resolve()
        # deve essere una cartella direttamente dentro "pdf" (niente percorsi strani o collegamenti simbolici)
        if not nome or cartella.parent != PDF_DIR or not cartella.is_dir():
            return self._json(404, {"errore": "Materia non trovata"})
        try:
            shutil.rmtree(cartella)
        except OSError:
            return self._json(500, {"errore": "Impossibile eliminare la cartella"})
        ordine_elimina_materia(nome)
        self._json(200, {"ok": True})

    def _elimina_pdf(self, materia, nome):
        """POST /api/pdf/elimina  {"materia": "Fisica", "nome": "dispensa.pdf"}  ->  cancella solo quel file."""
        cartella = (PDF_DIR / materia).resolve()
        if cartella.parent != PDF_DIR or not cartella.is_dir():
            return self._json(404, {"errore": "Materia non trovata"})
        file = (cartella / nome).resolve()
        if file.parent != cartella or not file.is_file() or file.suffix.lower() != ".pdf":
            return self._json(404, {"errore": "PDF non trovato"})
        try:
            file.unlink()
        except OSError:
            return self._json(500, {"errore": "Impossibile eliminare il file"})
        ordine_elimina_pdf(materia, nome)
        self._json(200, {"ok": True})

    def _bozza_salva(self, dati):
        """POST /api/bozze/salva  {id, materiaPrecedente, materia, nome, opzioni, files:[{nome, chiave, dimensione, tipo}]}"""
        try:
            return self._json(200, bozze.salva(PDF_DIR, dati))
        except bozze.ErroreBozza as e:
            return self._json(e.codice, {"errore": e.messaggio})
        except OSError:
            return self._json(500, {"errore": "Impossibile salvare la bozza"})

    def _bozza_elimina(self, materia, id_):
        """POST /api/bozze/elimina  {materia, id}"""
        try:
            bozze.elimina(PDF_DIR, materia, id_)
            return self._json(200, {"ok": True})
        except bozze.ErroreBozza as e:
            return self._json(e.codice, {"errore": e.messaggio})
        except OSError:
            return self._json(500, {"errore": "Impossibile eliminare la bozza"})

    def _bozza_file(self, query):
        """POST /api/bozze/file?materia=..&id=..&chiave=..  (corpo = contenuto del file)"""
        valore = lambda chiave: (query.get(chiave) or [""])[0]
        try:
            if self.headers.get("Content-Length") is None:
                raise bozze.ErroreBozza(411, "Lunghezza del file mancante")
            lunghezza = int(self.headers["Content-Length"])
            bozze.scrivi_file(PDF_DIR, valore("materia"), valore("id"), valore("chiave"), self.rfile, lunghezza)
            return self._json(200, {"ok": True})
        except bozze.ErroreBozza as e:
            return self._json(e.codice, {"errore": e.messaggio})
        except ValueError:
            return self._json(400, {"errore": "Richiesta non valida"})
        except OSError:
            return self._json(500, {"errore": "Impossibile salvare il file"})

    def _aggiungi_immagine(self):
        """POST /api/lezione/aggiungi-immagine  (multipart: file + campi materia, pdf, sezione, posizione, didascalia)"""
        try:
            campi, files = _parse_multipart(self)
            if not files:
                return self._json(400, {"errore": "Nessun file immagine ricevuto"})
            file_item = files[0]

            materia = str(campi.get("materia", "")).strip()
            pdf = str(campi.get("pdf", "")).strip()
            sezione = str(campi.get("sezione", "")).strip()
            posizione = str(campi.get("posizione", "inizio")).strip()
            didascalia = str(campi.get("didascalia", "")).strip()

            if not materia or not pdf or not sezione:
                return self._json(400, {"errore": "Dati mancanti"})

            meta = leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            typst_path = _percorso_file_typst(lezione_root)
            if typst_path is None:
                return self._json(400, {"errore": "File .typ della lezione non trovato"})

            lessons_dir = typst_path.parent
            stem = typst_path.stem
            images_dir = lessons_dir / "images" / stem
            images_dir.mkdir(parents=True, exist_ok=True)

            nome_file = os.path.basename(file_item["filename"])
            nome_file = "".join(c if c.isalnum() or c in "._-" else "_" for c in nome_file)
            target = images_dir / nome_file
            if target.exists():
                base, ext = os.path.splitext(nome_file)
                n = 2
                while target.exists():
                    target = images_dir / f"{base} ({n}){ext}"
                    n += 1
            with target.open("wb") as out:
                out.write(file_item["corpo"])

            percorso_relativo = f"images/{stem}/{target.name}"

            contenuto = typst_path.read_text(encoding="utf-8")
            nuovo_contenuto = _inserisci_immagine_typst(
                contenuto, sezione, posizione, percorso_relativo, didascalia
            )
            typst_path.write_text(nuovo_contenuto, encoding="utf-8")

            cfg = load_config(CONFIG_FILE)
            template = Path(cfg.book_dir)
            cfg.book_dir = str(template if template.is_absolute() else PROJECT_ROOT / template)
            pdf_output = lezione_root / "output" / "libro.pdf"
            _ricompila_pdf(lezione_root, cfg, pdf_output)

            target_dir = (PDF_DIR / materia).resolve()
            target_pdf = target_dir / pdf
            with target_pdf.open("wb") as destinazione:
                with pdf_output.open("rb") as sorgente:
                    shutil.copyfileobj(sorgente, destinazione)

            return self._json(200, {"ok": True})
        except ValueError as e:
            return self._json(400, {"errore": str(e)})
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self._json(500, {"errore": str(e)})

    def log_message(self, *args):
        pass  # niente log rumorosi nel terminale


def main():
    ensure_sample_data()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    server = ThreadingHTTPServer((HOST, port), Handler)
    url = f"http://{HOST}:{port}/?v={ASSET_VERSION}"
    print(f"App avviata su {url}  (Ctrl+C per fermarla)")
    threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nChiuso.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
