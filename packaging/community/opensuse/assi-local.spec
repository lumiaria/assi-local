Name:           assi-local
Version:        5.4.18
Release:        0
Summary:        Terminal client for local Ollama chat and study drafts

License:        MIT
URL:            https://github.com/lumiaria/assi-local
Source0:        %{url}/releases/download/v%{version}/%{name}-%{version}.tar.gz
# SHA-256: 208b5be1757cb7daecee3d70858f900abeb1d53ce68805ea2c87d9b803f03f04
BuildArch:      noarch
BuildRequires:  python-rpm-macros
BuildRequires:  python3-devel >= 3.11
BuildRequires:  python3-pip
BuildRequires:  python3-setuptools >= 68
BuildRequires:  python3-wheel
BuildRequires:  python3-prompt_toolkit >= 3.0.36
BuildRequires:  python3-prompt_toolkit < 4
Requires:       python3 >= 3.11
Requires:       python3-prompt_toolkit >= 3.0.36
Requires:       python3-prompt_toolkit < 4

%description
Assi Local provides a terminal interface for local Ollama models.
It supports interactive conversations and study drafts linked to source
material. The service and models are supplied separately.

%prep
%autosetup -p1

%build
%python3_pyproject_wheel

%install
%python3_pyproject_install

%check

export HOME="$PWD/.test-home"
mkdir -p "$HOME"
PYTHONPATH="%{buildroot}%{python3_sitelib}" %{__python3} -B -P -m unittest discover -s tests -p 'test_*.py'
test -x "%{buildroot}%{_bindir}/%{name}"

%files
%license LICENSE
%doc README.md docs
%{_bindir}/%{name}
%{python3_sitelib}/assi/
%{python3_sitelib}/assi_local-%{version}.dist-info/

%changelog
