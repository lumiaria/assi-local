#!/usr/bin/env python3
"""Materialize Debian packaging in an external working tree with the preparer's contact."""
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
import os
import re
import sys
import tempfile


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Pass the new debian/ directory in an unpacked source tree")
    name = os.environ.get("DEBFULLNAME", "").strip()
    email = os.environ.get("DEBEMAIL", "").strip()
    if not name or not name.isprintable() or "<" in name or ">" in name:
        raise SystemExit("Set DEBFULLNAME to the consenting package maintainer's full name")
    if not re.fullmatch(r"[\w.!#$%&'*+/=?^_~-]+@[\w-]+(?:\.[\w-]+)+", email, re.ASCII):
        raise SystemExit("Set DEBEMAIL to a working public contact address")
    if "noreply" in email.lower() or "no-reply" in email.lower():
        raise SystemExit("Use a reachable address for Debian correspondence")
    source = Path(__file__).resolve().with_name("debian")
    requested = Path(sys.argv[1])
    target = requested.resolve()
    if (requested.is_symlink() or target.exists() or target.name != "debian"
            or target.is_relative_to(source.parent) or not (target.parent / "pyproject.toml").is_file()):
        raise SystemExit("Use a new debian/ folder outside the templates, next to pyproject.toml")
    stamp = format_datetime(datetime.now(timezone.utc))
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / "debian"
        for path in sorted(source.rglob("*")):
            if path.is_symlink():
                raise SystemExit("Symlinks are not supported")
            if path.is_file():
                out = stage / path.relative_to(source)
                text = path.read_text(encoding="utf-8")
                if path.suffix == ".in":
                    out = out.with_suffix("")
                    text = text.replace("@DATE@", stamp).replace("@CONTACT@", f"{name} <{email}>")
                out.parent.mkdir(parents=True, exist_ok=True)
                with out.open("x", encoding="utf-8") as file:
                    file.write(text)
                out.chmod(0o755 if out.name == "rules" else 0o644)
        stage.rename(target)
    print("Debian files prepared for local review. Distribution is UNRELEASED.")


if __name__ == "__main__":
    main()
