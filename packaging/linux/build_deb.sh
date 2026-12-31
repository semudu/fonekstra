#!/usr/bin/env bash
# Build double-clickable Ubuntu/Debian/Mint .deb package from PyInstaller dist/Fonekstra
set -euo pipefail

VERSION="${1:-0.1.0}"
ARCH="amd64"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STAGE="${ROOT}/dist/deb_stage/fonekstra_${VERSION}_${ARCH}"
OUT_DIR="${ROOT}/dist/installers"

rm -rf "${STAGE}"
mkdir -p "${STAGE}/DEBIAN" \
         "${STAGE}/opt/fonekstra" \
         "${STAGE}/usr/bin" \
         "${STAGE}/usr/share/applications" \
         "${STAGE}/usr/share/icons/hicolor/256x256/apps" \
         "${OUT_DIR}"

cp -a "${ROOT}/dist/Fonekstra/." "${STAGE}/opt/fonekstra/"
cp "${ROOT}/packaging/icons/fonekstra.png" "${STAGE}/usr/share/icons/hicolor/256x256/apps/fonekstra.png"

cat > "${STAGE}/usr/bin/fonekstra-app" <<'EOF'
#!/bin/sh
exec /opt/fonekstra/Fonekstra "$@"
EOF
chmod 0755 "${STAGE}/usr/bin/fonekstra-app"

cat > "${STAGE}/usr/share/applications/fonekstra.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Version=1.0
Name=Fonekstra
GenericName=Yatırım Fonu Portföy Takipçisi
Comment=Yerel Türk yatırım fonu portföy takipçisi ve MCP sunucusu
Exec=/usr/bin/fonekstra-app
Icon=fonekstra
Terminal=false
Categories=Finance;Office;
EOF

cat > "${STAGE}/DEBIAN/control" <<EOF
Package: fonekstra
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Recommends: tesseract-ocr, tesseract-ocr-tur
Maintainer: Serhat Mutlu Durmaz <serhat.md@gmail.com>
Homepage: https://github.com/semudu/fonekstra
Description: Yerel Türk yatırım fonu portföy takipçisi ve MCP sunucusu
 Fonekstra, TEFAS ve KAP verilerini kullanıcının kendi bilgisayarında saklayan,
 FIFO stopaj, 6'lı kıyaslama, X-Ray ve 70 araçlı yerel MCP sunucusu sunan açık kaynak uygulamadır.
EOF

dpkg-deb --build --root-owner-group "${STAGE}" "${OUT_DIR}/Fonekstra-${VERSION}-Linux-${ARCH}.deb"
echo "Built: ${OUT_DIR}/Fonekstra-${VERSION}-Linux-${ARCH}.deb"
