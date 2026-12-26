#!/bin/bash
# Construit construction/Greffier-Installation.exe sous Linux. Demande : makensis (paquet nsis), curl, python3 avec pip.
set -euo pipefail
cd "$(dirname "$0")"
VERSION="${1:-$(python3 -c 'import json; print(json.load(open("version.json"))["version"])')}"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Version attendue : 2.2.0"; exit 1; }
RACINE="$PWD"; mkdir -p construction/modeles

# 1. Python pour Windows et ses composants
if [ ! -f construction/python/pret ]; then
  DATE=20261215; PY=3.13.18; F="cpython-$PY+$DATE-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
  U="https://github.com/astral-sh/python-build-standalone/releases/download/$DATE"
  curl -fsSL -o construction/python.tar.gz "$U/${F/+/%2B}"
  curl -fsSL "$U/SHA256SUMS" | grep -F "$F" | awk '{print $1"  construction/python.tar.gz"}' | sha256sum -c -
  tar xzf construction/python.tar.gz -C construction
  S=construction/python/Lib/site-packages
  python3 -m pip install -q --only-binary=:all: --platform win_amd64 --python-version 3.13 --implementation cp --target "$S" -r requirements.txt
  python3 -m pip install -q --no-deps --only-binary=:all: --platform win_amd64 --python-version 3.13 --target "$S" --upgrade colorama
  ( cd construction/python
    rm -rf Lib/test Lib/idlelib Lib/tkinter Lib/turtledemo Lib/ensurepip Lib/site-packages/pip Lib/site-packages/pip-*.dist-info \
           tcl include libs Scripts Lib/site-packages/bin Lib/site-packages/sherpa_onnx/include Lib/site-packages/numpy/tests
    rm -f DLLs/_tkinter.pyd DLLs/tcl*.dll DLLs/tk*.dll
    find . -name '*.pdb' -delete
    touch pret )
fi

# 2. Modèles de voix, contrôlés
B=https://github.com/k2-fsa/sherpa-onnx/releases/download
cd "$RACINE/construction/modeles"
[ -f "wespeaker_en_voxceleb_CAM++_LM.onnx" ] || curl -fsSL -O "$B/speaker-recongition-models/wespeaker_en_voxceleb_CAM++_LM.onnx"
[ -f wespeaker_en_voxceleb_resnet34_LM.onnx ] || curl -fsSL -O "$B/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx"
[ -d sherpa-onnx-pyannote-segmentation-3-0 ] || {
  curl -fsSL "$B/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2" | tar xj
  rm -rf sherpa-onnx-pyannote-segmentation-3-0/test_wavs; rm -f sherpa-onnx-pyannote-segmentation-3-0/*.int8.onnx; }
cd "$RACINE"
GREFFIER_MODELES="$RACINE/construction/modeles" python3 essais/controle_modeles.py

# 3. Installateur
cd installateur
makensis -V2 -DVERSION="$VERSION" greffier.nsi
ls -la "$RACINE/construction/Greffier-Installation.exe"
