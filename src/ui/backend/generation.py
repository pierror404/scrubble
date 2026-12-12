"""Orchestrazione della generazione: avvio e esecuzione della pipeline."""
from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path

from . import config_ui as C
from . import bozze
from . import drafts

from ...config import load_config
from ...context import Context, Lesson
from ...pipeline import STEP_NAMES, run_pipeline
from ...adapters import build_adapters


def _run_generation(job_id: str, materia: str, draft_id: str) -> None:
    try:
        with C.JOBS_LOCK:
            job = C.JOBS[job_id]
            job.update(state="running", step="", i=0, n=len(STEP_NAMES))
            nome = job["nome"]

        groups = drafts._draft_source_files(materia, draft_id)
        lesson_root = C.LESSONS_DIR / f"ui-{draft_id}"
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

        cfg = load_config(C.CONFIG_FILE)
        template = Path(cfg.book_dir)
        cfg.book_dir = str(template if template.is_absolute() else C.PROJECT_ROOT / template)
        cfg.book_subject = materia

        def progress(step: str, _step_state: str, i: int, n: int) -> None:
            drafts._set_job(job_id, state="running", step=step, i=i, n=n)

        run_pipeline(lesson, cfg, force=retry, on_progress=progress)
        generated_pdf = lesson.out_dir / "libro.pdf"
        if not generated_pdf.is_file():
            raise FileNotFoundError("La pipeline è terminata ma non ha prodotto il PDF")

        target_dir = (C.PDF_DIR / materia).resolve()
        if target_dir.parent != C.PDF_DIR or not target_dir.is_dir():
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
            bozze.elimina(C.PDF_DIR, materia, draft_id)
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

        drafts._set_job(job_id, state="done", step="render", i=len(STEP_NAMES), n=len(STEP_NAMES),
                         pdf=target.name, error="")
    except Exception as e:
        drafts._set_job(job_id, state="error", error=str(e) or e.__class__.__name__)
    finally:
        with C.JOBS_LOCK:
            key = (materia, draft_id)
            if C.ACTIVE_JOBS.get(key) == job_id:
                C.ACTIVE_JOBS.pop(key, None)


def start_generation(materia: str, draft_id: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{8}", draft_id or ""):
        raise ValueError("Bozza non trovata")
    drafts._draft_source_files(materia, draft_id)
    cartella = (C.PDF_DIR / materia).resolve()
    draft = next(b for b in bozze.elenca(cartella) if b["id"] == draft_id)
    nome = str(draft["nome"]).strip()
    errore = valida_nome(nome)
    if errore:
        raise ValueError(errore)
    if (cartella / f"{nome}.pdf").exists():
        raise FileExistsError(f'Esiste già un PDF chiamato "{nome}.pdf" in questa materia')

    key = (materia, draft_id)
    with C.JOBS_LOCK:
        existing_id = C.ACTIVE_JOBS.get(key)
        if existing_id:
            return {"id": existing_id}
        job_id = secrets.token_hex(8)
        C.JOBS[job_id] = {
            "id": job_id, "state": "queued", "step": "", "i": 0, "n": len(STEP_NAMES),
            "error": "", "pdf": "", "nome": nome,
        }
        C.ACTIVE_JOBS[key] = job_id
    threading.Thread(target=_run_generation, args=(job_id, materia, draft_id), daemon=True).start()
    return {"id": job_id}


import re
import secrets
from .validation import valida_nome
