#!/bin/bash
# Assembles SnapPDF.app from the files in this repo.
set -euo pipefail
cd "$(dirname "$0")"
C="dist/SnapPDF.app/Contents"
rm -rf dist/SnapPDF.app
mkdir -p "$C/MacOS" "$C/Resources"
cp app/Info.plist "$C/"
cp app/launcher "$C/MacOS/SnapPDF"
chmod +x "$C/MacOS/SnapPDF"
cp app/SnapPDF.icns snappdf.py "$C/Resources/"
cp -R assets "$C/Resources/assets"
echo "Built dist/SnapPDF.app"
