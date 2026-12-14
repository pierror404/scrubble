"""Handler per le richieste GET dell'interfaccia UI."""
from __future__ import annotations

import json
import mimetypes
import re
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import config_ui as C
from . import lesson_meta
from . import multipart_parser
from . import ordering
from . import static_files
from . import validation


def handle_get(self):
    """Gestisce tutte le richieste GET (spostato da Handler.do_GET)."""
    path = urlparse(self.path).path
    print(f"GET {path} (from {self.client_address[0]})")

    if path.startswith("/api/generazioni/"):
        job_id = path.removeprefix("/api/generazioni/")
        if not C.GENERATION_ID.fullmatch(job_id):
            return self._json(404, {"errore": "Elaborazione non trovata"})
        with C.JOBS_LOCK:
            job = C.JOBS.get(job_id)
            result = dict(job) if job else None
        if result is None:
            return self._json(404, {"errore": "Elaborazione non trovata"})
        result.pop("nome", None)
        body = json.dumps(result).encode("utf-8")
        return self._send(200, body, "application/json", {"Cache-Control": "no-store"})

    if path == "/":
        if not C.INDEX_FILE.is_file():
            return self._send(500, b"File index.html mancante", "text/plain; charset=utf-8")
        html = C.INDEX_FILE.read_text(encoding="utf-8")
        html = html.replace('href="style.css"', f'href="style.css?v={C.ASSET_VERSION}"')
        html = html.replace('src="app.js"', f'src="app.js?v={C.ASSET_VERSION}"')
        return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8",
                          {"Cache-Control": "no-store"})

    if path == "/api/materie":
        body = json.dumps(ordering.scan()).encode("utf-8")
        return self._send(200, body, "application/json", {"Cache-Control": "no-store"})

    if path.startswith("/api/lezione/meta"):
        qs = parse_qs(urlparse(self.path).query)
        materia = (qs.get("materia") or [""])[0]
        pdf = (qs.get("pdf") or [""])[0]
        try:
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            body = json.dumps(meta).encode("utf-8")
            return self._send(200, body, "application/json", {"Cache-Control": "no-store"})
        except ValueError as e:
            return self._json(400, {"errore": str(e)})

    if path.startswith("/api/lezione/typst"):
        qs = parse_qs(urlparse(self.path).query)
        materia = (qs.get("materia") or [""])[0]
        pdf = (qs.get("pdf") or [""])[0]
        try:
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            typst_path = lesson_meta._percorso_file_typst(lezione_root)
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
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            typst_path = lesson_meta._percorso_file_typst(lezione_root)
            if typst_path is None:
                raise ValueError("File .typ della lezione non trovato")
            contenuto = typst_path.read_text(encoding="utf-8")
            immagini = []
            for m in re.finditer(r'image\(\s*"([^"]+)"', contenuto):
                percorso = m.group(1)
                posizione = lesson_meta._trova_posizione_immagine(contenuto, percorso)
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
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            typst_path = lesson_meta._percorso_file_typst(lezione_root)
            if typst_path is None:
                raise ValueError("File .typ della lezione non trovato")
            contenuto = typst_path.read_text(encoding="utf-8")
            sezioni = lesson_meta._estrai_sezioni_typst(contenuto)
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
            meta = lesson_meta.leggi_meta_pdf(materia, pdf)
            lezione_root = Path(meta["lezione_root"])
            typst_path = lesson_meta._percorso_file_typst(lezione_root)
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

    tipo = C.TIPI_STATICI.get(Path(path).suffix.lower())
    if tipo:
        file = static_files.file_statico(path)
        if file:
            body = file.read_bytes()
            if Path(path).suffix.lower() in {".js", ".mjs"}:
                body = C.MODULE_PATH.sub(
                    lambda match: f"{match.group(1)}{match.group(2)}?v={C.ASSET_VERSION}{match.group(1)}",
                    body.decode("utf-8"),
                ).encode("utf-8")
            cache = "no-store" if Path(path).suffix.lower() in {".js", ".css"} else "max-age=86400"
            return self._send(200, body, tipo, {"Cache-Control": cache})

    if path.startswith("/pdf/"):
        parts = unquote(path[len("/pdf/"):]).split("/")
        if len(parts) == 2:
            target = (C.PDF_DIR / parts[0] / parts[1]).resolve()
            # impedisce di uscire dalla cartella pdf (path traversal)
            if (C.PDF_DIR in target.parents and target.is_file()
                    and target.suffix.lower() == ".pdf"):
                return self._send(200, target.read_bytes(), "application/pdf",
                                  {"Content-Disposition": "inline"})

    self._send(404, b"Non trovato", "text/plain; charset=utf-8")
