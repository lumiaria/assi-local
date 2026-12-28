#!/usr/bin/env python3
"""Offline regression tests using only the tiny generated project below."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BUILD = Path(__file__).with_name("build_linux.py")
PROJECT = """[project]
name = "assi-local"
version = "5.4.18"
requires-python = ">=3.11"
dependencies = ["prompt-toolkit>=3.0.36,<4"]

[project.scripts]
assi-local = "assi.cli:main"
"""


def fixture(path):
    (path / "assi").mkdir(parents=True)
    (path / "assi/__init__.py").write_text("")
    (path / "assi/cli.py").write_text('def main():\n    print("sample ok")\n')
    (path / "pyproject.toml").write_text(PROJECT)
    (path / "README.md").write_text("Example only.\n")
    (path / "LICENSE").write_text("MIT\n")
    for item in (".env", "assi/sample.sqlite", "learning/extra.py", "docs/note.md"):
        (path / item).parent.mkdir(exist_ok=True)
        (path / item).write_text("EXCLUDED_SENTINEL\n")
    (path / "setup.py").write_text('raise RuntimeError("do not run hooks")\n')


def tree(path):
    return {f.relative_to(path): f.read_bytes() for f in path.rglob("*") if f.is_file()}


class TestBuild(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src, self.out = self.root / "source", self.root / "repository"
        fixture(self.src)

    def invoke(self, *args, out=None, ok=True):
        result = subprocess.run([sys.executable, "-I", "-B", BUILD, self.src, out or self.out, *args],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr + result.stdout)

    def test_build(self):
        self.invoke()
        self.invoke("--verify")
        expected = tree(self.out)
        self.assertEqual(len(expected), 17)
        other = self.root / "second"
        self.invoke(out=other)
        self.assertEqual(tree(other), expected)
        self.invoke("--reindex")
        self.assertEqual(tree(self.out), expected)
        self.invoke(ok=False)
        self.assertEqual(tree(self.out), expected)
        self.assertFalse(any(f.is_symlink() for f in self.out.rglob("*")))
        self.assertFalse(any(os.fsencode(self.root) in blob or b"EXCLUDED_SENTINEL" in blob
                             for blob in expected.values()))
        for suffix in ("*.deb", "*.rpm", "*.pkg.tar.zst"):
            package, = self.out.rglob(suffix)
            extracted = self.root / package.suffix
            extracted.mkdir()
            if suffix == "*.deb":
                subprocess.run(["dpkg-deb", "--extract", package, extracted], check=True)
            else:
                subprocess.run(["bsdtar", "-xf", package, "-C", extracted], check=True)
            self.assertEqual(subprocess.check_output([extracted / "usr/bin/assi-local"]), b"sample ok\n")
            self.assertFalse(any(b"EXCLUDED_SENTINEL" in blob for blob in tree(extracted).values()))
        for file in ("apt/Packages", "arch/assi-local.db", "fedora/repodata/repomd.xml"):
            path = self.out / file
            path.write_bytes(b"corrupt")
            self.invoke("--verify", ok=False)
            path.write_bytes(expected[Path(file)])
        (self.out / "apt/InRelease").write_bytes(b"existing metadata")
        self.invoke("--reindex", ok=False)
        self.assertEqual((self.out / "apt/InRelease").read_bytes(), b"existing metadata")

    def test_refusals(self):
        for old, new in (("5.4.18", "5.4.18rc1"), ("prompt-toolkit", "unknown"),
                         ("assi.cli:main", "custom:main"), ("<4", "!=4")):
            (self.src / "pyproject.toml").write_text(PROJECT.replace(old, new))
            self.invoke(ok=False)
            self.assertFalse(self.out.exists())
        (self.src / "pyproject.toml").write_text(PROJECT)
        (self.src / "assi/linked.py").symlink_to(self.src / ".env")
        self.invoke(ok=False)
        self.assertFalse(self.out.exists())
        (self.src / "assi/linked.py").unlink()
        self.invoke("--base-url", "http://example.invalid", ok=False)
        self.invoke("--base-url", "https://example.invalid/repo\nbad=1", ok=False)
        self.invoke(out=self.src / "nested", ok=False)
        (self.src / "LICENSE").unlink()
        self.invoke(ok=False)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture":
        fixture(Path(sys.argv[2]))
    else:
        unittest.main()
