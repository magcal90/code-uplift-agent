from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


def load_config(path: str | Path) -> Dict[str, Any]:
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)

    required_top = {"ssh", "remote", "build", "ai", "policy"}
    missing = required_top - data.keys()
    if missing:
        raise ValueError(f"Missing required config sections: {sorted(missing)}")

    data.setdefault("state", {})
    data["state"].setdefault("path", "controller_state.jsonl")
    data["remote"].setdefault("patches_dir", f'{data["remote"]["workspace_root"]}/patches')
    data["policy"].setdefault("apply_prompt_default", True)
    data["policy"].setdefault("apply_prompt_timeout_seconds", 3)
    return data
