#!/usr/bin/env python3
"""
Lettore PDF per materie, in locale.

Uso:   python3 app.py          (poi si apre da solo il browser)
       python3 app.py 9000     (per usare un'altra porta)

File necessari (nella stessa cartella):
    app.py, index.html

Struttura delle cartelle (accanto a questo file):
    pdf/
      Matematica/
        dispensa1.pdf
        esercizi.pdf
      Storia/
        riassunto.pdf

Ogni sottocartella di "pdf" diventa una materia nella sidebar.
Non servono librerie esterne: solo Python 3.8+.
"""
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE = Path(__file__).parent.resolve()
PDF_DIR = BASE / "pdf"
HOST = "127.0.0.1"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000

INDEX_FILE = BASE / "index.html"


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


def scan():
    """Elenca le materie (sottocartelle) e i PDF che contengono."""
    materie = []
    dirs = [p for p in PDF_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")]
    for d in sorted(dirs, key=lambda p: p.name.lower()):
        files = [f.name for f in d.iterdir() if f.is_file() and f.suffix.lower() == ".pdf"]
        materie.append({"nome": d.name, "file": sorted(files, key=str.lower)})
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


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/":
            if not INDEX_FILE.is_file():
                return self._send(500, b"File index.html mancante", "text/plain; charset=utf-8")
            return self._send(200, INDEX_FILE.read_bytes(), "text/html; charset=utf-8")

        if path == "/api/materie":
            body = json.dumps(scan()).encode("utf-8")
            return self._send(200, body, "application/json", {"Cache-Control": "no-store"})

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
        """POST /api/materie  {"nome": "Fisica"}  ->  crea la cartella pdf/Fisica."""
        if urlparse(self.path).path != "/api/materie":
            return self._send(404, b"Non trovato", "text/plain; charset=utf-8")
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(min(length, 10_000)) or b"{}")
            nome = str(data.get("nome", "")).strip()
        except (ValueError, AttributeError):
            return self._json(400, {"errore": "Richiesta non valida"})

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

    def log_message(self, *args):
        pass  # niente log rumorosi nel terminale


def main():
    ensure_sample_data()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"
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
