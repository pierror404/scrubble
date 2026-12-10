"""Confine verso modelli e programmi esterni. Il resto del codice usa solo queste interfacce."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from ..config import Config
from ..models import Segment


class ASR(Protocol):
    def transcribe(self, audio: Path) -> list[Segment]: ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> np.ndarray: ...  # righe normalizzate


class LLM(Protocol):
    def json(self, prompt: str, schema: dict) -> dict: ...
    def text(self, prompt: str) -> str: ...


class Checker(Protocol):
    def support(self, source: str, claim: str) -> float: ...  # 0..1


class Typst(Protocol):
    def compile(self, src: Path, out: Path) -> None: ...


@dataclass
class Adapters:
    asr: ASR
    embedder: Embedder
    llm: LLM
    checker: Checker
    typst: Typst


def build_adapters(cfg: Config) -> Adapters:
    from . import fake, real

    asr = fake.FakeASR() if cfg.asr_backend == "fake" else real.make_asr(cfg)
    embedder = fake.FakeEmbedder() if cfg.embed_backend == "fake" else real.SentenceTransformerEmbedder(cfg.embed_model)
    llm = fake.FakeLLM() if cfg.llm_backend == "fake" else real.OllamaLLM(cfg.llm_model, cfg.ollama_host, cfg.llm_num_ctx)
    checker = fake.FakeChecker() if cfg.checker_backend == "fake" else real.LLMChecker(llm)
    typst = fake.FakeTypst() if cfg.typst_backend == "fake" else real.TypstCLI(
        ignore_system_fonts=getattr(cfg, "typst_ignore_system_fonts", False)
    )
    return Adapters(asr, embedder, llm, checker, typst)