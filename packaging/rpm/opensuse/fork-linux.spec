# openSUSE Leap RPM spec for Fork for Linux (unofficial).
# The version comes from the repo-root VERSION file at build time (AGENTS.md §4.7.2):
#   rpmbuild -ba -D "fl_version $(python3 scripts/read-version.py)" fork-linux.spec
# No scriptlets (AGENTS.md §4.9): the package ships code only; all Wine state is per user.

%global fl_version %{?fl_version}%{!?fl_version:0.0.0}
%global app_id io.github.ventura8.ForkLinux
# openSUSE's find-debuginfo collects none of the bridge helper's sources (debugsourcefiles.list
# stays empty and rpmbuild warns), so no empty debugsource package; debuginfo stays.
%undefine _debugsource_packages

Name:           fork-linux
Version:        %{fl_version}
Release:        1%{?dist}
Group:          Development/Tools/Version Control
Summary:        Unofficial Wine wrapper for the Fork git client
License:        MIT
URL:            https://github.com/ventura8/Fork-Linux
Source0:        %{url}/archive/v%{version}/fork-linux-%{version}.tar.gz
ExclusiveArch:  x86_64

BuildRequires:  meson >= 0.61
BuildRequires:  ninja
BuildRequires:  gcc
BuildRequires:  python3 >= 3.10
BuildRequires:  mingw64-cross-gcc
BuildRequires:  mingw64-cross-binutils
BuildRequires:  desktop-file-utils
BuildRequires:  AppStream

# Wine's host libraries are required by soname: the managed Wine runtime (downloaded
# per user at first run) loads them; the wrapper itself links none of them.
Requires:       python3 >= 3.10
Requires:       cabextract
Requires:       (curl or wget)
Requires:       unzip
Requires:       libfreetype.so.6()(64bit)
Requires:       libfontconfig.so.1()(64bit)
Requires:       libgnutls.so.30()(64bit)
Requires:       libX11.so.6()(64bit)
Requires:       libXext.so.6()(64bit)
Requires:       libXrender.so.1()(64bit)
Requires:       libXi.so.6()(64bit)
Requires:       libXrandr.so.2()(64bit)
Requires:       libXcursor.so.1()(64bit)
Requires:       libXcomposite.so.1()(64bit)
Requires:       libXinerama.so.1()(64bit)
Requires:       libXfixes.so.3()(64bit)
Requires:       libGL.so.1()(64bit)
Recommends:     (zenity or kdialog)
Recommends:     git
Recommends:     xdg-utils
Recommends:     google-noto-sans-fonts
Recommends:     google-noto-sans-cjk-fonts
Recommends:     7zip
Recommends:     libvulkan.so.1()(64bit)
Recommends:     libdbus-1.so.3()(64bit)
Recommends:     libasound.so.2()(64bit)
Recommends:     libpulse.so.0()(64bit)
Recommends:     libxkbcommon.so.0()(64bit)
Recommends:     libwayland-client.so.0()(64bit)
Recommends:     libEGL.so.1()(64bit)
Suggests:       xdotool

%description
Fork for Linux (unofficial) runs the official, unmodified Fork for Windows git
client under Wine, with a menu entry, a fork command for opening repositories,
update snapshots with rollback and a health check.

Fork is proprietary, paid software made by Dan Pristupov and Tanya Pristupova
(https://git-fork.com). The evaluation is free; please buy a license at
https://git-fork.com/buy if you keep using it.

This package is not affiliated with, endorsed by or supported by the Fork
developers. It contains only the wrapper: at first run it downloads a pinned
Wine runtime, Microsoft .NET Framework (under Microsoft's terms) and the
official Fork installer from Fork's own download server into the user's home
directory. It never redistributes, patches or reverse-engineers Fork, never
uses the wine package of the system and never touches ~/.wine. Report wrapper
problems at https://github.com/ventura8/Fork-Linux/issues.

%prep
%autosetup -n fork-linux-%{version}

%build
# %%check runs meson test: the bridge's native C unit tests and the data checks
# (generated files current, desktop-file-validate, appstreamcli).
%meson -Dbridge=enabled -Dflavor=rpm -Dpython=/usr/bin/python3 -Dfork_alias=true
%meson_build

%install
%meson_install

%check
%meson_test
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app_id}.desktop
appstreamcli validate --no-net %{buildroot}%{_datadir}/metainfo/%{app_id}.metainfo.xml

%files
%license LICENSE
%doc README.md
%{_bindir}/fork-linux
%{_bindir}/fork
%{_datadir}/fork-linux/
%{_prefix}/lib/fork-linux/
%{_datadir}/applications/%{app_id}.desktop
%{_datadir}/metainfo/%{app_id}.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/%{app_id}.svg
%{_datadir}/icons/hicolor/symbolic/apps/%{app_id}-symbolic.svg
%{_mandir}/man1/fork-linux.1*
%{_mandir}/man1/fork.1*
%{_datadir}/bash-completion/completions/fork-linux
%{_datadir}/bash-completion/completions/fork
%{_datadir}/zsh/site-functions/_fork-linux
%{_datadir}/fish/vendor_completions.d/fork-linux.fish
%{_datadir}/fish/vendor_completions.d/fork.fish

%changelog
* Mon Dec 21 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.1.1-1
- Default-on Better Stack reporting with a persistent opt-out and privacy disclosure.
- Public client ingestion settings; management credentials are never shipped.
- Not affiliated; buy Fork at https://git-fork.com/buy.

* Mon Dec 21 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.1.0-1
- Opt-in Better Stack wrapper errors and usage analytics, with private data excluded.
- Reporting status and synthetic checks; offline mode and bounded delivery.
- Not affiliated; buy Fork at https://git-fork.com/buy.

* Sun Oct 18 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.0.6-1
- Open in > Open Git Bash opens the Linux terminal in the repository.
- Not affiliated; buy Fork at https://git-fork.com/buy.

* Sat Oct 17 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.0.5-1
- Open in shows each IDE's own icon; crisp interface text with Noto Sans (as FL UI Sans).
- Not affiliated; buy Fork at https://git-fork.com/buy.

* Sat Oct 17 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.0.4-1
- Open in lists every installed IDE Fork supports (stubs at Fork's probe paths; snaps, Flatpak, Toolbox).
- Not affiliated; buy Fork at https://git-fork.com/buy.

* Wed Oct 14 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.0.3-1
- Open in host IDEs on PATH; repo fix for core.filemode / Stage All under Wine.
- Not affiliated; buy Fork at https://git-fork.com/buy.

* Wed Oct 14 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.0.2-1
- Fix system file dialogs (HKLM fl-filedlg.dll; hand-off daemon pick-*).
- Not affiliated; buy Fork at https://git-fork.com/buy.

* Tue Oct 13 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.0.1-1
- System file dialogs (zenity/kdialog) for Fork Open/Save by default.
- Not affiliated; buy Fork at https://git-fork.com/buy.

* Fri Oct 09 2026 Sergiu Alexandrescu <alexandrescu.sergiu@gmail.com> - 1.0.0-1
- First public release
