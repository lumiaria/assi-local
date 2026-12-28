#!/usr/bin/env python3
"""Build a source archive from a reviewed list without importing the app."""
from pathlib import Path
import argparse
import gzip
import hashlib
import io
import re
import tarfile
import tomllib

SOURCE = Path(__file__).absolute().parents[1]
MODULES = (
    "__init__", "__main__", "cards", "cli", "dialogs", "home_view", "interface_language",
    "memory_privacy", "messages", "ollama", "quick_menu", "session", "settings",
    "terminal_view", "theme", "tui",
)
TESTS = ("cards", "memory_privacy", "session", "terminal")
FILES = (
    "LICENSE", "pyproject.toml", "README.md",
    *(f"assi/{name}.py" for name in MODULES),
    *(f"tests/test_{name}.py" for name in TESTS),
    "docs/INSTALL.md", "docs/MEMORY_PRIVACY.md", "docs/memory.empty.json",
    "docs/images/start.png", "docs/images/light.png",
)


def inputs():
    for name in sorted(FILES):
        path = SOURCE / name
        if not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1:
            raise SystemExit(f"Expected one regular file for {name}")
        if path.stat().st_size > 512 * 1024:
            raise SystemExit(f"Review the size of {name}")
        yield name, path.read_bytes()


def archive():
    files = dict(inputs())
    project = tomllib.loads(files["pyproject.toml"].decode())["project"]
    version = project["version"]
    if project["name"] != "assi-local" or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise SystemExit("Check project name and release version")
    root = "assi-local-" + version
    out = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.USTAR_FORMAT) as stream:
            for name, blob in files.items():
                entry = tarfile.TarInfo(root + "/" + name)
                entry.mtime = 1798416000
                entry.size = len(blob)
                entry.mode = 0o644
                stream.addfile(entry, io.BytesIO(blob))
    return root + ".tar.gz", out.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="Existing directory outside the source tree")
    target = parser.parse_args().destination.resolve()
    if not target.is_dir() or target.is_relative_to(SOURCE):
        raise SystemExit("Choose an existing release directory outside the source tree")
    name, data = archive()
    with (target / name).open("xb") as f:
        f.write(data)
    print(hashlib.sha256(data).hexdigest(), name)


if __name__ == "__main__":
    main()
