#!/bin/bash
set -e

# ====================== Settings ======================
APP_NAME="Ziro.ai"
VERSION="2.1.0"
ARCH="x64"

RELEASE_DIR="Releases"
OUTPUT_NAME="${APP_NAME}-${VERSION}-${ARCH}.AppImage"
OUTPUT_PATH="${RELEASE_DIR}/${OUTPUT_NAME}"

# ====================== Colors ======================
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${GREEN}==> Start building AppImage for ${APP_NAME} ${VERSION}${NC}"

# ====================== 1. Build with PyInstaller ======================
echo -e "${YELLOW}[1/4] Building with PyInstaller...${NC}"
pyinstaller --clean --noconfirm Ziro.spec

if [ ! -d "dist/${APP_NAME}" ]; then
    echo "Error: Folder dist/${APP_NAME} was not created!"
    exit 1
fi

# ====================== 2. Build AppDir structure ======================
echo -e "${YELLOW}[2/4] Building AppDir structure...${NC}"
rm -rf AppDir
mkdir -p AppDir/usr/bin
mkdir -p AppDir/usr/share/applications
mkdir -p AppDir/usr/share/icons/hicolor/256x256/apps

# Copy all PyInstaller output
cp -r dist/${APP_NAME}/* AppDir/usr/bin/

# Icon
cp src/assets/icons/Ziro.png AppDir/usr/share/icons/hicolor/256x256/apps/ziro.png

# Desktop file
cat > AppDir/usr/share/applications/ziro.desktop << EOF
[Desktop Entry]
Type=Application
Name=Ziro.ai
Comment=AI Subtitle Generator
Exec=Ziro.ai
Icon=ziro
Categories=AudioVideo;Video;
Terminal=false
EOF

# ====================== 3. Download linuxdeploy (if necessary) ======================
echo -e "${YELLOW}[3/4] Preparing linuxdeploy...${NC}"

if [ ! -f "linuxdeploy-x86_64.AppImage" ]; then
    echo "Downloading linuxdeploy..."
    wget -q --show-progress https://github.com/linuxdeploy/linuxdeploy/releases/download/continuous/linuxdeploy-x86_64.AppImage
    chmod +x linuxdeploy-x86_64.AppImage
fi

# ====================== 4. Build AppImage ======================
echo -e "${YELLOW}[4/4] Building final AppImage...${NC}"

mkdir -p "$RELEASE_DIR"

export LDAI_OUTPUT="${OUTPUT_PATH}"

./linuxdeploy-x86_64.AppImage \
  --appdir AppDir \
  --executable AppDir/usr/bin/Ziro.ai \
  --desktop-file AppDir/usr/share/applications/ziro.desktop \
  --icon-file AppDir/usr/share/icons/hicolor/256x256/apps/ziro.png \
  --output appimage

if [[ ! -s "$OUTPUT_PATH" ]]; then
    echo "Error: AppImage was not generated successfully!"
    exit 1
fi

# ====================== End =====================
echo ""
echo -e "${GREEN}Build completed successfully!${NC}"
echo -e "Final file: ${GREEN}${OUTPUT_NAME}${NC}"
echo ""
ls -lh ${OUTPUT_PATH}
