"""Pulizia deterministica del parlato trascritto, senza modello.

Funzioni pubbliche:
    pulisci_blocco(testo)            -> testo ripulito (può tornare "" se il blocco era tutto riempitivo)
    riscrittura_sospetta(src, out)   -> None se la riscrittura sembra ok, altrimenti il motivo
    togli_markdown(testo)            -> toglie *, _, #, ` lasciati dal modello

Le liste di riempitivi sono insiemi in cima al file: aggiungi o togli voci
guardando cosa resta nel PDF.
"""
import re

# Frasi che da sole non dicono nulla ("Ok?", "Va bene.", "Sì, sì.")
PAROLE_VUOTE = {
    "ok", "okay", "va", "bene", "vabbè", "vabbe", "sì", "si", "no", "esatto",
    "allora", "dunque", "ecco", "prego", "perfetto", "chiaro", "insomma", "boh",
    "giusto", "certo", "capito", "scusate", "scusa", "grazie", "buongiorno",
    "fantastico", "eh", "ah", "mh", "mm", "beh", "vero", "ci", "siamo",
}

# Domande retoriche senza contenuto, intere
DOMANDE_VUOTE = re.compile(
    r"^(qual è il (punto|problema)|perch[eé]|chiaro|giusto|vero|ci siamo|ci sta|"
    r"capito|si capisce|ha senso|mi seguite|ok|va bene|no|sì|si|cos'è|come)$",
    re.IGNORECASE,
)

# Intercalari a inizio frase da togliere (il resto della frase resta)
INIZIO_FRASE = re.compile(
    r"^(?:(?:ok|okay|va bene|vabbè|vabbe|ecco|allora|dunque|bene|cioè|insomma|beh)\b[,\s]*)+",
    re.IGNORECASE,
)

MAX_NGRAMMA = 8


def _chiave(parola: str) -> str:
    return re.sub(r"\W+", "", parola.lower())


def _normalizza_punteggiatura(t: str) -> str:
    t = t.replace("\u2026", ".")              # …
    t = re.sub(r"\.{2,}", ".", t)             # .. ... -> .
    t = re.sub(r",\s*\.", ".", t)             # ",." e ", ." -> .
    t = re.sub(r",\s*,+", ",", t)
    t = re.sub(r"\s+([,.;:?!])", r"\1", t)    # spazio prima della punteggiatura
    t = re.sub(r"([.?!])\s*\1+", r"\1", t)    # ?? !! -> ?
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def _togli_ripetizioni(t: str) -> str:
    """Toglie le ripetizioni immediate di 1-8 parole ("Non lo fa meglio. Non lo fa meglio.").
    Non tocca sequenze con cifre ("0 0")."""
    par = t.split()
    cambiato = True
    while cambiato:
        cambiato = False
        for n in range(MAX_NGRAMMA, 0, -1):
            i = 0
            while i + 2 * n <= len(par):
                a = [_chiave(p) for p in par[i:i + n]]
                b = [_chiave(p) for p in par[i + n:i + 2 * n]]
                if a == b and all(a) and not any(any(c.isdigit() for c in k) for k in a):
                    del par[i:i + n]          # tengo la copia più recente (ha la punteggiatura finale)
                    cambiato = True
                else:
                    i += 1
    return " ".join(par)


def _frasi(t: str):
    return [f for f in re.split(r"(?<=[.?!])\s+", t) if f.strip()]


def _frase_vuota(f: str) -> bool:
    nuda = re.sub(r"[^\w\s']", "", f).strip().lower()
    if not nuda:
        return True
    if DOMANDE_VUOTE.match(nuda):
        return True
    parole = nuda.split()
    if len(parole) == 1:                      # frammento da una parola ("Con.", "Tutti.")
        return True
    return len(parole) <= 3 and all(p in PAROLE_VUOTE for p in parole)


def _maiuscola(f: str) -> str:
    return f[:1].upper() + f[1:] if f else f


def pulisci_blocco(testo: str) -> str:
    t = _normalizza_punteggiatura(testo)
    t = _togli_ripetizioni(t)
    t = _normalizza_punteggiatura(t)
    out = []
    for f in _frasi(t):
        f = INIZIO_FRASE.sub("", f).strip()
        if _frase_vuota(f):
            continue
        out.append(_maiuscola(f))
    risultato = " ".join(out).strip()
    if risultato and risultato[-1] in ",;:":
        risultato = risultato[:-1] + "."
    elif risultato and risultato[-1] not in ".?!":
        risultato += "."
    return risultato


def togli_markdown(testo: str) -> str:
    t = re.sub(r"[*_`#]+", "", testo)
    return re.sub(r"\s+", " ", t).strip()


def riscrittura_sospetta(src: str, out: str):
    """Motivo per cui scartare la riscrittura del modello, o None se va bene."""
    if re.search(r"\[[^\]]*\]", out) and not re.search(r"\[[^\]]*\]", src):
        return "segnaposto tra parentesi quadre inventati"
    if re.search(r"[*_`#]", out) and not re.search(r"[*_`#]", src):
        return "markdown nel testo"
    if len(out) < 0.5 * len(src):
        return "testo troppo accorciato"
    if len(out) > 1.4 * len(src):
        return "testo troppo allungato (contenuto aggiunto?)"
    num = lambda s: sorted(re.findall(r"\d+", s))
    if num(src) != num(out):
        return "numeri cambiati"
    return None


if __name__ == "__main__":
    prove = [
        "Non lo fa meglio. Non lo fa meglio. Non lo fa meglio. No? Quindi, questo per me non è.",
        "Perché? Con… Con… Con… Tutti… Anche i seri di analisi sono sviluppati tutti su Windows.",
        "Allora, il BIOS è un firmware. Ok? Va bene. Chiaro?",
        "quando si è laureato, quando si è laureato, quando si è laureato conosce tutta la teoria,.",
        "prima c'erano 0 0 quindi era il primo gennaio del 00 tutti i sistemi",
        "Sì, sì. Ok.",
    ]
    for p in prove:
        print("IN :", p)
        print("OUT:", repr(pulisci_blocco(p)), "\n")
    print(riscrittura_sospetta("A Los Angeles non c'era.", "A Los Angeles non c'era [qualcosa]."))
    print(riscrittura_sospetta("Il tasso era 5.", "Il tasso era 6."))
    print(riscrittura_sospetta("Il disco gira.", "Il *disco* gira."))