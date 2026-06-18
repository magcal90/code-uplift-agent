from __future__ import annotations

import json
from pathlib import Path

from models import IterationRecord


class StateStore:
    def __init__(self, path: str = "controller_state.jsonl") -> None:
        self.path = Path(path)

    def append(self, record: IterationRecord) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")
