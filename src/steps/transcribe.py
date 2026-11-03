"""Passo 1 (modello): audio -> segmenti con i tempi. È il passo più lento, quindi si salva su file."""
from __future__ import annotations

from pathlib import Path

from ..context import Context

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}


def find_audio(input_dir: Path) -> Path | None:
    files = sorted(p for p in input_dir.iterdir() if p.suffix.lower() in AUDIO_EXT)
    return files[0] if files else None


def run(ctx: Context) -> None:
    audio = find_audio(ctx.lesson.input_dir)
    if audio is None:  # la registrazione è opzionale
        ctx.save("segments.json", [])
        return
    ctx.save("segments.json", ctx.ad.asr.transcribe(audio))