#!/bin/bash
# Сборка пакета: packaging/build_deb.sh  (нужны gcc, make, pkgconf, libpipewire-0.3-dev, dpkg-dev)
set -e
cd "$(dirname "$0")/.."
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' auralis/__init__.py); A=$(dpkg --print-architecture); R=build/auralis_${V}_$A
make clean; make; rm -rf build; install -d "$R/DEBIAN" "$R/usr/share/auralis/auralis"
i() { install -Dm"$1" "$2" "$R/$3"; }
install -m644 auralis/*.py auralis/style.css "$R/usr/share/auralis/auralis/"
install -d "$R/usr/share/auralis/auralis/lang"; install -m644 auralis/lang/*.txt "$R/usr/share/auralis/auralis/lang/"
cp -r data/icons "$R/usr/share/auralis/"; i 644 data/headphones.tsv.gz usr/share/auralis/headphones.tsv.gz
i 644 engine/libauralis.so usr/lib/auralis/libauralis.so; strip --strip-unneeded "$R/usr/lib/auralis/libauralis.so"
install -d "$R/usr/bin" "$R/usr/libexec"
install -m755 packaging/auralis-ctl "$R/usr/bin/auralis-ctl"; sed 's/@MODULE@/app/' packaging/launcher.py > "$R/usr/bin/auralis"; sed 's/@MODULE@/service/' packaging/launcher.py > "$R/usr/libexec/auralis-service"; chmod 755 "$R/usr/bin/auralis" "$R/usr/libexec/auralis-service"
i 644 packaging/auralis.service usr/lib/systemd/user/auralis.service
i 644 packaging/io.github.vanserhii.Auralis.Service.service usr/share/dbus-1/services/io.github.vanserhii.Auralis.Service.service
i 644 packaging/io.github.vanserhii.Auralis.desktop usr/share/applications/io.github.vanserhii.Auralis.desktop
i 644 packaging/io.github.vanserhii.Auralis.metainfo.xml usr/share/metainfo/io.github.vanserhii.Auralis.metainfo.xml
i 644 data/io.github.vanserhii.Auralis.svg usr/share/icons/hicolor/scalable/apps/io.github.vanserhii.Auralis.svg
i 644 data/icons/auralis-symbolic.svg usr/share/icons/hicolor/symbolic/apps/io.github.vanserhii.Auralis-symbolic.svg
for f in extension.js metadata.json stylesheet.css; do i 644 "extension/$f" "usr/share/gnome-shell/extensions/auralis@vanserhii.github.io/$f"; done
i 644 packaging/copyright usr/share/doc/auralis/copyright; gzip -9nc CHANGELOG.md > "$R/usr/share/doc/auralis/CHANGELOG.md.gz"
i 755 packaging/postinst DEBIAN/postinst; i 755 packaging/prerm DEBIAN/prerm
cat > "$R/DEBIAN/control" <<C
Package: auralis
Version: $V
Architecture: $A
Maintainer: VanSerhii <VanSerhii@users.noreply.github.com>
Installed-Size: $(du -sk "$R/usr" | cut -f1)
Depends: python3 (>= 3.12), python3-gi (>= 3.50), gir1.2-gtk-4.0 (>= 4.20), gir1.2-adw-1 (>= 1.8), libpipewire-0.3-0t64 (>= 1.4), libc6 (>= 2.38), pipewire-pulse, wireplumber (>= 0.5), pulseaudio-utils, libpulse0, libglib2.0-bin
Recommends: gnome-shell (>= 50~)
Section: sound
Priority: optional
Homepage: https://github.com/VanSerhii/auralis
Description: system-wide sound enhancement for PipeWire
 3D Surround, virtual 5.1 and 7.1, a 10 and 31-band equalizer, volume boost
 with overload protection, audio effects, a per-app mixer and correction for
 thousands of headphone models. Cleans up the microphone for calls. Includes a GNOME top bar widget.
C
dpkg-deb --root-owner-group --build "$R" build >/dev/null; ls -la build/*.deb
