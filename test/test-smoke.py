import json
from pathlib import Path

import numpy as np

from src.config import load_config
from src.context import Lesson
from src.pipeline import run_pipeline
from src.steps.align import monotonic_assign
from src.steps.clean import clean_text
from src.utils.text import esc_typst


def make_book(tmp_path: Path) -> Path:
    book = tmp_path / "libro"
    (book / "lessons").mkdir(parents=True)
    (book / "index.typ").write_text('#include "document-flow.typ"\n', encoding="utf-8")
    (book / "functions.typ").write_text('#let title = ""\n#let subject = ""\n', encoding="utf-8")
    (book / "document-flow.typ").write_text("// flusso del libro\n", encoding="utf-8")
    return book


def make_lesson(tmp_path: Path, name: str = "db01", meta: str = "") -> Lesson:
    inp = tmp_path / name / "input"
    inp.mkdir(parents=True)
    (inp / "lezione.wav").write_bytes(b"")  # il finto ASR ignora il contenuto
    (inp / "appunti.md").write_text("La chiave primaria identifica ogni riga.\n\nSELECT legge i dati.\n", encoding="utf-8")
    slides = [
        {"title": "Database relazionali", "text": "Database relazionali tabelle righe colonne attributi record", "is_visual": False},
        {"title": "Schema", "text": "", "image": "images/slide_02.png", "is_visual": True},
        {"title": "SQL", "text": "SQL SELECT WHERE JOIN chiave esterna clausola", "is_visual": False},
    ]
    (inp / "slides_fixture.json").write_text(json.dumps(slides), encoding="utf-8")
    if meta:
        (inp / "lesson.toml").write_text(meta, encoding="utf-8")
    return Lesson(tmp_path / name)


def fake_cfg(book: Path):
    cfg = load_config(None, fake=True)
    cfg.min_block_chars = 60
    cfg.book_dir = str(book)
    cfg.book_title = "Basi di dati"
    cfg.book_subject = "Informatica"
    return cfg


def test_pipeline_fake_end_to_end(tmp_path):
    book = make_book(tmp_path)
    lesson = make_lesson(tmp_path)
    run_pipeline(lesson, fake_cfg(book))
    typ = (book / "lessons" / "a-db01.typ").read_text(encoding="utf-8")
    flow = (book / "document-flow.typ").read_text(encoding="utf-8")
    funcs = (book / "functions.typ").read_text(encoding="utf-8")
    assert (lesson.out_dir / "libro.pdf").exists() and (book / "libro.pdf").exists()
    assert typ.startswith("= db01") and "\n== " in typ and "// src: b001" in typ
    assert '#figure(image("images/a-db01/slide_02.png"' in typ
    assert '#include "lessons/a-db01.typ"' in flow and "#emph[db01]" in flow and "#pagebreak()" in flow
    assert '#let title = "Basi di dati"' in funcs and '#let subject = "Informatica"' in funcs
    assert json.loads((lesson.work_dir / "status.json").read_text())["state"] == "done"


def test_second_run_skips_everything(tmp_path):
    book = make_book(tmp_path)
    lesson = make_lesson(tmp_path)
    cfg = fake_cfg(book)
    run_pipeline(lesson, cfg)
    seen = []
    run_pipeline(lesson, cfg, on_progress=lambda n, s, i, t: seen.append(s))
    assert set(seen) == {"skipped"}


def test_forced_rerun_does_not_duplicate_in_flow(tmp_path):
    book = make_book(tmp_path)
    lesson = make_lesson(tmp_path)
    cfg = fake_cfg(book)
    run_pipeline(lesson, cfg)
    run_pipeline(lesson, cfg, force=True)
    assert (book / "document-flow.typ").read_text(encoding="utf-8").count('#include "lessons/a-db01.typ"') == 1


def test_lessons_are_ordered_by_letter_not_by_run_order(tmp_path):
    book = make_book(tmp_path)
    cfg = fake_cfg(book)
    run_pipeline(make_lesson(tmp_path, "db02", 'title = "Secondo"\nheader = "Modulo 2"\norder = "b"\n'), cfg)
    run_pipeline(make_lesson(tmp_path, "db01", 'title = "Primo"\nheader = "Modulo 1 - Introduzione"\norder = "a"\n'), cfg)
    flow = (book / "document-flow.typ").read_text(encoding="utf-8")
    assert flow.index("lessons/a-primo.typ") < flow.index("lessons/b-secondo.typ")
    assert "#emph[Modulo 1 - Introduzione]" in flow


def test_auto_letter_is_next_free(tmp_path):
    book = make_book(tmp_path)
    cfg = fake_cfg(book)
    run_pipeline(make_lesson(tmp_path, "db01"), cfg)
    run_pipeline(make_lesson(tmp_path, "db02"), cfg)
    assert (book / "lessons" / "a-db01.typ").exists() and (book / "lessons" / "b-db02.typ").exists()


def test_monotonic_assign_never_goes_back():
    S = np.array([[.9, .1, .1], [.2, .8, .1], [.1, .2, .9], [.8, .1, .1]])
    path = monotonic_assign(S, jump_penalty=0.0)
    assert path == sorted(path)


def test_escape_special_chars():
    assert esc_typst("costo #1 $5 *x* _y_ @z") == r"costo \#1 \$5 \*x\* \_y\_ \@z"
    assert esc_typst("- non una lista") == r"\- non una lista"
    assert esc_typst("1. non numerata") == r"1\. non numerata"


def test_clean_text_removes_fillers_and_repeats():
    assert clean_text("Ehm, il il database è una raccolta") == "Il database è una raccolta."


def test_clean_text_capitalizes_after_removed_filler():
    assert clean_text("Prima frase. Ehm, seconda frase") == "Prima frase. Seconda frase."