"""
Lettore PDF per materie, in locale.

Uso:   python3 app.py

Struttura delle cartelle (accanto a questo file):
    pdf/
      Matematica/
        dispensa1.pdf
        esercizi.pdf
      Storia/
        riassunto.pdf

Ogni sottocartella di "pdf" diventa una materia nella sidebar.
"""
import json
import shutil
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import bozze

BASE = Path(__file__).parent.resolve()
PDF_DIR = BASE / "pdf"
HOST = "127.0.0.1"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000

INDEX_FILE = BASE / "index.html"
# File statici serviti in automatico: basta mettere un file con una di queste estensioni nella cartella
# di app.py (o in una sua sottocartella) e il browser lo trova, senza registrarlo da nessuna parte.
TIPI_STATICI = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",  # i caratteri in fonts/, caricati da style.css senza passare da internet
}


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

        tipo = TIPI_STATICI.get(Path(path).suffix.lower())
        if tipo:
            file = file_statico(path)
            if file:
                return self._send(200, file.read_bytes(), tipo, {"Cache-Control": "max-age=86400"})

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
        if route not in ("/api/materie", "/api/materie/rinomina", "/api/pdf/rinomina",
                         "/api/materie/ordine", "/api/pdf/ordine",
                         "/api/materie/elimina", "/api/pdf/elimina",
                         "/api/bozze/salva", "/api/bozze/elimina", "/api/bozze/file"):
            return self._send(404, b"Non trovato", "text/plain; charset=utf-8")
        if route == "/api/bozze/file":                 # file grezzo (non JSON): si legge a blocchi
            return self._bozza_file(parse_qs(parsed.query))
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
