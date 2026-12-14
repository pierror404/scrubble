"""Gestione dell'ordine salvato di materie e PDF (file .ordine.json nascosto)."""
from __future__ import annotations

import json
from pathlib import Path

from . import config_ui as C
from . import bozze


def leggi_ordine():
    """Legge l'ordine salvato: {"materie": [nomi], "pdf": {materia: [file]}}."""
    vuoto = {"materie": [], "pdf": {}}
    try:
        dati = json.loads(C.ORDINE_FILE.read_text(encoding="utf-8"))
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
    C.PDF_DIR.mkdir(exist_ok=True)
    C.ORDINE_FILE.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")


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
    nomi = [p.name for p in C.PDF_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")]
    materie = []
    for nome in ordina(nomi, ordine["materie"]):
        files = [f.name for f in (C.PDF_DIR / nome).iterdir() if f.is_file() and f.suffix.lower() == ".pdf"]
        materie.append({"nome": nome, "file": ordina(files, ordine["pdf"].get(nome, [])),
                        "bozze": bozze.elenca(C.PDF_DIR / nome)})
    return materie
