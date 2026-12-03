"""Modelli dati: il contratto tra i passi della pipeline."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Segment(BaseModel):
    start: float
    end: float
    text: str


class Block(BaseModel):
    id: str
    start: float
    end: float
    raw: str                      # testo di Whisper
    text: str                     # testo ripulito con regole
    needs_rewrite: bool = False   # parlato ancora illeggibile
    rewritten: Optional[str] = None
    rewrite_rejected: bool = False

    @property
    def final_text(self) -> str:
        return self.rewritten or self.text


class Note(BaseModel):
    id: str
    text: str


class Slide(BaseModel):
    index: int                    # parte da 1
    title: str
    text: str
    image: Optional[str] = None   # percorso relativo alla cartella output
    is_visual: bool = False


class SlideAnchor(BaseModel):
    block_id: str
    confidence: float
    interpolated: bool = False


class Alignment(BaseModel):
    block_to_slide: dict[str, int] = Field(default_factory=dict)
    slide_anchor: dict[int, SlideAnchor] = Field(default_factory=dict)
    note_to_slide: dict[str, int] = Field(default_factory=dict)


class Section(BaseModel):
    title: str
    block_ids: list[str]
    bold_terms: list[str] = Field(default_factory=list)


class Plan(BaseModel):
    sections: list[Section] = Field(default_factory=list)


class QAPair(BaseModel):
    q: list[str]                  # frasi della domanda, come "id_blocco:indice_frase"
    a: list[str]                  # frasi della risposta, stesso formato


class QAData(BaseModel):
    pairs: list[QAPair] = Field(default_factory=list)


class Flag(BaseModel):
    kind: str
    ref: str
    detail: str


class CheckReport(BaseModel):
    flags: list[Flag] = Field(default_factory=list)
    stats: dict[str, float] = Field(default_factory=dict)