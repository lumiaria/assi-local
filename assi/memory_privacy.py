"""Generate an empty memory layout or review a single local text snippet.

No application imports, database connections, discovery, network, or file writes.
A successful structured operation always returns the same built-in template.
"""
from __future__ import annotations

import argparse
import json
from io import BufferedReader
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata


_JSON_LIMIT = 16 * 1024 * 1024
_LINE_LIMIT = 1024 * 1024
_PREVIEW_LIMIT = 64 * 1024
_MASK = "[REDACTED]"


def template() -> dict:
    """Return a fresh layout. No fields are derived from an installation or input."""
    return {
        "format": "assi.memory",
        "version": 1,
        "categories": ["aliases", "courses", "device", "identity", "preferences", "sites"],
        "fields": {
            "records": ["category", "key", "value", "source", "updated", "checked"],
            "revisions": ["id", "category", "key", "value", "source", "time"],
            "meta": ["key", "value"],
            "forgotten": ["category", "key"],
        },
        "records": [],
        "revisions": [],
        "meta": [],
        "forgotten": [],
    }


class InvalidInput(ValueError):
    """Generic on purpose. Never echo user input, filenames or parser details."""

    def __init__(self):
        super().__init__("Input unavailable or unsupported. No output produced.")


def _require(ok):
    if not ok:
        raise InvalidInput()


def _open_copy(path: Path):
    # No shell expansion, URI interpretation or default input. In particular
    # never open Assi's installed memory file, even when passed explicitly.
    _require(path.absolute().parts[-5:] != (".local", "share", "assi", "memory", "personal.sqlite3"))
    _require(path.resolve(strict=True) == path.absolute())
    before = path.lstat()
    _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        actual = os.fstat(fd)
        _require(stat.S_ISREG(actual.st_mode) and actual.st_nlink == 1
                 and os.path.samestat(before, actual))
        return os.fdopen(fd, "rb", buffering=0)
    except BaseException:
        os.close(fd)
        raise


def _check_sqlite(stream, path: Path):
    # Only a single standalone snapshot is supported. Never attach a database,
    # parse a schema, inspect rows or ask SQLite to create auxiliary files.
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            path.with_name(path.name + suffix).lstat()
        except FileNotFoundError:
            continue
        raise InvalidInput()
    header = stream.read(100)
    _require(len(header) == 100 and header[:16] == b"SQLite format 3\x00")
    page = int.from_bytes(header[16:18], "big")
    if page == 1:
        page = 65536
    size = os.fstat(stream.fileno()).st_size
    _require(512 <= page <= 65536 and page & (page - 1) == 0
             and size >= page and size % page == 0
             and header[18] in (1, 2) and header[19] in (1, 2)
             and header[21:24] == b"\x40\x20\x20")


def _reject_constant(_):
    raise InvalidInput()


def _check_json(raw: bytes, *, single_object=False):
    data = json.loads(raw.decode("utf-8-sig"), parse_constant=_reject_constant)
    _require(isinstance(data, dict if single_object else (dict, list)))


def sanitize(path: str | os.PathLike, kind: str) -> dict:
    """Discard all source data, including unknown fields and custom metadata."""
    try:
        _require(kind in ("json", "jsonl", "sqlite-copy"))
        source = Path(path)
        with _open_copy(source) as stream:
            if kind == "sqlite-copy":
                _check_sqlite(stream, source)
            elif kind == "json":
                raw = stream.read(_JSON_LIMIT + 1)
                _require(len(raw) <= _JSON_LIMIT)
                _check_json(raw)
            else:
                # FileIO is unbuffered to keep SQLite header reads exact.
                # Buffer JSONL separately for efficient bounded line reads.
                with BufferedReader(stream) as lines:
                    while line := lines.readline(_LINE_LIMIT + 1):
                        _require(len(line) <= _LINE_LIMIT)
                        if line.strip():
                            _check_json(line, single_object=True)
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        raise InvalidInput() from None
    return template()


# Local preview only. Over-redaction is preferable to partial matches that
# leave a name, path component or a second half of a wrapped credential.
_SECRET = re.compile(
    r"-----\s*(?:begin|end)|\b(?:bearer|basic\s+auth|authorization|cookie|credentials?|"
    r"password|passwd|passphrase|passwort|secret|token|api[ _-]?key|private[ _-]?key|"
    r"access[ _-]?key|refresh[ _-]?token|ssh[ -](?:rsa|ed25519)|github_pat|gh[pousr])\b|"
    r"[_-](?:secret|password|token|key)\b|凭据|令牌|密钥|密码|验证码|私钥",
    re.I,
)
_IDENTITY = re.compile(
    r"\b(?:user(?:[ -]?name|[ -]?id)?|account|login|handle|host(?:name)?|"
    r"device|owner|(?:real |full |last |first )?name|e[ -]?mail|phone|mobile|"
    r"address|postcode|passport|license|ssn|iban|dob|birthday|identification|"
    r"id|student[ -]?(?:number|id)|i am|i['’]m|call me|my name is|"
    r"benutzer(?:name)?|konto|telefon|handy|adresse|anschrift|geburtsdatum|"
    r"matrikelnummer|ausweis|ich hei(?:ße|sse)|ich bin)\b|"
    r"姓名|名字|我叫|我是|称呼|联系人|用户名?|账号|帐号|账户|昵称|邮箱|邮件地址|电话|手机|"
    r"微信|地址|住址|我住|学校|宿舍|学号|工号|身份|护照|证件|生日|出生|银行卡|设备名|主机名",
    re.I,
)
_CONTACT = re.compile(
    r"[@/\\~_%:=#?<>$]|\w[.。｡]\w|\b(?:https?|ftp|mailto|tel|www|file|ssh|home|userprofile|localhost)\b|"
    r"[a-z]{20,}|\b[a-z]+-[a-z]+-[a-z-]+\b|(?:\[|\()\s*(?:at|dot)\s*(?:\]|\))",
    re.I,
)


def preview(text: str) -> str:
    """Mask suspicious lines for manual inspection. This is not anonymization."""
    _require(isinstance(text, str) and len(text.encode("utf-8")) <= _PREVIEW_LIMIT)
    _require("\x00" not in text)
    normalized = unicodedata.normalize("NFKC", text.replace("\r\n", "\n"))
    if (_SECRET.search(normalized) or normalized.lstrip().startswith(("{", "["))
            or any(unicodedata.category(c).startswith("C") for c in normalized if c not in "\n\t")):
        return _MASK
    result = []
    for line in normalized.splitlines():
        label = _IDENTITY.search(line)
        if line.rstrip().endswith((":", "=")) or (label and not line[label.end():].strip(" \t:=-")):
            # A field heading can place the identifying value on a later line.
            return _MASK
        suspicious = label or _CONTACT.search(line) or any(c.isnumeric() for c in line)
        if suspicious:
            if not result or result[-1] != _MASK:
                result.append(_MASK)
        else:
            result.append(line)
    return "\n".join(result)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default error output can include a private argument.
        raise InvalidInput()


def _parse(argv):
    parser = _Parser(prog="assi-local --privacy", allow_abbrev=False,
                     description="Create an empty layout or inspect a local text preview.")
    modes = parser.add_subparsers(dest="action")
    modes.add_parser("template", help="Print the built-in empty layout (default).")
    clean = modes.add_parser("sanitize", help="Check an explicit copy, discard everything.",
                             allow_abbrev=False)
    sources = clean.add_mutually_exclusive_group(required=True)
    for kind in ("json", "jsonl", "sqlite-copy"):
        sources.add_argument("--" + kind, metavar="FILE", action="append")
    view = modes.add_parser("preview", help="Review one local plain-text snippet.",
                            allow_abbrev=False)
    view.add_argument("--stdin", action="store_true", required=True,
                      help="Read one UTF-8 snippet from redirected standard input.")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    try:
        args = _parse(argv)
        if args.action == "preview":
            _require(sys.stdin is not None and not sys.stdin.isatty())
            raw = getattr(sys.stdin, "buffer", sys.stdin).read(_PREVIEW_LIMIT + 1)
            _require(len(raw) <= _PREVIEW_LIMIT)
            output = preview(raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw)
            print("Local preview only. Review names and context. Share only the empty template.",
                  file=sys.stderr)
        else:
            data = template()
            if args.action == "sanitize":
                for kind in ("json", "jsonl", "sqlite-copy"):
                    paths = getattr(args, kind.replace("-", "_"))
                    if paths:
                        _require(len(paths) == 1)
                        data = sanitize(paths[0], kind)
                        break
            output = json.dumps(data, ensure_ascii=True, indent=2)
        if hasattr(sys.stdout, "buffer"):
            sys.stdout.buffer.write((output + "\n").encode("utf-8"))
        else:
            print(output)
    except (ValueError, OSError, UnicodeError):
        print(str(InvalidInput()), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
