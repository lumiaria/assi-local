# Assi Linux package builder

Build the public Assi core from a reviewed, clean source tree. No project imports, setup hooks, package installation, repository uploads, automatic enrollment or signing occur in the builder. Keep private data, learning plugins, release credentials and generated files outside the source.

## Build an upstream release archive

From this directory run `python3 -I -B source_archive.py "$DESTINATION"` with an existing empty directory outside the checkout. The file list is explicit. Check changes to that list and the content of each file before publishing. Archive contents exclude downstream recipes, indexes and key material. Community packaging instructions are in [community/README.md](community/README.md).

## Build Linux packages

Use Python 3.11 or newer with `dpkg-deb`, `rpmbuild`, `rpm`, `rpmkeys`, `createrepo_c`, `repo-add`, `bsdtar` and `zstd` on the path. On Fedora the relevant packages include `dpkg`, `rpm-build`, `rpm`, `createrepo_c`, `pacman`, `bsdtar` and `zstd`. No Python modules beyond the standard library are required to build. Run without root privileges.

```sh
export SOURCE_DATE_EPOCH=1798416000
python3 -I -B build_linux.py "$SOURCE" "$DEST"
python3 -I -B build_linux.py "$SOURCE" "$DEST" --verify
```

`SOURCE` and `DEST` must be separate trees. The output parent must exist and `DEST` must be new for an initial build. Use a simple temporary path and keep `SOURCE_DATE_EPOCH` unchanged during the release. The default timestamp is 2026-12-28 at 00:00 UTC. For future releases set it to the release timestamp.

The builder reads static values from `pyproject.toml`, expects the project name `assi-local` and the entry point `assi.cli:main`, and sets revision 1. It packages only the reviewed regular files `assi/*.py`, `README.md` and `LICENSE`, plus a generated `/usr/bin/assi-local` launcher. Review the content of all allowed files before packaging. The launcher loads its own modules from `/usr/share/assi-local/assi` using the system Python in isolated mode.

The only mapped dependencies are Python and prompt-toolkit with numeric version constraints. Unmapped dependencies stop the build. The current public core requires Python 3.11 or newer and prompt-toolkit from 3.0.36 to below 4. Debian uses [python3-prompt-toolkit](https://packages.debian.org/trixie/python3-prompt-toolkit), Fedora uses `python3-prompt-toolkit` and Arch uses [python-prompt_toolkit](https://archlinux.org/packages/extra/any/python-prompt_toolkit/). Install runtime dependencies from the distribution or provide them in the offline environment. The packages do not bundle Python, Ollama or models.

## Repository layout and signing order

`--base-url` defaults to `https://raw.githubusercontent.com/lumiaria/assi-local/packages`. Set it consistently across all invocations if the destination changes. The builder emits regular files, including actual compressed copies of the Arch databases in place of symlinks.

1. Build the three package archives. Keep private signing material outside `DEST`.
2. Sign the Fedora RPM in place. Create a detached binary OpenPGP signature alongside the Arch archive with the suffix `.pkg.tar.zst.sig`. A detached `.deb.sig` can be supplied for manual verification of direct downloads.
3. Run `python3 -I -B build_linux.py "$SOURCE" "$DEST" --reindex`. It regenerates the signed RPM's checksums and embeds the Arch package signature in the databases. Existing metadata signatures block this step.
4. Sign `apt/Release` as cleartext `apt/InRelease` and armored detached `apt/Release.gpg`. Sign `fedora/repodata/repomd.xml` as armored detached `repomd.xml.asc`. Create binary detached signatures `arch/assi-local.db.sig` and `arch/assi-local.files.sig`. Each can also be copied to the matching `.tar.gz.sig` name because the compressed copies are byte-identical.
5. Export the release **public** key to `assi-local.asc` in the repository root. Validate the fingerprint independently and verify signatures using the expected trusted key. Run `--verify` for package contents, dependencies, checksums and indexes. This command does not authenticate the publisher. Review the final file list before publishing.

The [APT source](https://manpages.debian.org/trixie/apt/sources.list.5.en.html) under `clients/assi-local.sources` uses a flat repository at `apt/` and a local `/etc/apt/keyrings/assi-local.asc`. APT checks package hashes through signed release metadata. Install the verified public key as `/etc/pki/rpm-gpg/assi-local.asc` on Fedora. The [DNF repository](https://dnf5.readthedocs.io/en/latest/dnf5.conf.5.html) under `clients/assi-local.repo` requires RPM and repository signatures. The [Pacman configuration](https://man.archlinux.org/man/pacman.conf.5.en) under `clients/assi-local.conf` requires trusted signatures for both databases and packages. Clients need the verified public key and appropriate local trust before installation. The local unsigned build alone does not provide a trusted installation source.

## Test

```sh
python3 -I -B test_linux.py -v
bash test_indexes.sh
```

The Python regression tests generate a synthetic project, rebuild twice, compare every output byte, check the installed command from three extracted packages and reject invalid inputs and metadata. The shell integration test targets Fedora 45 with APT, DNF5, Pacman, GnuPG, RPM 6 signing tools and Sequoia `sq` installed or staged as `tools/usr` alongside the scripts. It creates a disposable test certificate under a temporary directory, validates only local file repositories with the generated client settings, and removes the entire fixture. It never uses a publisher's key or installs real packages. No live remote, target distribution image, hosted signing identity or application service is tested.
