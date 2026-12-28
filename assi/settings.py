"""Preferences contain only UI choices and an optional local model name."""
import json
import os
from pathlib import Path
import tempfile

from .interface_language import config_path, tr


def atomic(path, value):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError(tr("设置路径不可用"))
    handle, name = tempfile.mkstemp(prefix=".settings-", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(value, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class Settings:
    def __init__(self):
        self.path = config_path().with_name("preferences.json")
        self.colors, self.model = "bauhaus", ""
        try:
            if self.path.is_symlink() or not self.path.is_file() or self.path.stat().st_size > 2048:
                return
            data = json.loads(self.path.read_bytes())
            if not isinstance(data, dict):
                return
            if data.get("colors") in ("bauhaus", "paper", "forest"):
                self.colors = data["colors"]
            if isinstance(data.get("model"), str) and 0 < len(data["model"]) <= 200:
                self.model = data["model"]
        except (OSError, ValueError, RecursionError):
            return

    def change(self, *, colors=None, model=None):
        data = {"colors": colors or self.colors, "model": model if model is not None else self.model}
        if data["colors"] not in ("bauhaus", "paper", "forest"):
            raise ValueError("/theme bauhaus | paper | forest")
        atomic(self.path, data)
        self.colors, self.model = data["colors"], data["model"]
