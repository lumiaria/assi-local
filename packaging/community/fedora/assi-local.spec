Name:           assi-local
Version:        5.4.18
Release:        %autorelease
Summary:        Terminal client for local Ollama chat and study drafts

License:        MIT
URL:            https://github.com/lumiaria/assi-local
Source0:        %{url}/releases/download/v%{version}/%{name}-%{version}.tar.gz
# SHA-256: 208b5be1757cb7daecee3d70858f900abeb1d53ce68805ea2c87d9b803f03f04
BuildArch:      noarch
BuildRequires:  python3-devel >= 3.11
BuildRequires:  pyproject-rpm-macros
Requires:       python3 >= 3.11

%description
Assi Local provides a terminal interface for local Ollama models.
It supports interactive conversations and study drafts linked to source
material. The service and models are supplied separately.

%prep
%autosetup -p1

%generate_buildrequires
%pyproject_buildrequires

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files -l assi

%check
%pyproject_check_import

export HOME="$PWD/.test-home"
mkdir -p "$HOME"
PYTHONPATH="%{buildroot}%{python3_sitelib}" %{python3} -B -P -m unittest discover -s tests -p 'test_*.py'
test -x "%{buildroot}%{_bindir}/%{name}"

%files -f %{pyproject_files}
%doc README.md docs
%{_bindir}/%{name}

%changelog
%autochangelog
