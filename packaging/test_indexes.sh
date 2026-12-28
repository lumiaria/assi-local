#!/usr/bin/env bash
# Local-only integration test for Fedora's cross-packaging tools.
# Only synthetic source and a fresh, disposable fixture certificate are used.
set -euo pipefail
umask 077
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
toolroot="${ASSI_TEST_TOOLROOT:-$here/tools/usr}"
if [[ ! -x "$toolroot/bin/apt-get" ]]; then toolroot=/usr; fi
export PATH="$toolroot/bin:/usr/bin:/bin" LD_LIBRARY_PATH="$toolroot/lib64"
export MAKEPKG_LIBRARY="$toolroot/share/makepkg"
work=$(mktemp -d "$here/.index-test.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
export HOME="$work" GNUPGHOME="$work/keys" TMPDIR="$work/tmp" LC_ALL=C
export XDG_CONFIG_HOME="$work/config" XDG_CACHE_HOME="$work/cache" XDG_DATA_HOME="$work/data"
export XDG_STATE_HOME="$work/state" XDG_RUNTIME_DIR="$work/run"
mkdir keys tmp config cache data state run rpmdb
repo="$work/repo"
python3 -I -B "$here/test_linux.py" --fixture "$work/source"
build() { python3 -I -B "$here/build_linux.py" "$work/source" "$repo" "$@"; }
build

# The key is never loaded into the system keyring or a signing agent.
sq --home none key generate --profile rfc4880 --cipher-suite rsa3k --without-password \
  --name "Isolated Fixture" --own-key --expiration 1d --cannot-encrypt --cannot-authenticate \
  --output "$work/key.pgp" --rev-cert "$work/rev.pgp" 2>key.log
pub="$repo/assi-local.asc"
sq --home none keyring filter --experimental --to-cert --output "$pub" "$work/key.pgp"
grep -q 'BEGIN PGP PUBLIC KEY BLOCK' "$pub"
gpg --quiet --batch --no-autostart --dearmor <"$pub" >keys/pubring.gpg
fp=$(gpg --batch --no-autostart --with-colons --list-keys 2>list.log |
  awk -F: '$1=="fpr" && !found {print $10; found=1}')
[[ $fp =~ ^[[:xdigit:]]{40}$ ]]
printf '%s:6:\n' "$fp" | gpg --quiet --batch --no-autostart --import-ownertrust
rpmkeys --dbpath "$work/rpmdb" --import "$pub"
rpmsign --dbpath "$work/rpmdb" --key-id "$fp" \
  --define "_openpgp_sign sq" --define "__sq $(command -v sq)" --define "_sq_path none" \
  --define "_sq_sign_cmd_extra_args --keyring $work/key.pgp --signer-file $work/key.pgp" \
  --addsign "$repo"/fedora/*.rpm
rpmkeys --dbpath "$work/rpmdb" --checksig "$repo"/fedora/*.rpm
sign_fixture() { sq --home none sign --signer-file "$work/key.pgp" "$@"; }
for file in "$repo"/arch/*.zst "$repo"/apt/*.deb; do
  sign_fixture --binary --signature-file "$file.sig" "$file"
done
build --reindex
sign_fixture --cleartext --output "$repo/apt/InRelease" "$repo/apt/Release"
sign_fixture --signature-file "$repo/apt/Release.gpg" "$repo/apt/Release"
sign_fixture --signature-file "$repo/fedora/repodata/repomd.xml.asc" "$repo/fedora/repodata/repomd.xml"
for file in "$repo"/arch/assi-local.{db,files}; do
  sign_fixture --binary --signature-file "$file.sig" "$file"
  cp "$file.sig" "$file.tar.gz.sig"
done
rm -- "$work/key.pgp" "$work/rev.pgp"
build --verify
for file in "$repo"/arch/*.zst "$repo"/arch/assi-local.{db,files} "$repo"/apt/*.deb; do
  gpgv --keyring "$GNUPGHOME/pubring.gpg" "$file.sig" "$file" 2>>checks.log
done
gpgv --keyring "$GNUPGHOME/pubring.gpg" "$repo/apt/Release.gpg" "$repo/apt/Release" 2>>checks.log

# APT sees only our file: source and an empty package status file.
aptroot="$work/apt"
mkdir -p apt/{etc,preferences.d,lists/partial,cache}
touch apt/status
export APT_CONFIG="$aptroot/apt.conf"
cat >"$APT_CONFIG" <<EOF
Dir "$aptroot";
Dir::Etc "$aptroot/etc";
Dir::Etc::parts "$aptroot/etc";
Dir::Etc::sourcelist "$aptroot/test.sources";
Dir::Etc::sourceparts "$aptroot/etc";
Dir::Etc::preferencesparts "$aptroot/preferences.d";
Dir::State "$aptroot";
Dir::State::status "$aptroot/status";
Dir::State::lists "$aptroot/lists";
Dir::Cache "$aptroot/cache";
Dir::Bin::methods "$toolroot/libexec/apt/methods";
Dir::Bin::dpkg "$toolroot/bin/dpkg";
Dir::dpkg::cputable "$toolroot/share/dpkg/cputable";
Dir::dpkg::tupletable "$toolroot/share/dpkg/tupletable";
APT::Architecture "amd64";
EOF
sed -e "s|^URIs: .*|URIs: file:$repo/apt/|" -e "s|^Signed-By: .*|Signed-By: $pub|" \
  "$repo/clients/assi-local.sources" >apt/test.sources
apt-get update >apt.log
apt-cache policy assi-local | grep -F 'Candidate: 5.4.18-1'
apt-get --print-uris download assi-local | grep -F "file:$repo/apt/assi-local_5.4.18-1_all.deb" >apt.uri
echo "APT verified InRelease, package candidate and download URI."

dir="$work/dnf"
mkdir -p dnf/{root,repos,log,persist,cache}
sed -e "s|^baseurl=.*|baseurl=file://$repo/fedora/|" -e "s|^gpgkey=.*|gpgkey=file://$pub|" \
  "$repo/clients/assi-local.repo" >dnf/repos/assi-local.repo
dnf5 --no-plugins --installroot="$dir/root" --releasever=45 \
  --setopt=reposdir="$dir/repos" --setopt=logdir="$dir/log" --setopt=persistdir="$dir/persist" \
  --setopt=cachedir="$dir/cache" --setopt=system_cachedir="$dir/cache" \
  --repo=assi-local --assumeyes --refresh repoquery --available \
  --queryformat "%{name} %{version} %{location}\n" assi-local >dnf.out 2>dnf.log
grep -Fq "assi-local 5.4.18 file://$repo/fedora/assi-local-5.4.18-1.noarch.rpm" dnf.out
echo "DNF verified signed repository and RPM location."

pac="$work/pacman"
mkdir -p pacman/{root,cache,db/local,db/sync}
cp "$repo"/arch/assi-local.{db,db.sig,files,files.sig} pacman/db/sync/
cat >pacman/pacman.conf <<EOF
[options]
RootDir = $pac/root
DBPath = $pac/db
CacheDir = $pac/cache
GPGDir = $GNUPGHOME
LogFile = $pac/pacman.log
Architecture = auto
EOF
sed "s|^Server = .*|Server = file://$repo/arch|" "$repo/clients/assi-local.conf" >>pacman/pacman.conf
pacman --config "$pac/pacman.conf" -Si assi-local >pacman.info
grep -Eq '^Validated By +: .*Signature' pacman.info
pacman --config "$pac/pacman.conf" -Fl assi-local | grep -Fx 'assi-local usr/bin/assi-local'
echo "Pacman verified both repository databases and the command path."
