"""Adattatori finti: servono a far girare la pipeline da cima a fondo senza modelli."""
from __future__ import annotations

import re
import zlib
from pathlib import Path

import numpy as np

from ..models import Segment
from ..utils.text import tokens

_SAMPLE = [
    "Oggi parliamo dei database relazionali. Ehm, un database è una raccolta organizzata di dati.",
    "Ogni tabella ha righe e colonne. Le colonne descrivono gli attributi, le righe i singoli record.",
    "La chiave primaria identifica in modo univoco ogni riga della tabella.",
    "Passiamo al linguaggio SQL. Con SELECT si leggono i dati, con WHERE si filtrano le righe.",
    "Per esempio SELECT nome FROM studenti WHERE età maggiore di 20 restituisce solo i maggiorenni.",
    "Attenzione, la clausola JOIN unisce due tabelle tramite una chiave esterna.",
]


class FakeASR:
    def transcribe(self, audio: Path) -> list[Segment]:
        segs, t = [], 0.0
        for i, text in enumerate(_SAMPLE):
            if i and i % 3 == 0:
                t += 4.0  # pausa lunga: nuovo blocco
            segs.append(Segment(start=t, end=t + 8.0, text=text))
            t += 8.0
        return segs


class FakeEmbedder:
    DIM = 256

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.DIM))
        for i, t in enumerate(texts):
            for w in re.findall(r"\w+", t.lower()):
                out[i, zlib.crc32(w.encode()) % self.DIM] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1.0, norms)


class FakeLLM:
    def json(self, prompt: str, schema: dict) -> dict:
        return {}  # forza i ripieghi deterministici

    def text(self, prompt: str) -> str:
        return prompt.rsplit("TESTO:", 1)[-1].strip()


class FakeChecker:
    def support(self, source: str, claim: str) -> float:
        c, s = tokens(claim), tokens(source)
        return len(c & s) / len(c) if c else 1.0


class FakeTypst:
    def compile(self, src: Path, out: Path) -> None:
        out.write_bytes(b"%PDF-fake\n" + src.read_bytes())