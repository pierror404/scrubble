"""Orchestratore: esegue i passi in ordine e salta quelli il cui output esiste già."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable

from .adapters import build_adapters
from .config import Config
from .context import Context, Lesson
from .steps import align, check, clean, extract_slides, plan, render, transcribe


@dataclass(frozen=True)
class Step:
    name: str
    run: Callable[[Context], None]
    outputs: tuple[str, ...]  # percorsi relativi alla cartella della lezione


STEPS = [
    Step("transcribe", transcribe.run, ("work/segments.json",)),
    Step("clean", clean.run, ("work/blocks.json", "work/notes.json")),
    Step("slides", extract_slides.run, ("work/slides.json",)),
    Step("align", align.run, ("work/alignment.json",)),
    Step("plan", plan.run, ("work/plan.json", "work/blocks_final.json")),
    Step("check", check.run, ("work/check.json",)),
    Step("render", render.run, ("output/libro.pdf", "output/.render-v2")),
]
STEP_NAMES = [s.name for s in STEPS]

Progress = Callable[[str, str, int, int], None]  # (passo, stato, indice, totale)


def run_pipeline(lesson: Lesson, cfg: Config, *, only: str | None = None, from_step: str | None = None,
                 force: bool = False, on_progress: Progress | None = None) -> None:
    lesson.ensure()
    forced = set(STEP_NAMES[STEP_NAMES.index(from_step):]) if from_step else set()
    selected = [s for s in STEPS if s.name == only] if only else STEPS
    ctx: Context | None = None
    total = len(selected)

    def report(name: str, state: str, i: int, error: str = "") -> None:
        (lesson.work_dir / "status.json").write_text(
            json.dumps({"step": name, "state": state, "i": i, "n": total, "error": error}), encoding="utf-8")
        if on_progress:
            on_progress(name, state, i, total)

    for i, step in enumerate(selected, start=1):
        done = all((lesson.root / o).exists() for o in step.outputs)
        if done and not (force or only or step.name in forced):
            report(step.name, "skipped", i)
            continue
        if ctx is None:  # i modelli si caricano solo se serve davvero
            ctx = Context(lesson, cfg, build_adapters(cfg))
        report(step.name, "running", i)
        try:
            step.run(ctx)
        except Exception as e:
            report(step.name, "error", i, str(e))
            raise
        report(step.name, "done", i)