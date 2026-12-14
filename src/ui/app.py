"""Interfaccia locale per generare e consultare i capitoli delle lezioni.

Avvio diretto: ``python -m src.ui.app``. Su Windows si può usare ``avvia-ui.bat``.
"""
from __future__ import annotations

import sys
import threading
import webbrowser
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# ---- Import dai moduli della UI ---------------------------------------
if __package__:
    from .backend import config_ui as C
    from .backend import get_handlers
    from .backend import post_handlers
    from .backend import static_files
    from ..config import load_config
else:
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from src.ui.backend import config_ui as C
    from src.ui.backend import get_handlers
    from src.ui.backend import post_handlers
    from src.ui.backend import static_files
    from src.config import load_config


def make_handler(base_handler):
    """Crea una classe Handler che eredita da base_handler (BaseHTTPRequestHandler)
    e delega do_GET/do_POST ai moduli dedicati."""

    class Handler(base_handler):
        def _send(self, code, body, ctype, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            # no-store: evita che il browser tenga in cache un vecchio errore (es. 404 immagini)
            self._send(code, json.dumps(obj).encode("utf-8"), "application/json",
                       {"Cache-Control": "no-store"})

        def do_GET(self):
            return get_handlers.handle_get(self)

        def do_POST(self):
            return post_handlers.handle_post(self)

        # Metodi helper usati da post_handlers (delegati)
        def _rinomina(self, vecchio, nuovo):
            return post_handlers._rinomina(self, vecchio, nuovo)

        def _rinomina_pdf(self, materia, vecchio, nuovo):
            return post_handlers._rinomina_pdf(self, materia, vecchio, nuovo)

        def _ordine_materie(self, ordine):
            return post_handlers._ordine_materie(self, ordine)

        def _ordine_pdf(self, materia, ordine):
            return post_handlers._ordine_pdf(self, materia, ordine)

        def _elimina_materia(self, nome):
            return post_handlers._elimina_materia(self, nome)

        def _elimina_pdf(self, materia, nome):
            return post_handlers._elimina_pdf(self, materia, nome)

        def _bozza_salva(self, dati):
            return post_handlers._bozza_salva(self, dati)

        def _bozza_elimina(self, materia, id_):
            return post_handlers._bozza_elimina(self, materia, id_)

        def _bozza_file(self, query):
            return post_handlers._bozza_file(self, query)

        def _aggiungi_immagine(self):
            return post_handlers._aggiungi_immagine(self)

        def log_message(self, *args):
            pass  # niente log rumorosi nel terminale

    return Handler


def main():
    static_files.ensure_sample_data()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else C.PORT
    Handler = make_handler(BaseHTTPRequestHandler)
    server = ThreadingHTTPServer((C.HOST, port), Handler)
    url = f"http://{C.HOST}:{port}/?v={C.ASSET_VERSION}"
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
