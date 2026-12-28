# Install Assi Local on Linux

The [package repository](https://github.com/lumiaria/assi-local/tree/packages) is maintained by this project. It provides the same open-source application for APT, DNF and Pacman. Use **one** method suitable for your distribution. The package and executable are both named `assi-local`. Your distribution must provide Python 3.11 or newer and prompt-toolkit 3.0.36 or newer in the 3.x series.

Installing a repository extends trust to its publisher. Review the configuration before making administrator changes. All three methods use signed metadata. Fedora and Arch also check the package signatures. If you prefer an isolated environment, follow the [source installation instructions](../README.md#get-started).

## Verify the signing key

First compare this fingerprint with a copy obtained through a trusted channel. Stop if it differs. Use an empty working directory and a POSIX-compatible shell with `curl`, `gpg` and `awk`. No command below downloads and executes a remote script.

**Assi Local packages**  
`C9950D3C6933CFA1811756ED07C7E3FE07BE53B9`

```sh
base=https://raw.githubusercontent.com/lumiaria/assi-local/packages
expected=C9950D3C6933CFA1811756ED07C7E3FE07BE53B9
curl --fail --show-error --silent --location --proto '=https' \
  "$base/assi-local.asc" -o assi-local.asc
gpg --show-keys --with-fingerprint assi-local.asc
actual=$(gpg --batch --show-keys --with-colons assi-local.asc | \
  awk -F: '$1=="pub"{next_fp=1} $1=="fpr" && next_fp {print $10; next_fp=0}')
test "$actual" = "$expected" && echo 'Fingerprint matches'
```

Continue in the same shell **only if** you see `Fingerprint matches` and trust the key. If a configuration file with the same name already exists, review it and save a copy before installing. The following commands create system configuration files. They use the project key you just checked.

## Debian or Ubuntu with APT

APT uses a [deb822 source with a dedicated Signed-By key](https://manpages.debian.org/trixie/apt/sources.list.5.en.html). Place only this repository in the file.

```sh
sudo install -D -m 0644 assi-local.asc /etc/apt/keyrings/assi-local.asc
cat > assi-local.sources <<EOF
Types: deb
URIs: $base/apt/
Suites: ./
Signed-By: /etc/apt/keyrings/assi-local.asc
EOF
sudo install -m 0644 assi-local.sources /etc/apt/sources.list.d/
sudo apt update
apt-cache policy assi-local
sudo apt install assi-local
```

## Fedora with DNF

DNF uses a local copy of the key for [package and repository checks](https://dnf5.readthedocs.io/en/latest/dnf5.conf.5.html). Check the displayed fingerprint each time DNF asks about importing it.

```sh
sudo install -D -m 0644 assi-local.asc /etc/pki/rpm-gpg/assi-local.asc
cat > assi-local.repo <<EOF
[assi-local]
name=Assi Local
baseurl=$base/fedora/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/assi-local.asc
EOF
sudo install -m 0644 assi-local.repo /etc/yum.repos.d/
sudo dnf --refresh install assi-local
```

## Arch Linux with Pacman

These commands [locally sign the project key](https://man.archlinux.org/man/pacman-key.8.en) in the system Pacman keyring. This is a system-wide trust decision. Inspect the fingerprint first. Pacman will check the repository database and package signatures. This package depends on [python-prompt_toolkit](https://archlinux.org/packages/extra/any/python-prompt_toolkit/).

```sh
sudo pacman-key --add assi-local.asc
sudo pacman-key --finger "$expected"
sudo pacman-key --lsign-key "$expected"
cat > assi-local.conf <<EOF
[assi-local]
SigLevel = Required TrustedOnly
Server = $base/arch
EOF
sudo install -m 0644 assi-local.conf /etc/pacman.d/
```

Add the following line once at the end of [`/etc/pacman.conf`](https://man.archlinux.org/man/pacman.conf.5.en), after your standard repositories.

```ini
Include = /etc/pacman.d/assi-local.conf
```

Run `sudo pacman -Syu assi-local` when you are ready for a full system upgrade.

## Check the installation

Run `assi-local --version` and `assi-local --language`. Open `assi-local` and press **F7**. To verify the key configuration separately, compare your new repository file with the [reference configurations](https://github.com/lumiaria/assi-local/tree/packages/clients).

For chat and card drafting, start your local Ollama service and choose an installed model. The Linux packages do not ship a model, install a background service, register a login item or connect to a personal vault.

## Remove

Use `sudo apt remove assi-local`, `sudo dnf remove assi-local` or `sudo pacman -R assi-local` as appropriate. Remove the repository configuration you added. For Pacman, also remove the Include line. Review any keyring changes and remove the publisher key if no other repository uses it. Interface preferences remain in your personal configuration folder. Exported drafts are unaffected.
