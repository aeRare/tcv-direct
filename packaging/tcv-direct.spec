Name: tcv-direct
Version: 0.2.0
Release: 0.33.beta4%{?dist}
Summary: Dedicated Wi-Fi link for local TCV streaming
License: GPL-3.0-only
Source0: %{name}-%{version}.tar.gz
BuildArch: noarch
Requires: python3, python3-dbus, python3-gobject, python3-pyside6, python3-qrcode
Requires: NetworkManager, firewalld, iw, iproute, nftables, dnsmasq, systemd
Requires(post): systemd
Requires(preun): systemd
Requires(postun): systemd

%description
TCV Direct creates a temporary Wi-Fi access point for local streaming. It
includes a Qt desktop, CLI and a narrowly scoped local D-Bus service.

%prep
%setup -q

%build

%install
install -d %{buildroot}/usr/libexec/tcv-direct/tcv_direct %{buildroot}/usr/bin
install -m644 tcv_direct/*.py %{buildroot}/usr/libexec/tcv-direct/tcv_direct/
install -d %{buildroot}/usr/libexec/tcv-direct/tcv_direct/locales
install -m644 tcv_direct/locales/*.json %{buildroot}/usr/libexec/tcv-direct/tcv_direct/locales/
install -m644 packaging/entry.py %{buildroot}/usr/libexec/tcv-direct/
for pair in tcv-direct:cli tcv-direct-desktop:desktop tcv-direct-enroll:enroll; do
    printf '#!/bin/sh\nexec /usr/bin/python3 -I /usr/libexec/tcv-direct/entry.py %%s "$@"\n' "${pair#*:}" >"%{buildroot}/usr/bin/${pair%:*}"
    chmod 755 "%{buildroot}/usr/bin/${pair%:*}"
done
install -D -m644 packaging/tcv-direct.service %{buildroot}/usr/lib/systemd/system/tcv-direct.service
install -D -m644 packaging/org.tcv.Direct1.service %{buildroot}/usr/share/dbus-1/system-services/org.tcv.Direct1.service
install -D -m644 packaging/org.tcv.Direct1.conf %{buildroot}/usr/share/dbus-1/system.d/org.tcv.Direct1.conf
install -D -m644 packaging/org.tcv.Direct1.desktop %{buildroot}/usr/share/applications/org.tcv.Direct1.desktop
install -D -m644 packaging/org.tcv.Direct1.svg %{buildroot}/usr/share/icons/hicolor/scalable/apps/org.tcv.Direct1.svg

%pre
if [ -e /run/tcv-direct/session.json ]; then
    printf 'Stop the TCV Direct session first.\n' >&2
    exit 1
fi

%post
/usr/bin/systemctl daemon-reload >/dev/null 2>&1 || :
/usr/bin/systemctl try-restart tcv-direct.service >/dev/null 2>&1 || :

%preun
if [ "$1" -eq 0 ]; then
    if [ -e /run/tcv-direct/session.json ]; then
        printf 'Stop the TCV Direct session first.\n' >&2
        exit 1
    fi
    /usr/bin/systemctl stop tcv-direct.service >/dev/null 2>&1 || :
fi

%postun
/usr/bin/systemctl daemon-reload >/dev/null 2>&1 || :

%files
%license LICENSE NOTICE
%doc README.md INSTALL.md docs
/usr/bin/tcv-direct
/usr/bin/tcv-direct-desktop
/usr/bin/tcv-direct-enroll
/usr/libexec/tcv-direct
/usr/lib/systemd/system/tcv-direct.service
/usr/share/dbus-1/system-services/org.tcv.Direct1.service
/usr/share/dbus-1/system.d/org.tcv.Direct1.conf
/usr/share/applications/org.tcv.Direct1.desktop
/usr/share/icons/hicolor/scalable/apps/org.tcv.Direct1.svg
