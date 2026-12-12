"""
Bozze dei riassunti da generare.

Una bozza vive dentro la cartella della materia scelta:

    pdf/<Materia>/.bozze/<id>/bozza.json     nome, opzioni ed elenco dei file
    pdf/<Materia>/.bozze/<id>/files/<chiave> i file scelti dall'utente

Cartella nascosta (nome che inizia con un punto): non compare tra i PDF della materia, viene spostata se la
materia viene rinominata e cancellata insieme alla materia. Le funzioni ricevono pdf_dir (gia "resolve()")
e sollevano ErroreBozza con un codice HTTP e un messaggio da mostrare all'utente.
"""
import json
import os
import re
import secrets
import shutil
import time

NOME_CARTELLA = ".bozze"
MAX_FILE = 1024 ** 3                  # 1 GB per ogni file caricato
MAX_FILE_PER_BOZZA = 500
ID_VALIDO = re.compile(r"^[0-9a-f]{8}$")
CARATTERI_FILE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ErroreBozza(Exception):
    def __init__(self, codice, messaggio):
        super().__init__(messaggio)
        self.codice = codice
        self.messaggio = messaggio


def _cartella_materia(pdf_dir, materia):
    cartella = (pdf_dir / materia).resolve()
    if not materia or cartella.parent != pdf_dir or not cartella.is_dir():
        raise ErroreBozza(404, "Materia non trovata")
    return cartella


def _cartella_bozza(pdf_dir, materia, id_):
    if not ID_VALIDO.match(id_ or ""):
        raise ErroreBozza(404, "Bozza non trovata")
    cartella = _cartella_materia(pdf_dir, materia) / NOME_CARTELLA / id_
    if not cartella.is_dir():
        raise ErroreBozza(404, "Bozza non trovata")
    return cartella


def _chiave_valida(chiave):
    """La chiave e il nome con cui il file e salvato: un solo componente, senza percorsi."""
    return (bool(chiave) and len(chiave) <= 200 and chiave == os.path.basename(chiave)
            and "\\" not in chiave and "\x00" not in chiave and not chiave.startswith(".")
            and not chiave.endswith(".part"))


def _chiave_nuova(nome, occupate):
    base = CARATTERI_FILE.sub("_", nome).strip(" .")[:120] or "file"
    radice, estensione = os.path.splitext(base)
    chiave, n = base, 2
    while chiave in occupate or not _chiave_valida(chiave):
        chiave = f"{radice} ({n}){estensione}"
        n += 1
    return chiave


def _leggi(cartella):
    try:
        dati = json.loads((cartella / "bozza.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(dati, dict):
        return None
    files = []
    for f in dati.get("files", []):
        if not isinstance(f, dict):
            continue
        chiave = str(f.get("chiave", ""))
        try:
            dimensione = int(f.get("dimensione", 0))
        except (TypeError, ValueError):
            dimensione = 0
        percorso = cartella / "files" / chiave
        presente = _chiave_valida(chiave) and percorso.is_file() and percorso.stat().st_size == dimensione
        files.append({"nome": str(f.get("nome", "")), "chiave": chiave, "dimensione": dimensione,
                      "tipo": str(f.get("tipo", "")), "presente": presente})
    opzioni = dati.get("opzioni")
    return {"id": cartella.name, "nome": str(dati.get("nome", "")),
            "opzioni": opzioni if isinstance(opzioni, dict) else {},
            "creata": float(dati.get("creata", 0) or 0), "files": files}


def elenca(cartella_materia):
    """Le bozze di una materia, dalla piu vecchia alla piu recente."""
    radice = cartella_materia / NOME_CARTELLA
    if not radice.is_dir():
        return []
    bozze = [b for b in (_leggi(c) for c in radice.iterdir() if c.is_dir() and ID_VALIDO.match(c.name)) if b]
    return sorted(bozze, key=lambda b: b["creata"])


def _ripulisci_vuota(cartella_materia):
    radice = cartella_materia / NOME_CARTELLA
    try:
        radice.rmdir()      # riesce solo se e vuota
    except OSError:
        pass


def salva(pdf_dir, dati):
    """Crea o aggiorna una bozza (e la sposta se la materia e cambiata). Restituisce id e stato dei file."""
    materia = str(dati.get("materia", "")).strip()
    cartella_materia = _cartella_materia(pdf_dir, materia)
    nome = str(dati.get("nome", "")).strip()[:200]
    opzioni = dati.get("opzioni") if isinstance(dati.get("opzioni"), dict) else {}
    if len(json.dumps(opzioni)) > 100_000:
        raise ErroreBozza(400, "Le opzioni sono troppo grandi")
    elenco = dati.get("files")
    if not isinstance(elenco, list) or len(elenco) > MAX_FILE_PER_BOZZA or not all(isinstance(f, dict) for f in elenco):
        raise ErroreBozza(400, "Elenco dei file non valido")

    id_ = str(dati.get("id") or "")
    precedente = str(dati.get("materiaPrecedente") or materia).strip()
    creata = time.time()
    esistente = None
    if ID_VALIDO.match(id_):
        try:
            esistente = _cartella_bozza(pdf_dir, precedente, id_)
        except ErroreBozza:
            esistente = None          # nel frattempo e stata cancellata: se ne crea una nuova

    if esistente:
        gia = _leggi(esistente)
        if gia and gia["creata"]:
            creata = gia["creata"]
        destinazione = cartella_materia / NOME_CARTELLA / id_
        if esistente != destinazione:                      # la materia e cambiata: la bozza si sposta
            if destinazione.exists():
                raise ErroreBozza(409, "Questa bozza e gia presente nella materia scelta")
            destinazione.parent.mkdir(exist_ok=True)
            shutil.move(str(esistente), str(destinazione))
            _ripulisci_vuota(esistente.parent.parent)
    else:
        id_ = secrets.token_hex(4)
        while (cartella_materia / NOME_CARTELLA / id_).exists():
            id_ = secrets.token_hex(4)
        destinazione = cartella_materia / NOME_CARTELLA / id_
    cartella_files = destinazione / "files"
    cartella_files.mkdir(parents=True, exist_ok=True)

    usate, voci = set(), []
    for f in elenco:
        nome_file = str(f.get("nome", "")).strip()[:255] or "file"
        chiave = str(f.get("chiave") or "")
        if not _chiave_valida(chiave) or chiave in usate:
            chiave = _chiave_nuova(nome_file, usate | set(os.listdir(cartella_files)))
        usate.add(chiave)
        try:
            dimensione = max(0, int(f.get("dimensione") or 0))
        except (TypeError, ValueError):
            raise ErroreBozza(400, "Elenco dei file non valido")
        voci.append({"nome": nome_file, "chiave": chiave, "dimensione": dimensione, "tipo": str(f.get("tipo", ""))[:100]})

    for p in cartella_files.iterdir():                      # via i file non piu elencati (e i caricamenti interrotti)
        base = p.name[:-len(".part")] if p.name.endswith(".part") else p.name
        if p.is_file() and base not in usate:
            p.unlink()

    temporaneo = destinazione / "bozza.json.tmp"
    temporaneo.write_text(json.dumps({"nome": nome, "opzioni": opzioni, "files": voci, "creata": creata},
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporaneo, destinazione / "bozza.json")
    salvata = _leggi(destinazione)
    return {"id": id_, "files": [{"chiave": f["chiave"], "presente": f["presente"]} for f in salvata["files"]]}


def scrivi_file(pdf_dir, materia, id_, chiave, flusso, lunghezza):
    """Salva nella bozza il file ricevuto in 'flusso' (lunghezza byte). Va dichiarato prima con salva()."""
    cartella = _cartella_bozza(pdf_dir, materia, id_)
    bozza = _leggi(cartella)
    voce = next((f for f in bozza["files"] if f["chiave"] == chiave), None) if bozza else None
    if not voce or not _chiave_valida(chiave):
        raise ErroreBozza(404, "File non previsto in questa bozza")
    if lunghezza > MAX_FILE:
        raise ErroreBozza(413, "File troppo grande")
    if lunghezza != voce["dimensione"]:
        raise ErroreBozza(400, "La dimensione del file non corrisponde a quella dichiarata")
    destinazione = cartella / "files" / chiave
    parziale = destinazione.with_name(chiave + ".part")
    restante = lunghezza
    try:
        with open(parziale, "wb") as uscita:
            while restante > 0:
                blocco = flusso.read(min(restante, 1 << 20))
                if not blocco:
                    raise ErroreBozza(400, "Caricamento interrotto")
                uscita.write(blocco)
                restante -= len(blocco)
        os.replace(parziale, destinazione)
    except BaseException:
        try:
            parziale.unlink()
        except OSError:
            pass
        raise


def elimina(pdf_dir, materia, id_):
    cartella = _cartella_bozza(pdf_dir, materia, id_)
    shutil.rmtree(cartella)
    _ripulisci_vuota(cartella.parent.parent)
