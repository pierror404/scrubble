"""Gestione delle bozze e stato dei job di generazione."""
from __future__ import annotations

import re
import shutil

from . import config_ui as C
from . import bozze


def _draft_source_files(materia: str, draft_id: str) -> dict:
    cartella = (C.PDF_DIR / materia).resolve()
    if not materia or cartella.parent != C.PDF_DIR or not cartella.is_dir():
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

    audio = [(name, path) for name, path in sources if path.suffix.lower() in C.AUDIO_EXT]
    slides = [(name, path) for name, path in sources if path.suffix.lower() == ".pdf"]
    notes = [(name, path) for name, path in sources if path.suffix.lower() in C.NOTE_EXT]
    unsupported = [name for name, path in sources
                   if path.suffix.lower() not in C.AUDIO_EXT | C.NOTE_EXT | {".pdf"}]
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
    with C.JOBS_LOCK:
        if job_id in C.JOBS:
            C.JOBS[job_id].update(updates)
