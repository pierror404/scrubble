"""Riconoscimento di coppie domanda/risposta in una sezione di lezione.

Principio: il modello NON scrive testo. Riceve le frasi numerate e risponde solo con indici;
il programma controlla gli indici e poi copia le frasi originali. Così domanda e risposta
restano esattamente quelle della lezione.

Va in src/utils/domande.py. Funzioni pubbliche:
    dividi_frasi(testo)                    -> list[str]
    rileva_qa(llm, frasi)                  -> list[Coppia]   (indici nella lista di frasi)
    typst_qa(domanda, risposta, n)         -> str            ("#qa(...)" per functions.typ)
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MIN_PAROLE_DOMANDA = 4   # sotto, la frase con "?" non è una candidata ("Chiaro?", "Qui cosa vedo?" resta fuori)
MAX_FRASI_DOMANDA = 2    # una domanda può occupare fino a 3 frasi (indice 0..2)
MAX_FRASI_RISPOSTA = 5   # una risposta fino a 6 frasi
MIN_PAROLE_RISPOSTA = 4
FINESTRA = 18            # frasi mandate al modello in una chiamata
SALTO_MAX_RISPOSTA = 1   # la risposta inizia subito dopo la domanda (così l'ordine resta quello della lezione)

PROMPT = (
    "Sotto c'è un pezzo di lezione universitaria, con le frasi numerate. "
    "Trova le domande che hanno una risposta nelle frasi successive, data dal docente o da uno studente. "
    "Salta le domande retoriche senza risposta, quelle a cui segue solo un'altra domanda o un "
    "complimento (\"bravo\", \"esatto\"), e quelle di servizio (\"mi sentite?\", \"è chiaro?\"). "
    "Per ogni coppia indica gli indici: q = [prima, ultima] frase della domanda; "
    "a = [prima, ultima] frase della risposta (inizia subito dopo la domanda, al massimo {max_ans} frasi). "
    "Rispondi solo con gli indici. Se non c'è nessuna coppia, rispondi con una lista vuota.\n\n{frasi}"
)
SCHEMA = {
    "type": "object",
    "properties": {"qa": {"type": "array", "items": {
        "type": "object",
        "properties": {"q": {"type": "array", "items": {"type": "integer"}},
                       "a": {"type": "array", "items": {"type": "integer"}}},
        "required": ["q", "a"]}}},
    "required": ["qa"],
}


@dataclass
class Coppia:
    q0: int
    q1: int
    a0: int
    a1: int


def dividi_frasi(testo: str) -> list[str]:
    """Frasi del testo ripulito (le frasi iniziano con la maiuscola)."""
    return [f.strip() for f in re.split(r"(?<=[.?!])\s+(?=[A-ZÀ-ÝÈÉÌÒÙ0-9«“\"'])", testo) if f.strip()]


def _parole(f: str) -> int:
    return len(f.split())


def _candidate(frasi: list[str]) -> list[int]:
    return [i for i, f in enumerate(frasi) if f.endswith("?") and _parole(f) >= MIN_PAROLE_DOMANDA]


def _valida(data, base: int, finestra: list[str]) -> list[Coppia]:
    """Controlla gli indici del modello (relativi alla finestra) e li converte in indici globali."""
    out: list[Coppia] = []
    if not isinstance(data, dict):
        return out
    n = len(finestra)
    for item in data.get("qa") or []:
        try:
            q0, q1 = (int(x) for x in item["q"])
            a0, a1 = (int(x) for x in item["a"])
        except Exception:
            continue
        if not (0 <= q0 <= q1 < a0 <= a1 < n):
            continue
        if q1 - q0 > MAX_FRASI_DOMANDA or a1 - a0 > MAX_FRASI_RISPOSTA or a0 - q1 > SALTO_MAX_RISPOSTA:
            continue
        if not finestra[q1].endswith("?") or sum(_parole(f) for f in finestra[a0:a1 + 1]) < MIN_PAROLE_RISPOSTA:
            continue
        if any(f.endswith("?") for f in finestra[a0:a1 + 1]):   # la risposta non contiene altre domande
            continue
        out.append(Coppia(base + q0, base + q1, base + a0, base + a1))
    return out


def rileva_qa(llm, frasi: list[str], log=print) -> list[Coppia]:
    """Coppie domanda/risposta non sovrapposte, in ordine. `llm.json(prompt, schema)` come in plan.py."""
    cands = _candidate(frasi)
    n = len(frasi)
    accettate: list[Coppia] = []
    falliti = 0
    i = 0
    while i < len(cands) and falliti < 3:
        start = max(0, cands[i] - 1)
        end = min(n, start + FINESTRA)
        finestra = frasi[start:end]
        testo = "\n".join(f"[{k}] {f}" for k, f in enumerate(finestra))
        data = None
        for _ in range(2):
            try:
                data = llm.json(PROMPT.format(max_ans=MAX_FRASI_RISPOSTA + 1, frasi=testo), SCHEMA)
                if isinstance(data, dict):
                    break
            except Exception:
                data = None
        falliti = 0 if isinstance(data, dict) else falliti + 1
        # Le domande oltre 'sicuro' vengono riesaminate nella finestra successiva (vedrebbero la risposta tagliata)
        sicuro = n if end == n else end - MAX_FRASI_RISPOSTA - 2
        for c in _valida(data, start, finestra):
            if c.q0 > sicuro:
                continue
            if all(c.a0 > p.a1 or c.q1 < p.q0 for p in accettate) and \
               all(not (c.q0 <= p.a1 and c.a1 >= p.q0) for p in accettate):
                accettate.append(c)
        log(f"domande: finestra {start}-{end} di {n}, coppie finora {len(accettate)}")
        i = next((k for k, c in enumerate(cands) if c > max(sicuro, cands[i])), len(cands))
    if falliti >= 3:
        log("domande: il modello non risponde, riconoscimento interrotto")
    return sorted(accettate, key=lambda c: c.q0)


def _stringa_typst(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def typst_qa(domanda: str, risposta: str, n: int) -> str:
    """Chiamata alla funzione qa() di functions.typ. Il testo va come stringa: nessun carattere
    speciale di Typst viene interpretato. (Dentro domanda e risposta non si possono avere i grassetti.)"""
    return f"#qa({_stringa_typst(domanda)}, {_stringa_typst(risposta)}, n: {n})\n"