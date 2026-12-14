"""Adattatori veri. Le librerie pesanti si importano solo quando servono."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
import inspect

import numpy as np

from ..config import Config
from ..models import Segment


# ---- Trascrizione -------------------------------------------------------
"""class FasterWhisperASR:
    def __init__(self, model: str, language: str, device: str = "cpu", compute_type: str = "int8"):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model, device=device, compute_type=compute_type)
        self.language = language

    def transcribe(self, audio: Path) -> list[Segment]:
        segments, _info = self.model.transcribe(str(audio), language=self.language, vad_filter=True)
        return [Segment(start=s.start, end=s.end, text=s.text.strip()) for s in segments]"""
class FasterWhisperASR:
    def __init__(self, model: str, language: str, device: str = "cpu", compute_type: str = "int8"):
        from faster_whisper import WhisperModel
 
        self.model = WhisperModel(model, device=device, compute_type=compute_type)
        self.language = language
        # Quali parametri accetta la versione installata di faster-whisper
        self._params = set(inspect.signature(self.model.transcribe).parameters)
 
    @staticmethod
    def _vocabolario(audio: Path) -> str:
        """Termini del corso da <cartella dell'audio>/glossario.vocab (uno per riga o separati da virgola).
        L'estensione .vocab evita che load_notes lo scambi per un appunto."""
        f = audio.parent / "glossario.vocab"
        if not f.exists():
            return ""
        termini: list[str] = []
        for riga in f.read_text(encoding="utf-8").splitlines():
            if riga.strip().startswith("#"):
                continue
            termini += [t.strip() for t in riga.split(",") if t.strip()]
        return ", ".join(dict.fromkeys(termini))
 
    def transcribe(self, audio: Path) -> list[Segment]:
        opts: dict = dict(
            language=self.language,
            vad_filter=True,
            # senza contesto dalla finestra precedente non si propagano i cicli di ripetizione
            condition_on_previous_text=False,
        )
        vocab = self._vocabolario(audio)
        if vocab:
            if "hotwords" in self._params:
                opts["hotwords"] = vocab  # rimesso in ogni finestra di 30 s
            else:
                opts["initial_prompt"] = vocab  # in questo modo conta solo per la prima finestra
                print("faster-whisper datato: il vocabolario vale solo per i primi 30 s. "
                      "Aggiorna con: pip install -U faster-whisper", flush=True)
            print(f"vocabolario: {len(vocab.split(','))} termini", flush=True)
 
        segments, info = self.model.transcribe(str(audio), **opts)
        out: list[Segment] = []
        scartati = 0
        ultimo = 0.0
        for s in segments:
            if s.end - ultimo >= 300:  # un messaggio ogni 5 minuti di audio
                ultimo = s.end
                print(f"trascritti {s.end / 60:.0f}/{info.duration / 60:.0f} min", flush=True)
            text = s.text.strip()
            if not text:
                continue
            # Allucinazioni tipiche ("Buongiorno. Grazie per essere venuto") su rumore e silenzio
            if (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0) or s.avg_logprob < -1.5:
                scartati += 1
                continue
            out.append(Segment(start=s.start, end=s.end, text=text))
        if scartati:
            print(f"segmenti scartati perché dubbi: {scartati}", flush=True)
        return out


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
    def __init__(self, binary: str = "typst", ignore_system_fonts: bool = False):
        self.binary = binary
        self.ignore_system_fonts = ignore_system_fonts
        self._typst_lib = None  # cache: True se la libreria Python è disponibile

    def _use_typst_lib(self):
        if self._typst_lib is None:
            try:
                import typst
                self._typst_lib = typst
            except ImportError:
                self._typst_lib = False
        return self._typst_lib

    def compile(self, src: Path, out: Path) -> None:
        lib = self._use_typst_lib()
        if lib:
            # Libreria Python: più veloce, niente overhead di avvio processo esterno
            lib.compile(str(src), output=str(out))
        elif shutil.which(self.binary):
            cmd = [self.binary, "compile", str(src), str(out)]
            if self.ignore_system_fonts:
                cmd.insert(1, "--ignore-system-fonts")
            subprocess.run(cmd, check=True)
        else:
            raise RuntimeError("typst non disponibile: installa typst o pip install typst")