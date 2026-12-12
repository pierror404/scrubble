"""Gestione file statici e dati di esempio per l'interfaccia UI."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from . import config_ui as C


def file_statico(path):
    """Il file .js/.mjs/.css richiesto, se sta dentro frontend/; altrimenti None."""
    try:
        file = (C.FRONTEND_DIR / path.lstrip("/")).resolve()
    except (OSError, ValueError):
        return None
    # solo dentro frontend/ (niente "..", niente collegamenti simbolici verso l'esterno)
    if C.FRONTEND_DIR not in file.parents or not file.is_file():
        return None
    # esclusi i file nascosti (nomi che iniziano con un punto)
    if any(parte.startswith(".") for parte in file.relative_to(C.FRONTEND_DIR).parts):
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
    if C.PDF_DIR.exists():
        return
    for materia in ("Matematica", "Italiano", "Storia"):
        d = C.PDF_DIR / materia
        d.mkdir(parents=True)
        (d / "Esempio.pdf").write_bytes(make_sample_pdf(materia))
    print(f"Creata la cartella di esempio: {C.PDF_DIR}")
