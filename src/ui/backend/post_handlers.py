"""Handler per le richieste POST dell'interfaccia UI."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import config_ui as C
from . import bozze
from . import drafts
from . import generation
from . import lesson_meta
from . import multipart_parser
from . import ordering
from . import validation
from ...config import load_config
from ...context import Lesson
from ...pipeline import run_pipeline


def _formato_immagine(corpo: bytes) -> str | None:
    """Riconosce il formato reale dai magic bytes e restituisce l'estensione giusta.

    Il nome scelto dall'utente puo mentire (es. un JPEG rinominato .png): Typst
    decodifica in base all'estensione, quindi va corretta prima di salvare.
    """
    if corpo.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if corpo.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if corpo.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if corpo[:4] == b"RIFF" and corpo[8:12] == b"WEBP":
        return ".webp"
    inizio = corpo[:512].lstrip().lower()
    if inizio.startswith(b"<svg") or (inizio.startswith(b"<?xml") and b"<svg" in inizio):
        return ".svg"
    return None


def handle_post(self):
    """Gestisce tutte le richieste POST (spostato da Handler.do_POST)."""
    parsed = urlparse(self.path)
    route = parsed.path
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
            return self._json(202, generation.start_generation(materia, str(data.get("id", ""))))
        except ValueError as e:
            return self._json(400, {"errore": str(e)})
        except FileExistsError as e:
            return self._json(409, {"errore": str(e)})

    if route == "/api/lezione/modifica-typst":
        try:
            contenuto = str(data.get("contenuto", ""))
            materia = str(data.get("materia", "")).strip()
            pdf = str(data.get("pdf", "")).strip()
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            typst_path = lesson_meta._percorso_file_typst(lezione_root)
            if typst_path is None:
                return self._json(400, {"errore": "File .typ della lezione non trovato"})
            typst_path.write_text(contenuto, encoding="utf-8")
            cfg = load_config(C.CONFIG_FILE)
            template = Path(cfg.book_dir)
            cfg.book_dir = str(template if template.is_absolute() else C.PROJECT_ROOT / template)
            pdf_output = lezione_root / "output" / "libro.pdf"
            lesson_meta._ricompila_pdf(lezione_root, cfg, pdf_output)
            target_dir = (C.PDF_DIR / materia).resolve()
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
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            cartella = (C.PDF_DIR / materia).resolve()
            draft = next((b for b in bozze.elenca(cartella) if b["id"] == bozza_id), None)
            if draft is None:
                return self._json(404, {"errore": "Bozza non trovata"})
            groups = drafts._draft_source_files(materia, bozza_id)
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
            cfg = load_config(C.CONFIG_FILE)
            template = Path(cfg.book_dir)
            cfg.book_dir = str(template if template.is_absolute() else C.PROJECT_ROOT / template)
            cfg.book_subject = materia
            run_pipeline(lesson, cfg, force=True)
            generated_pdf = lesson.out_dir / "libro.pdf"
            if not generated_pdf.is_file():
                raise FileNotFoundError("La pipeline non ha prodotto il PDF")
            target_dir = (C.PDF_DIR / materia).resolve()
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
            lesson_meta._percorso_meta_pdf(materia, pdf).write_text(
                json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            try:
                bozze.elimina(C.PDF_DIR, materia, bozza_id)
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
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            typst_path = lesson_meta._percorso_file_typst(lezione_root)
            if typst_path is None:
                return self._json(400, {"errore": "File .typ della lezione non trovato"})
            contenuto = typst_path.read_text(encoding="utf-8")
            linee = contenuto.splitlines()
            pattern = 'image("' + immagine + '"'
            nuove_linee = [l for l in linee if pattern not in l]
            if len(nuove_linee) == len(linee):
                return self._json(404, {"errore": "Immagine non trovata nel documento"})
            typst_path.write_text("\n".join(nuove_linee) + "\n", encoding="utf-8")
            cfg = load_config(C.CONFIG_FILE)
            template = Path(cfg.book_dir)
            cfg.book_dir = str(template if template.is_absolute() else C.PROJECT_ROOT / template)
            pdf_output = lezione_root / "output" / "libro.pdf"
            lesson_meta._ricompila_pdf(lezione_root, cfg, pdf_output)
            target_dir = (C.PDF_DIR / materia).resolve()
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
        try:
            materia = str(data.get("materia", "")).strip()
            pdf = str(data.get("pdf", "")).strip()
            immagini = data.get("immagini")
            if not isinstance(immagini, list) or not immagini:
                return self._json(400, {"errore": "Nessuna immagine specificata"})
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            typst_path = lesson_meta._percorso_file_typst(lezione_root)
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
            cfg = load_config(C.CONFIG_FILE)
            template = Path(cfg.book_dir)
            cfg.book_dir = str(template if template.is_absolute() else C.PROJECT_ROOT / template)
            pdf_output = lezione_root / "output" / "libro.pdf"
            lesson_meta._ricompila_pdf(lezione_root, cfg, pdf_output)
            target_dir = (C.PDF_DIR / materia).resolve()
            target = target_dir / pdf
            with target.open("wb") as destinazione:
                with pdf_output.open("rb") as sorgente:
                    shutil.copyfileobj(sorgente, destinazione)
            return self._json(200, {"ok": True, "rimosse": totale_rimosse})
        except ValueError as e:
            return self._json(400, {"errore": str(e)})
        except Exception as e:
            return self._json(500, {"errore": str(e)})

    errore = validation.valida_nome(nome)
    if errore:
        return self._json(400, {"errore": errore})

    try:
        C.PDF_DIR.mkdir(exist_ok=True)
        if any(d.name.lower() == nome.lower() for d in C.PDF_DIR.iterdir() if d.is_dir()):
            return self._json(409, {"errore": "Esiste gia una materia con questo nome"})
        (C.PDF_DIR / nome).mkdir()
    except FileExistsError:
        return self._json(409, {"errore": "Esiste gia una materia con questo nome"})
    except OSError:
        return self._json(500, {"errore": "Impossibile creare la cartella"})
    self._json(201, {"ok": True, "nome": nome})


def _rinomina(self, vecchio, nuovo):
    errore = validation.valida_nome(nuovo)
    if errore:
        return self._json(400, {"errore": errore})
    sorgente = (C.PDF_DIR / vecchio).resolve()
    # la materia da rinominare deve essere una cartella direttamente dentro "pdf"
    if sorgente.parent != C.PDF_DIR or not sorgente.is_dir():
        return self._json(404, {"errore": "Materia non trovata"})
    try:
        if any(d.name.lower() == nuovo.lower() and d.name != vecchio
               for d in C.PDF_DIR.iterdir() if d.is_dir()):
            return self._json(409, {"errore": "Esiste gia una materia con questo nome"})
        sorgente.rename(C.PDF_DIR / nuovo)
        ordering.ordine_rinomina_materia(vecchio, nuovo)
    except OSError:
        return self._json(500, {"errore": "Impossibile rinominare la cartella"})
    self._json(200, {"ok": True, "nome": nuovo})


def _rinomina_pdf(self, materia, vecchio, nuovo):
    if nuovo.lower().endswith(".pdf"):  # l'estensione viene mantenuta in automatico
        nuovo = nuovo[:-4].strip()
    errore = validation.valida_nome(nuovo)
    if errore:
        return self._json(400, {"errore": errore})
    cartella = (C.PDF_DIR / materia).resolve()
    if cartella.parent != C.PDF_DIR or not cartella.is_dir():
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
        ordering.ordine_rinomina_pdf(materia, vecchio, nuovo_file)
    except OSError:
        return self._json(500, {"errore": "Impossibile rinominare il file"})
    self._json(200, {"ok": True, "nome": nuovo_file})


def _ordine_materie(self, ordine):
    """POST /api/materie/ordine  {"ordine": ["Storia", "Italiano", ...]}"""
    if not isinstance(ordine, list):
        return self._json(400, {"errore": "Richiesta non valida"})
    try:
        esistenti = {d.name for d in C.PDF_DIR.iterdir() if d.is_dir()}
        dati = ordering.leggi_ordine()
        dati["materie"] = [n for n in ordine if isinstance(n, str) and n in esistenti]
        ordering.salva_ordine(dati)
    except OSError:
        return self._json(500, {"errore": "Impossibile salvare l'ordine"})
    self._json(200, {"ok": True})


def _ordine_pdf(self, materia, ordine):
    """POST /api/pdf/ordine  {"materia": "Storia", "ordine": ["b.pdf", "a.pdf"]}"""
    cartella = (C.PDF_DIR / materia).resolve()
    if not isinstance(ordine, list):
        return self._json(400, {"errore": "Richiesta non valida"})
    if cartella.parent != C.PDF_DIR or not cartella.is_dir():
        return self._json(404, {"errore": "Materia non trovata"})
    try:
        esistenti = {f.name for f in cartella.iterdir() if f.is_file()}
        dati = ordering.leggi_ordine()
        dati["pdf"][materia] = [n for n in ordine if isinstance(n, str) and n in esistenti]
        ordering.salva_ordine(dati)
    except OSError:
        return self._json(500, {"errore": "Impossibile salvare l'ordine"})
    self._json(200, {"ok": True})


def _elimina_materia(self, nome):
    """POST /api/materie/elimina  {"nome": "Fisica"}  ->  cancella la cartella pdf/Fisica e tutto il suo contenuto."""
    cartella = (C.PDF_DIR / nome).resolve()
    # deve essere una cartella direttamente dentro "pdf" (niente percorsi strani o collegamenti simbolici)
    if not nome or cartella.parent != C.PDF_DIR or not cartella.is_dir():
        return self._json(404, {"errore": "Materia non trovata"})
    try:
        shutil.rmtree(cartella)
    except OSError:
        return self._json(500, {"errore": "Impossibile eliminare la cartella"})
    ordering.ordine_elimina_materia(nome)
    self._json(200, {"ok": True})


def _elimina_pdf(self, materia, nome):
    """POST /api/pdf/elimina  {"materia": "Fisica", "nome": "dispensa.pdf"}  ->  cancella solo quel file."""
    cartella = (C.PDF_DIR / materia).resolve()
    if cartella.parent != C.PDF_DIR or not cartella.is_dir():
        return self._json(404, {"errore": "Materia non trovata"})
    file = (cartella / nome).resolve()
    if file.parent != cartella or not file.is_file() or file.suffix.lower() != ".pdf":
        return self._json(404, {"errore": "PDF non trovato"})
    try:
        file.unlink()
    except OSError:
        return self._json(500, {"errore": "Impossibile eliminare il file"})
    ordering.ordine_elimina_pdf(materia, nome)
    self._json(200, {"ok": True})


def _bozza_salva(self, dati):
    """POST /api/bozze/salva  {id, materiaPrecedente, materia, nome, opzioni, files:[{nome, chiave, dimensione, tipo}]}"""
    try:
        return self._json(200, bozze.salva(C.PDF_DIR, dati))
    except bozze.ErroreBozza as e:
        return self._json(e.codice, {"errore": e.messaggio})
    except OSError:
        return self._json(500, {"errore": "Impossibile salvare la bozza"})


def _bozza_elimina(self, materia, id_):
    """POST /api/bozze/elimina  {materia, id}"""
    try:
        bozze.elimina(C.PDF_DIR, materia, id_)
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
        bozze.scrivi_file(C.PDF_DIR, valore("materia"), valore("id"), valore("chiave"), self.rfile, lunghezza)
        return self._json(200, {"ok": True})
    except bozze.ErroreBozza as e:
        return self._json(e.codice, {"errore": e.messaggio})
    except ValueError:
        return self._json(400, {"errore": "Richiesta non valida"})
    except OSError:
        return self._json(500, {"errore": "Impossibile salvare il file"})


def _aggiungi_immagine(self):
    try:
        campi, files = multipart_parser._parse_multipart(self)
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

        meta = lesson_meta.leggi_meta_pdf(materia, pdf)
        lezione_root = Path(meta["lezione_root"])
        typst_path = lesson_meta._percorso_file_typst(lezione_root)
        if typst_path is None:
            return self._json(400, {"errore": "File .typ della lezione non trovato"})

        lessons_dir = typst_path.parent
        stem = typst_path.stem
        images_dir = lessons_dir / "images" / stem
        images_dir.mkdir(parents=True, exist_ok=True)

        formato = _formato_immagine(file_item["corpo"])
        if formato is None:
            return self._json(400, {
                "errore": "Formato immagine non supportato (usa PNG, JPG, GIF, WEBP o SVG)"
            })
        base = os.path.splitext(os.path.basename(file_item["filename"]))[0]
        base = "".join(c if c.isalnum() or c in "._-" else "_" for c in base) or "immagine"
        nome_file = base + formato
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
        nuovo_contenuto = lesson_meta._inserisci_immagine_typst(
            contenuto, sezione, posizione, percorso_relativo, didascalia
        )
        typst_path.write_text(nuovo_contenuto, encoding="utf-8")

        cfg = load_config(C.CONFIG_FILE)
        template = Path(cfg.book_dir)
        cfg.book_dir = str(template if template.is_absolute() else C.PROJECT_ROOT / template)
        pdf_output = lezione_root / "output" / "libro.pdf"
        lesson_meta._ricompila_pdf(lezione_root, cfg, pdf_output)

        target_dir = (C.PDF_DIR / materia).resolve()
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
