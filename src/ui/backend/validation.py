"""Validazione nomi di materie e PDF."""
from __future__ import annotations

from .config_ui import CARATTERI_NON_VALIDI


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
