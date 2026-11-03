import json
from pathlib import Path

import numpy as np

from src.config import load_config
from src.context import Lesson
from src.pipeline import run_pipeline
from src.steps.align import monotonic_assign
from src.steps.clean import clean_text
from src.utils.text import esc_typst


def make_lesson(tmp_path: Path) -> Lesson:
    inp = tmp_path / "db01" / "input"
    inp.mkdir(parents=True)
    (inp / "lezione.wav").write_bytes(b"")  # il finto ASR ignora il contenuto
    (inp / "appunti.md").write_text("La chiave primaria identifica ogni riga.\n\nSELECT legge i dati.\n", encoding="utf-8")
    slides = [
        {"title": "Database relazionali", "text": "Database relazionali tabelle righe colonne attributi record", "is_visual": False},
        {"title": "Schema", "text": "", "image": "images/slide_02.png", "is_visual": True},
        {"title": "SQL", "text": "SQL SELECT WHERE JOIN chiave esterna clausola", "is_visual": False},
    ]
    (inp / "slides_fixture.json").write_text(json.dumps(slides), encoding="utf-8")
    return Lesson(tmp_path / "db01")


def test_pipeline_fake_end_to_end(tmp_path):
    lesson = make_lesson(tmp_path)
    cfg = load_config(None, fake=True)
    cfg.min_block_chars = 60
    run_pipeline(lesson, cfg)
    typ = (lesson.out_dir / "capitolo.typ").read_text(encoding="utf-8")
    assert (lesson.out_dir / "libro.pdf").exists()
    assert typ.count("\n== ") >= 1 and "// src: b001" in typ
    assert "#figure(image(" in typ
    assert json.loads((lesson.work_dir / "status.json").read_text())["state"] == "done"


def test_second_run_skips_everything(tmp_path):
    lesson = make_lesson(tmp_path)
    cfg = load_config(None, fake=True)
    run_pipeline(lesson, cfg)
    seen = []
    run_pipeline(lesson, cfg, on_progress=lambda n, s, i, t: seen.append(s))
    assert set(seen) == {"skipped"}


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