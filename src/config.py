from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass
class Config:
    asr_backend: str = "faster-whisper"
    embed_backend: str = "sentence-transformers"
    llm_backend: str = "ollama"
    checker_backend: str = "llm"
    typst_backend: str = "typst"
    typst_ignore_system_fonts: bool = False

    language: str = "it"
    asr_model: str = "large-v3-turbo"
    embed_model: str = "BAAI/bge-m3"
    llm_model: str = "gemma4:e4b"
    ollama_host: str = "http://localhost:11434"
    llm_num_ctx: int = 8192

    pause_s: float = 2.5
    min_block_chars: int = 150
    max_block_chars: int = 700
    long_sentence_words: int = 60
    max_removed_ratio: float = 0.25

    slide_dpi: int = 150
    visual_min_drawings: int = 10

    jump_penalty: float = 0.02
    min_confidence: float = 0.35

    llm_rewrite: bool = True
    llm_bold: bool = True
    max_bold_terms: int = 6
    fallback_section_blocks: int = 8

    min_support: float = 0.5

    book_dir: str = "data/libro"      # template sorgente, copiato nella cartella output della lezione
    book_main: str = "index.typ"      # file da compilare
    book_title: str = ""              # legacy: il render usa il titolo della lezione
    book_subject: str = ""            # legacy: il render usa "mock"


def load_config(path: str | Path | None = None, fake: bool = False) -> Config:
    data: dict = {}
    if path and Path(path).exists():
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    known = {f.name for f in fields(Config)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"Chiavi sconosciute in {path}: {sorted(unknown)}")
    cfg = Config(**data)
    if fake:
        cfg.asr_backend = cfg.embed_backend = cfg.llm_backend = "fake"
        cfg.checker_backend = cfg.typst_backend = "fake"
    return cfg