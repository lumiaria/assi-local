#!/usr/bin/env python3
"""Build or verify Assi's minimal Linux packages without importing project code."""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from email.utils import formatdate

NAME = "assi-local"
OWNER = "lumiaria <126598941+lumiaria@users.noreply.github.com>"
URL = "https://github.com/lumiaria/assi-local"
BASE = "https://raw.githubusercontent.com/lumiaria/assi-local/packages"
DESCRIPTION = "Local terminal assistant for Ollama"
SHARE = f"usr/share/{NAME}"
LAUNCHER = b"""#!/usr/bin/python3 -I
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "share" / "assi-local"))
from assi.cli import main

raise SystemExit(main())
"""
NATIVE = {
    "python": ("python3", "python3", "python"),
    "prompt-toolkit": ("python3-prompt-toolkit", "python3-prompt-toolkit", "python-prompt_toolkit"),
}
EPOCH = int(os.environ.get("SOURCE_DATE_EPOCH", "1798416000"))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    check(not path.is_symlink() and path.is_file(), f"Not a regular file: {path}")
    return path.read_bytes()


def write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data.encode() if isinstance(data, str) else data)
    path.chmod(mode)
    os.utime(path, (EPOCH, EPOCH))


def run(*args, data=None, **extra):
    result = subprocess.run(args, input=data, capture_output=True, env={**os.environ, **extra})
    if result.returncode:
        reason = (result.stdout + result.stderr).decode(errors="replace").strip()
        raise ValueError(f"{args[0]} failed: {reason[-2000:]}")
    return result.stdout


def dependencies(project):
    """Only numeric constraints with a known native equivalent are accepted."""
    native = ([], [], [])
    check("dependencies" not in project.get("dynamic", []), "Use static project dependencies")
    for req in ["python" + project["requires-python"], *project["dependencies"]]:
        match = re.fullmatch(r"([a-zA-Z0-9._-]+)\s*(.*)", req)
        check(match, f"Bad requirement: {req}")
        name, bounds = match.groups()
        key = name.lower().replace("_", "-")
        check(key in NATIVE, f"No native package mapping for {req}")
        for bound in bounds.split(","):
            spec = re.fullmatch(r"(>=|<=|==|<|>)\s*(\d+(?:\.\d+)*)", bound.strip())
            check(spec, f"Unsupported version constraint: {req}")
            op, version = spec.groups()
            deb, rpm, arch = NATIVE[key]
            deb_op = {"==": "=", "<": "<<", ">": ">>"}.get(op, op)
            op = "=" if op == "==" else op
            native[0].append(f"{deb} ({deb_op} {version})")
            native[1].append(f"{rpm} {op} {version}")
            native[2].append(f"{arch}{op}{version}")
    return native


def project_files(source):
    meta = tomllib.loads(read(source / "pyproject.toml").decode())["project"]
    check(meta["name"] == NAME and meta["scripts"]["assi-local"] == "assi.cli:main",
          "Expected assi-local with the assi.cli:main entry point")
    version = meta["version"]
    check(re.fullmatch(r"\d+\.\d+\.\d+", version), "Use a numeric major.minor.patch version")
    package = source / "assi"
    check(package.is_dir() and not package.is_symlink(), "Invalid assi/ directory")
    payload = {"usr/bin/assi-local": LAUNCHER}
    for path in sorted(package.glob("*.py")):
        check(re.fullmatch(r"[a-zA-Z_]\w*\.py", path.name, re.ASCII), "Invalid module name")
        payload[f"{SHARE}/assi/{path.name}"] = read(path)
    for name in ("__init__.py", "cli.py"):
        check(f"{SHARE}/assi/{name}" in payload, f"Missing assi/{name}")
    payload[f"usr/share/doc/{NAME}/README.md"] = read(source / "README.md")
    payload[f"usr/share/licenses/{NAME}/LICENSE"] = read(source / "LICENSE")
    return version, dependencies(meta), payload


def archive(entries):
    """Generate an ordered root-owned tar, including parent directories."""
    buf = io.BytesIO()
    dirs = {str(p) for name in entries for p in Path(name).parents if str(p) != "."}
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name in sorted(dirs | entries.keys()):
            item = tarfile.TarInfo(name)
            item.mtime = EPOCH
            item.uname = item.gname = "root"
            item.mode = 0o755 if name in dirs or name == "usr/bin/assi-local" else 0o644
            if name in dirs:
                item.type = tarfile.DIRTYPE
                tar.addfile(item)
            else:
                item.size = len(entries[name])
                tar.addfile(item, io.BytesIO(entries[name]))
    return buf.getvalue()


def package_arch(path, ver, deps, payload):
    pkginfo = f"""pkgname = {NAME}
pkgbase = {NAME}
pkgver = {ver}-1
pkgdesc = {DESCRIPTION}
url = {URL}
builddate = {EPOCH}
packager = {OWNER}
size = {sum(map(len, payload.values()))}
arch = any
license = MIT
""" + "".join(f"depend = {item}\n" for item in deps)
    entries = {".PKGINFO": pkginfo.encode(), **payload}
    mtree = run("bsdtar", "-cf", "-", "--format=mtree",
                "--options=mtree:!all,mtree:type,mtree:uid,mtree:gid,mtree:mode,"
                "mtree:time,mtree:size,mtree:sha256", "@-", data=archive(entries))
    entries[".MTREE"] = gzip.compress(mtree, mtime=0)
    write(path, run("zstd", "-q", "--single-thread", "-15", "-c", data=archive(entries)))


def control(ver, deps, payload):
    return f"""Package: {NAME}
Version: {ver}-1
Section: utils
Priority: optional
Architecture: all
Maintainer: {OWNER}
Installed-Size: {sum((len(v) + 1023) // 1024 for v in payload.values())}
Depends: {', '.join(deps)}
Homepage: {URL}
Description: {DESCRIPTION}
"""


def package_rpm(path, ver, deps, root, work):
    requires = "".join(f"Requires: {item}\n" for item in deps)
    spec = work / f"{NAME}.spec"
    write(spec, f"""%global __spec_install_post %{{nil}}
%global __check_files %{{nil}}
%global source_date_epoch_from_changelog 0
%global use_source_date_epoch_as_buildtime 1
%global clamp_mtime_to_source_date_epoch 1
%global _buildhost builder.invalid
%global _rpmformat 4
%global _binary_payload w6.xzdio
Name: {NAME}
Version: {ver}
Release: 1
Summary: {DESCRIPTION}
License: MIT
URL: {URL}
Packager: {OWNER}
BuildArch: noarch
AutoReqProv: no
{requires}
%description
{DESCRIPTION}.

%install
mkdir -p "%{{buildroot}}"
cp -a "$PAYLOAD/usr" "%{{buildroot}}/"

%files
%defattr(-,root,root,-)
/usr/bin/assi-local
/{SHARE}
/usr/share/doc/{NAME}
/usr/share/licenses/{NAME}
""")
    run("rpmbuild", "-bb", "--define", f"_topdir {work}/rpm", "--define",
        f"_tmppath {work}", spec, PAYLOAD=str(root))
    write(path, read(work / "rpm/RPMS/noarch" / path.name))


def packages(directory, version):
    return (directory / "apt" / f"{NAME}_{version}-1_all.deb",
            directory / "fedora" / f"{NAME}-{version}-1.noarch.rpm",
            directory / "arch" / f"{NAME}-{version}-1-any.pkg.tar.zst")


def build(directory, work, ver, deps, payload):
    deb, rpm, arch = packages(directory, ver)
    root = work / "payload"
    for name, data in payload.items():
        write(root / name, data, 0o755 if name == "usr/bin/assi-local" else 0o644)
    write(root / "DEBIAN/control", control(ver, deps[0], payload))
    for path in root.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
            os.utime(path, (EPOCH, EPOCH))
    root.chmod(0o755)
    os.utime(root, (EPOCH, EPOCH))
    deb.parent.mkdir()
    run("dpkg-deb", "--root-owner-group", "--threads-max=1", "-Zxz", "--build", root, deb)
    package_rpm(rpm, ver, deps[1], root, work)
    package_arch(arch, ver, deps[2], payload)


def unpack(data):
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as stream:
        for entry in stream:
            name = entry.name.removeprefix("./")
            check(not name.startswith("/") and ".." not in name.split("/"), "Invalid archive path")
            if entry.isdir():
                continue
            check(entry.isfile() and name not in files, f"Unexpected archive member: {name}")
            files[name] = stream.extractfile(entry).read()
    return files


def checked_payload(data, payload, arch=False):
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for item in tar:
            check(item.uid == item.gid == 0, "Non-root package ownership")
            expected = 0o755 if item.isdir() or item.name.removeprefix("./") == "usr/bin/assi-local" else 0o644
            check(item.mode == expected, f"Unexpected file mode: {item.name}")
    files = unpack(data)
    if arch:
        mtree = gzip.decompress(files.pop(".MTREE"))
        for name, blob in files.items():
            check(f"./{name} ".encode() in mtree and sha(blob).encode() in mtree, "Bad mtree")
        pkginfo = files.pop(".PKGINFO")
    check(files == payload, "Package contents differ from the source allowlist")
    if arch:
        return pkginfo.decode().splitlines()


def check_packages(directory, ver, deps, payload):
    deb, rpm, arch = packages(directory, ver)
    for path in (deb, rpm, arch):
        read(path)
    check(unpack(run("dpkg-deb", "--ctrl-tarfile", deb)) ==
          {"control": control(ver, deps[0], payload).encode()}, "Unexpected Debian control files")
    checked_payload(run("dpkg-deb", "--fsys-tarfile", deb), payload)
    # Digest and content checks only. Trust verification is a separate publishing step.
    run("rpmkeys", "--checksig", "--nosignature", rpm)
    query = ["rpm", "-qp", "--nosignature"]
    check(run(*query, "--qf", "%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}.rpm", rpm).decode()
          == rpm.name and not run(*query, "--scripts", rpm), "Unexpected RPM name or scripts")
    requires = run(*query, "--requires", rpm).decode().splitlines()
    check(sorted(r for r in requires if not r.startswith("rpmlib(")) == sorted(deps[1]),
          "Unexpected RPM dependencies")
    for package in (rpm, arch):
        data = run("bsdtar", "-cf", "-", "--format=ustar", "@" + str(package))
        details = checked_payload(data, payload, package == arch)
    check(f"pkgname = {NAME}" in details and f"pkgver = {ver}-1" in details and
          [s[9:] for s in details if s.startswith("depend = ")] == deps[2], "Bad .PKGINFO")


def clients(base):
    return {
        f"clients/{NAME}.sources": f"""Types: deb
URIs: {base}/apt/
Suites: ./
Signed-By: /etc/apt/keyrings/{NAME}.asc
""",
        f"clients/{NAME}.repo": f"""[{NAME}]
name=Assi Local
baseurl={base}/fedora/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/{NAME}.asc
""",
        f"clients/{NAME}.conf": f"""[{NAME}]
SigLevel = Required TrustedOnly
Server = {base}/arch
""",
    }


def apt_index(deb, compressed=None):
    blob = read(deb)
    info = run("dpkg-deb", "--field", deb).decode().rstrip() + "\n"
    info += f"Filename: {deb.name}\nSize: {len(blob)}\nSHA256: {sha(blob)}\n\n"
    if compressed is None:
        compressed = gzip.compress(info.encode(), mtime=0)
    check(gzip.decompress(compressed) == info.encode(), "Bad APT compressed package list")
    indexes = {"Packages": info.encode(), "Packages.gz": compressed}
    release = f"Origin: {NAME}\nLabel: {NAME}\nDate: {formatdate(EPOCH, usegmt=True)}\nSHA256:\n"
    for filename, data in indexes.items():
        release += f" {sha(data)} {len(data):16} {filename}\n"
    return {f"apt/{k}": v for k, v in {**indexes, "Release": release.encode()}.items()}


def make_indexes(directory, ver, work, base):
    deb, rpm, arch = packages(directory, ver)
    outputs = {**apt_index(deb), **clients(base)}
    # Isolate all native tools from previous indexes, symlinks and unrelated RPMs.
    fedora = work / "fedora"
    write(fedora / rpm.name, read(rpm))
    run("createrepo_c", "--general-compress-type", "gz", "--checksum", "sha256",
        "--revision", str(EPOCH), "--set-timestamp-to-revision", "--no-database", fedora)
    for path in (fedora / "repodata").iterdir():
        outputs[f"fedora/repodata/{path.name}"] = read(path)
    run("repo-add", "-q", "--include-sigs", work / f"{NAME}.db.tar.gz", arch)
    # repo-add's tar headers contain the build user and time. Replace headers and
    # symlinks with normalized, root-owned archives and byte-for-byte copies.
    for kind in ("db", "files"):
        filename = f"{NAME}.{kind}"
        members = unpack(read(work / f"{filename}.tar.gz"))
        data = gzip.compress(archive(members), mtime=0)
        outputs[f"arch/{filename}"] = outputs[f"arch/{filename}.tar.gz"] = data
    for name, data in outputs.items():
        write(directory / name, data)


def verify(directory, ver, base, payload):
    deb, rpm, arch = packages(directory, ver)
    check(all(not p.is_symlink() and (p.is_dir() or p.is_file()) for p in directory.rglob("*")),
          "The output tree must contain only regular files and directories")
    indexes = apt_index(deb, read(directory / "apt/Packages.gz"))
    for name, data in {**indexes, **clients(base)}.items():
        check(read(directory / name) == (data.encode() if isinstance(data, str) else data), name)
    repomd = ET.fromstring(read(rpm.parent / "repodata/repomd.xml"))
    indexes = {}
    for entry in repomd.findall("{*}data"):
        kind = entry.attrib["type"]
        digest = entry.findtext("{*}checksum")
        ref = entry.find("{*}location").attrib["href"]
        check(kind in ("primary", "filelists", "other") and re.fullmatch("[a-f0-9]{64}", digest)
              and ref == f"repodata/{digest}-{kind}.xml.gz", "Bad RPM metadata reference")
        blob = read(rpm.parent / ref)
        check(sha(blob) == digest, f"Bad RPM {kind} checksum")
        data = gzip.decompress(blob)
        check(sha(data) == entry.findtext("{*}open-checksum"), f"Bad RPM {kind} content")
        indexes[kind] = ET.fromstring(data)
    check(set(indexes) == {"primary", "filelists", "other"}, "Missing RPM indexes")
    primary = indexes["primary"].findall("{*}package")
    check(len(primary) == 1 and primary[0].find("{*}location").attrib["href"] == rpm.name and
          primary[0].findtext("{*}checksum") == sha(read(rpm)), "Bad indexed RPM")
    entry = f"{NAME}-{ver}-1/"
    for kind in ("db", "files"):
        data = read(arch.parent / f"{NAME}.{kind}")
        check(data == read(arch.parent / f"{NAME}.{kind}.tar.gz"), "Arch db copies differ")
        members = unpack(data)
        desc = members[entry + "desc"].decode()
        check(f"%FILENAME%\n{arch.name}\n" in desc and f"%SHA256SUM%\n{sha(read(arch))}\n" in desc,
              "Bad indexed Arch package")
        sig = Path(str(arch) + ".sig")
        if sig.exists():
            encoded = base64.b64encode(read(sig)).decode()
            check(f"%PGPSIG%\n{encoded}\n" in desc, "Missing Arch package signature in index")
        if kind == "files":
            files = members[entry + "files"].decode().splitlines()
            check(set(payload) <= set(files), "Incomplete Arch files index")


def reindex(directory, stage, ver):
    """Refresh only known metadata. Preserve all signed package files in place."""
    for name in ("apt/InRelease", "apt/Release.gpg", "fedora/repodata/repomd.xml.asc",
                 f"arch/{NAME}.db.sig", f"arch/{NAME}.files.sig",
                 f"arch/{NAME}.db.tar.gz.sig", f"arch/{NAME}.files.tar.gz.sig"):
        check(not (directory / name).exists(), "Refresh indexes before signing metadata")
    for path in stage.rglob("*"):
        if path.is_file() and path not in packages(stage, ver) and not path.name.endswith(".sig"):
            target = directory / path.relative_to(stage)
            target.parent.mkdir(exist_ok=True, parents=True)
            path.replace(target)
    repodata = directory / "fedora/repodata"
    current = read(repodata / "repomd.xml")
    for old in repodata.glob("*.xml.gz"):
        match = re.fullmatch(r"([a-f0-9]{64})-(primary|other|filelists)\.xml\.gz", old.name)
        if match and old.name.encode() not in current and match[1] == sha(read(old)):
            old.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--base-url", default=BASE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="check files and metadata, not signatures")
    mode.add_argument("--reindex", action="store_true", help="refresh metadata after package signing")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    check(re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::\d+)?(?:/[\w.~-]+)*", base),
          "Expected an HTTPS base URL")
    check(not args.source.is_symlink() and not args.dest.is_symlink(), "Invalid symlink")
    source, dest = args.source.resolve(), args.dest.resolve()
    check(not source.is_relative_to(dest) and not dest.is_relative_to(source),
          "Keep source and destination trees separate")
    check(dest.is_dir() if args.verify or args.reindex else not dest.exists(),
          "Use a fresh destination for builds or an existing one for verification or reindexing")
    if dest.exists():
        check(not any(p.is_symlink() for p in dest.rglob("*")), "No symlinks allowed in repository")
    ver, deps, payload = project_files(source)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        check(re.fullmatch(r"[/a-zA-Z0-9._-]+", temp), "Use a simple temporary directory path")
        env = {k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH", "MAKEPKG_LIBRARY") if k in os.environ}
        os.environ.clear()
        os.environ.update(env, HOME=temp, TMPDIR=temp, LC_ALL="C", TZ="UTC", SOURCE_DATE_EPOCH=str(EPOCH))
        os.umask(0o022)
        if args.verify:
            check_packages(dest, ver, deps, payload)
            verify(dest, ver, base, payload)
        else:
            with tempfile.TemporaryDirectory(dir=dest.parent) as container:
                stage = Path(container) / "repository"
                stage.mkdir()
                if args.reindex:
                    for original in packages(dest, ver):
                        write(stage / original.relative_to(dest), read(original))
                    signature = Path(str(packages(dest, ver)[2]) + ".sig")
                    if signature.exists():
                        write(stage / signature.relative_to(dest), read(signature))
                else:
                    build(stage, work, ver, deps, payload)
                check_packages(stage, ver, deps, payload)
                make_indexes(stage, ver, work, base)
                verify(stage, ver, base, payload)
                if args.reindex:
                    reindex(dest, stage, ver)
                else:
                    stage.rename(dest)
    print(f"{NAME} {ver}-1: package contents and repository indexes verified.")
    print("Publisher signatures require separate verification.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, EOFError, tarfile.TarError, ET.ParseError) as error:
        raise SystemExit(f"build_linux: {error}") from None
