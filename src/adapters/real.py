"""Adattatori veri. Le librerie pesanti si importano solo quando servono."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from ..config import Config
from ..models import Segment


# ---- Trascrizione -------------------------------------------------------
class FasterWhisperASR:
    def __init__(self, model: str, language: str, device: str = "cpu", compute_type: str = "int8"):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model, device=device, compute_type=compute_type)
        self.language = language

    def transcribe(self, audio: Path) -> list[Segment]:
        segments, _info = self.model.transcribe(str(audio), language=self.language, vad_filter=True)
        return [Segment(start=s.start, end=s.end, text=s.text.strip()) for s in segments]


class ParakeetASR:
    """TODO: collegare Parakeet (per esempio tramite una versione ONNX).
    Deve restituire segmenti con tempi: stessa interfaccia di FasterWhisperASR."""

    def transcribe(self, audio: Path) -> list[Segment]:
        raise NotImplementedError("Parakeet non ancora collegato: usa asr_backend = 'faster-whisper'")


def make_asr(cfg: Config):
    if cfg.asr_backend == "faster-whisper":
        return FasterWhisperASR(cfg.asr_model, cfg.language)
    if cfg.asr_backend == "parakeet":
        return ParakeetASR()
    raise ValueError(f"asr_backend sconosciuto: {cfg.asr_backend}")


# ---- Embedding ----------------------------------------------------------
class SentenceTransformerEmbedder:
    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model)

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True))


# ---- LLM locale con Ollama ----------------------------------------------
_THINK = re.compile(r"<think>.*?</think>", re.S)


class OllamaLLM:
    def __init__(self, model: str, host: str, num_ctx: int):
        import ollama

        self.client = ollama.Client(host=host)
        self.model = model
        self.num_ctx = num_ctx

    def _chat(self, prompt: str, fmt=None) -> str:
        r = self.client.chat(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            format=fmt,
            options={"temperature": 0, "num_ctx": self.num_ctx, "llm_think": False},
        )
        return _THINK.sub("", r["message"]["content"]).strip()

    def json(self, prompt: str, schema: dict) -> dict:
        return json.loads(self._chat(prompt, fmt=schema))

    def text(self, prompt: str) -> str:
        return self._chat(prompt)


class LLMChecker:
    """Controllo di supporto fatto con un LLM. Meglio un modello diverso da quello che scrive,
    oppure un modello dedicato (per esempio MiniCheck) da collegare qui."""

    SCHEMA = {"type": "object", "properties": {"supported": {"type": "boolean"}}, "required": ["supported"]}

    def __init__(self, llm):
        self.llm = llm

    def support(self, source: str, claim: str) -> float:
        prompt = (
            "Verifica se l'AFFERMAZIONE è interamente supportata dalla FONTE, senza aggiunte "
            "né cambiamenti di numeri, negazioni o condizioni. Rispondi con JSON.\n"
            f"FONTE:\n{source}\n\nAFFERMAZIONE:\n{claim}"
        )
        try:
            return 1.0 if self.llm.json(prompt, self.SCHEMA).get("supported") else 0.0
        except Exception:
            return 0.0  # nel dubbio, segnala


# ---- Typst --------------------------------------------------------------
class TypstCLI:
    def __init__(self, binary: str = "typst"):
        self.binary = binary

    def compile(self, src: Path, out: Path) -> None:
        if shutil.which(self.binary):
            subprocess.run([self.binary, "compile", str(src), str(out)], check=True)
        else:
            import typst  # pip install typst

            typst.compile(str(src), output=str(out))