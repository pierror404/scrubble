from __future__ import annotations

import argparse
from pathlib import Path

from .config import load_config
from .context import Lesson
from .pipeline import STEP_NAMES, run_pipeline


def _progress(name: str, state: str, i: int, n: int) -> None:
    print(f"[{i}/{n}] {name}: {state}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="libro")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("lesson", type=Path, help="cartella della lezione (con input/)")
        sp.add_argument("--config", default="config/default.toml")
        sp.add_argument("--fake", action="store_true", help="adattatori finti, senza modelli")

    r = sub.add_parser("run", help="esegue tutta la pipeline")
    common(r)
    r.add_argument("--force", action="store_true", help="rifà tutti i passi")
    r.add_argument("--from", dest="from_step", choices=STEP_NAMES, help="rifà questo passo e i successivi")

    s = sub.add_parser("step", help="esegue un solo passo")
    s.add_argument("name", choices=STEP_NAMES)
    common(s)

    sub.add_parser("steps", help="elenca i passi")

    a = p.parse_args(argv)
    if a.cmd == "steps":
        print("\n".join(STEP_NAMES))
        return 0
    cfg = load_config(a.config, fake=a.fake)
    lesson = Lesson(a.lesson)
    if a.cmd == "run":
        run_pipeline(lesson, cfg, force=a.force, from_step=a.from_step, on_progress=_progress)
    else:
        run_pipeline(lesson, cfg, only=a.name, on_progress=_progress)
    print(f"Fatto. Output in {lesson.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())