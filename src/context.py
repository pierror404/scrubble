from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .adapters import Adapters
from .config import Config


@dataclass
class Lesson:
    root: Path

    @property
    def input_dir(self) -> Path:
        return self.root / "input"

    @property
    def work_dir(self) -> Path:
        return self.root / "work"

    @property
    def out_dir(self) -> Path:
        return self.root / "output"

    def ensure(self) -> None:
        for d in (self.input_dir, self.work_dir, self.out_dir):
            d.mkdir(parents=True, exist_ok=True)


def _dump(obj: Any) -> Any:
    if isinstance(obj, list):
        return [_dump(o) for o in obj]
    return obj.model_dump() if hasattr(obj, "model_dump") else obj


@dataclass
class Context:
    lesson: Lesson
    cfg: Config
    ad: Adapters

    def save(self, name: str, obj: Any) -> None:
        path = self.lesson.work_dir / name
        path.write_text(json.dumps(_dump(obj), ensure_ascii=False, indent=2), encoding="utf-8")

    def load(self, name: str, model: Any) -> Any:
        data = json.loads((self.lesson.work_dir / name).read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [model.model_validate(x) for x in data]
        return model.model_validate(data)