"""Parsing di richieste multipart/form-data senza usare il modulo cgi (rimosso in Py3.14)."""
from __future__ import annotations

import email
from email import policy


def _parse_multipart(self) -> tuple[dict, list]:
    """Parsa il body multipart/form-data. Restituisce (campi, files)."""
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
