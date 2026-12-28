# Community packaging for Assi Local 5.4.18

These are upstream drafts for local builds and review. No distribution maintainer has been designated. No submission, sponsorship or acceptance is implied. The MIT copyright holder is credited in the source license. Each distributor needs a volunteer who agrees to maintain the package and publish the required contact details.

The package installs `/usr/bin/assi-local` and the Python package `assi`. It uses Python 3.11 or newer and prompt-toolkit from 3.0.36 up to, but excluding, 4. The tests run without Ollama or model downloads. Check for file conflicts with any other provider of `assi` or `assi-local` before installing.

## Start with the release asset

Run these commands from `packaging/community` in a clean build environment for each target. Review the build scripts before running them. Use the exact [release asset](https://github.com/lumiaria/assi-local/releases/download/v5.4.18/assi-local-5.4.18.tar.gz). GitHub's automatic source archives have different contents and checksums.

```sh
set -eu
recipes=$PWD
work=$(mktemp -d)
archive=assi-local-5.4.18.tar.gz
cd "$work"
curl --fail --location --output "$archive" \
  "https://github.com/lumiaria/assi-local/releases/download/v5.4.18/$archive"
sha256sum --check "$recipes/SHA256SUMS"
```

An offline build can use a previously obtained copy in `$work`. Always verify its digest against a trusted copy of `SHA256SUMS`. The RPM comments record that same digest. The commands below assume the source and build tools are available. Resolving build dependencies in a clean environment may need network access.

## Arch Linux and AUR

Install `base-devel` and the dependencies declared in `arch/PKGBUILD` in an Arch build environment. Run [makepkg](https://man.archlinux.org/man/makepkg.8.en) as a regular user.

```sh
cd "$work"
mkdir arch
cp "$archive" "$recipes/arch/PKGBUILD" arch/
cd arch
makepkg --verifysource
makepkg --printsrcinfo > actual.SRCINFO
diff -u "$recipes/arch/.SRCINFO" actual.SRCINFO
makepkg --cleanbuild
namcap PKGBUILD ./*.pkg.tar.*
```

Repeat in an [Arch clean chroot](https://wiki.archlinux.org/title/DeveloperWiki:Building_in_a_clean_chroot) before review. Check the official repositories and AUR for an existing package. A volunteer should provide a public maintainer contact, regenerate `.SRCINFO` after edits, and review the [AUR submission guidelines](https://wiki.archlinux.org/title/AUR_submission_guidelines). Only the recipe and its metadata belong in this AUR package's Git tree. AUR publication would be separate from inclusion in the official Arch repositories.

## Fedora

Use the Fedora [pyproject RPM macros](https://packages.fedoraproject.org/pkgs/pyproject-rpm-macros/pyproject-rpm-macros/) and `rpmautospec` macros. The spec generates build requirements and runtime Python distribution dependencies from the project metadata. Use a configured [Mock](https://rpm-software-management.github.io/mock/) build environment. Choose a supported target from `mock --list-chroots` if the example differs from your setup.

```sh
cd "$work"
top=$work/fedora
mkdir -p "$top/SOURCES" "$top/SRPMS"
cp "$archive" "$top/SOURCES/"
rpmbuild -bs --define "_topdir $top" "$recipes/fedora/assi-local.spec"
mock -r fedora-rawhide-x86_64 --rebuild "$top"/SRPMS/*.src.rpm
```

Inspect the resulting binary and source RPMs with `rpmlint`. Check for an existing package or review. A prospective maintainer should follow the [Fedora package review process](https://docs.fedoraproject.org/en-US/package-maintainers/Package_Review_Process/), including sponsorship when required. Provide reviewable spec and source RPM URLs under the volunteer's control.

## openSUSE Tumbleweed

Use the Tumbleweed [Python RPM macros](https://github.com/openSUSE/python-rpm-macros) with the default Python 3 interpreter. Install the spec's build requirements in a disposable Tumbleweed environment.

```sh
cd "$work"
top=$work/opensuse
mkdir -p "$top/SOURCES" "$top/SPECS"
cp "$archive" "$top/SOURCES/"
cp "$recipes/opensuse/assi-local.spec" "$top/SPECS/"
rpmbuild -ba --define "_topdir $top" "$top/SPECS/assi-local.spec"
rpmlint "$top"/SRPMS/*.src.rpm "$top"/RPMS/noarch/*.rpm
```

In a separate [OBS working copy](https://en.opensuse.org/Build_Service_Tutorial), the volunteer should create `assi-local.changes` with `osc vc assi-local.changes` using their own verified contact. Run `osc build` for the configured Tumbleweed repository and architecture. Check the appropriate development project and follow the [Factory contribution process](https://en.opensuse.org/openSUSE:How_to_contribute_to_Factory) before proposing a package.

## Debian

The [control file](https://www.debian.org/doc/debian-policy/ch-controlfields.html) and [changelog](https://manpages.debian.org/trixie/dpkg-dev/deb-changelog.5.en.html) require a responsible maintainer and preparer. A volunteer acting in both roles should export `DEBFULLNAME` and `DEBEMAIL` with their own public details. The helper expands the two `.in` files in a fresh external tree and leaves the distribution as `UNRELEASED`. Review both fields if another person prepares the release.

```sh
cd "$work"
: "${DEBFULLNAME:?Set your public maintainer name}"
: "${DEBEMAIL:?Set your reachable public address}"
cp "$archive" assi-local_5.4.18.orig.tar.gz
tar -xzf "$archive"
cd assi-local-5.4.18
python3 -I -B "$recipes/prepare_debian.py" debian
dpkg-checkbuilddeps
dpkg-buildpackage -us -uc
lintian ../assi-local_5.4.18-1_*.changes
```

Use [pybuild](https://manpages.debian.org/trixie/dh-python/pybuild.1.en.html) and the declared build dependencies. Rebuild the generated `.dsc` in a clean `sbuild` environment and run `autopkgtest` in a disposable testbed. Check [WNPP](https://www.debian.org/devel/wnpp/) before filing an intent to package. Prepare the real release changelog with its distribution and bug reference, review copyrights, and arrange a [sponsor](https://mentors.debian.net/intro-maintainers/) if needed. Keep personal contact data, generated packages, logs and keys outside this upstream directory.

## Before distribution

Install the result in a fresh target system. Run `assi-local --version`, `assi-local --help` and `python3 -I -B -c 'import assi.cli'` outside the source directory. Verify file ownership, dependency resolution, upgrade and removal. Recheck the version, release URL, dependency bounds, hashes, test result and licensing for every new release. These instructions perform local builds only.
