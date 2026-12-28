"""Synthetic fixtures only. No installed Assi data or configuration is used."""
from contextlib import closing, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from assi import memory_privacy as privacy


class MemoryPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        package = self.root / "assi"
        package.mkdir()
        (package / "__init__.py").write_bytes(b"")
        shutil.copyfile(privacy.__file__, package / "memory_privacy.py")
        self.marker = "fixture-never-publish"
        self.path = self.root / (self.marker + ".data")
        self.empty = (json.dumps(privacy.template(), indent=2) + "\n").encode()

    def cli(self, *args, data=b""):
        # No site-packages. Only the module being shipped and an empty package.
        env = dict(os.environ, HOME=str(self.root), PYTHONPATH="", PYTHONNOUSERSITE="1")
        proc = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "assi.memory_privacy", *args],
            cwd=self.root, env=env, input=data, capture_output=True, timeout=10,
        )
        self.assertNotIn(self.marker.encode(), proc.stdout + proc.stderr)
        self.assertNotIn(os.fsencode(self.root), proc.stdout + proc.stderr)
        return proc

    def rejected(self, *args, data=b""):
        result = self.cli(*args, data=data)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertEqual(result.stderr, (str(privacy.InvalidInput()) + "\n").encode())

    def empty_result(self, *args):
        result = self.cli(*args, data=self.marker.encode())
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, self.empty)
        self.assertFalse(result.stderr)

    def test_explicit_and_default_template_read_nothing(self):
        self.empty_result()
        self.empty_result("template")
        with patch.object(privacy, "_open_copy", side_effect=AssertionError), \
                patch.object(Path, "home", side_effect=AssertionError), \
                patch.object(sys, "stdin", None), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(privacy.main(["template"]), 0)
            self.assertEqual(out.getvalue().encode(), self.empty)

    def test_layout_is_fixed_and_mutation_cannot_poison_subsequent_output(self):
        obj = privacy.template()
        self.assertEqual(obj["version"], 1)
        self.assertEqual(obj["format"], "assi.memory")
        self.assertEqual(set(obj["categories"]),
                         {"aliases", "courses", "device", "identity", "preferences", "sites"})
        self.assertEqual(obj["fields"], {
            "records": ["category", "key", "value", "source", "updated", "checked"],
            "revisions": ["id", "category", "key", "value", "source", "time"],
            "meta": ["key", "value"], "forgotten": ["category", "key"],
        })
        self.assertEqual(set(obj), {"format", "version", "categories", "fields", *obj["fields"]})
        for name in obj["fields"]:
            self.assertEqual(obj[name], [])
            obj[name].append(self.marker)
        obj["categories"].clear()
        self.assertEqual(privacy.template(), json.loads(self.empty))

    def test_json_discards_everything_including_field_names_and_fingerprints(self):
        objects = [{self.marker: [self.marker], "fields": {"records": [self.marker]},
                    "records": [self.marker] * 19, "source": self.marker, "last_access": 123},
                   [dict(secret=self.marker)], {}, []]
        for obj in objects:
            source = json.dumps(obj).encode()
            self.path.write_bytes(source)
            self.empty_result("sanitize", "--json", str(self.path))
            self.assertEqual(self.path.read_bytes(), source)

    def test_json_lines_are_checked_to_the_end_without_partial_output(self):
        row = json.dumps(dict(value=self.marker)).encode()
        self.path.write_bytes(b"\xef\xbb\xbf" + row + b"\n\n" + row)
        self.empty_result("sanitize", "--jsonl", str(self.path))
        self.path.write_bytes(row + b"\n{bad")
        self.rejected("sanitize", "--jsonl", str(self.path))
        self.path.write_bytes(b"")
        self.empty_result("sanitize", "--jsonl", str(self.path))

    def test_invalid_inputs_never_echo_content_or_filenames(self):
        self.rejected("sanitize", "--json", str(self.path))
        for payload in (b"\xff", b"false", b"{bad", b'[NaN]', b'{"a":Infinity}'):
            self.path.write_bytes(payload)
            self.rejected("sanitize", "--json", str(self.path))
        self.path.write_bytes(b"[]")
        self.rejected("sanitize", "--jsonl", str(self.path))
        self.rejected("sanitize", "--sqlite-copy", str(self.path))

    def test_explicit_cli_modes_and_fail_closed_options(self):
        self.path.write_bytes(b"{}")
        for args in (["preview"], ["preview", self.marker], ["template", self.marker],
                     ["sanitize"], ["sanitize", "--js", str(self.path)], [self.marker],
                     ["sanitize", "--json", str(self.path), "--jsonl", str(self.path)],
                     ["sanitize", "--json", str(self.path), "--json", str(self.path)]):
            self.rejected(*args)
        for action in ("template", "sanitize", "preview"):
            self.assertEqual(self.cli(action, "--help").returncode, 0)

    def test_limits_apply_before_any_output(self):
        with patch.object(privacy, "_JSON_LIMIT", 4), patch.object(privacy, "_LINE_LIMIT", 4):
            self.path.write_bytes(b'{"x":1}')
            for kind in ("json", "jsonl"):
                with self.assertRaises(privacy.InvalidInput):
                    privacy.sanitize(self.path, kind)
        self.rejected("preview", "--stdin", data=b"x" * (64 * 1024 + 1))

    def database(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE sample (payload TEXT)")
            db.execute("INSERT INTO sample VALUES (?)", (self.marker,))
            db.commit()

    def test_read_only_snapshot_has_no_new_files_or_changed_bytes(self):
        self.database()
        self.path.chmod(0o400)
        before = self.path.stat()
        contents = self.path.read_bytes()
        files = set(self.root.iterdir())
        self.empty_result("sanitize", "--sqlite-copy", str(self.path))
        self.assertEqual(files, set(self.root.iterdir()))
        self.assertEqual(before.st_mtime_ns, self.path.stat().st_mtime_ns)
        self.assertEqual(self.path.read_bytes(), contents)
        with patch.object(sqlite3, "connect", side_effect=AssertionError):
            self.assertEqual(privacy.sanitize(self.path, "sqlite-copy"), privacy.template())

    def test_only_header_is_read_from_snapshot(self):
        self.database()
        with self.path.open("rb", buffering=0) as source:
            privacy._check_sqlite(source, self.path)
            self.assertEqual(source.tell(), 100)

    def test_snapshot_with_sidecars_or_invalid_header_is_rejected(self):
        self.database()
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(self.path) + suffix)
            sidecar.touch()
            self.rejected("sanitize", "--sqlite-copy", str(self.path))
            self.assertTrue(sidecar.exists())
            sidecar.unlink()
        self.path.write_bytes(self.path.read_bytes()[:100])
        self.rejected("sanitize", "--sqlite-copy", str(self.path))

    @unittest.skipUnless(os.name == "posix", "POSIX file fixtures")
    def test_links_pipes_and_directories_are_rejected(self):
        self.path.write_bytes(b"{}")
        alias = self.root / "alias"
        alias.symlink_to(self.path)
        self.rejected("sanitize", "--json", str(alias))
        alias.unlink()
        os.link(self.path, alias)
        self.rejected("sanitize", "--json", str(self.path))
        alias.unlink()
        os.mkfifo(alias)
        self.rejected("sanitize", "--json", str(alias))
        self.rejected("sanitize", "--json", str(self.root))

    def test_installed_layout_is_rejected_even_when_passed_explicitly(self):
        target = self.root / ".local/share/assi/memory/personal.sqlite3"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"{}")
        with patch.object(os, "open", side_effect=AssertionError):
            with self.assertRaises(privacy.InvalidInput):
                privacy.sanitize(target, "json")

    def test_preview_keeps_unrelated_lines_and_warns_on_stderr(self):
        text = f"Read a chapter\n{self.marker}@example.invalid\nHave a break"
        result = self.cli("preview", "--stdin", data=text.encode())
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"Read a chapter\n[REDACTED]\nHave a break\n")
        self.assertIn(b"Local preview only", result.stderr)

    def test_preview_supports_contact_path_and_identifier_formats(self):
        for text in ("@fixture_handle", "alpha＠example.invalid", "host.example", "www.example.invalid",
                     "https://example.invalid/a?b=c", "file:///tmp/fixture", "/tmp/local notes",
                     r"C:\Users\fixture\work", r"\\host\share", "~/folder", "login fixture",
                     "username fixture", "phone +1 (000) 555-0100", "ID XY-000", "192.0.2.1",
                     "name Example", "Ich heiße Beispiel", "Matrikelnummer ABC", "姓名 测试",
                     "我的微信是示例", "学号 示例", "unusual\u202econtrol", "a" * 64000):
            self.assertEqual(privacy.preview(text), "[REDACTED]")

    def test_preview_masks_multiline_credentials_and_field_headings(self):
        for heading in ("Authorization: Bearer", "password:", "API_KEY =", "Credential:",
                        "ACCOUNT_TOKEN=", "-----BEGIN EXAMPLE-----", "用户名：", "Name:",
                        "Passwort:", "Cookie:", "token:"):
            self.assertEqual(privacy.preview(heading + "\nwrapped\nvalue"), "[REDACTED]")

    def test_preview_rejects_binary_or_invalid_utf8_and_masks_structured_text(self):
        self.rejected("preview", "--stdin", data=b"\x00")
        self.rejected("preview", "--stdin", data=b"\xff")
        self.assertEqual(privacy.preview('{"field": "sample"}'), "[REDACTED]")

    def test_preview_is_explicit_redirected_stdin_only(self):
        class Terminal(io.StringIO):
            def isatty(self):
                return True
        with patch.object(sys, "stdin", Terminal(self.marker)), \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(privacy.main(["preview", "--stdin"]), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn(self.marker, err.getvalue())


if __name__ == "__main__":
    unittest.main()
