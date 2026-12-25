#!/bin/bash
# Construit construction/Greffier-Installation.exe sous Linux. Demande : makensis (paquet nsis), curl, pip.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p construction/modeles
PY=20261215; V=3.13.18
[ -d construction/python ] || {
  curl -fL "https://github.com/astral-sh/python-build-standalone/releases/download/$PY/cpython-$V%2B$PY-x86_64-pc-windows-msvc-install_only_stripped.tar.gz" | tar xz -C construction
  S=construction/python/Lib/site-packages
  python3 -m pip install --only-binary=:all: --platform win_amd64 --python-version 3.13 --implementation cp --target "$S" -r requirements.txt
  python3 -m pip install --no-deps --target "$S" colorama
}
M=https://github.com/youdontknowmu/Greffier/releases/download/modeles-1
cd construction/modeles
[ -d sherpa-onnx-pyannote-segmentation-3-0 ] || curl -fL "$M/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2" | tar xj
[ -f "wespeaker_en_voxceleb_CAM++_LM.onnx" ] || curl -fL -o "wespeaker_en_voxceleb_CAM++_LM.onnx" "$M/wespeaker_en_voxceleb_CAMplusplus_LM.onnx"
[ -f wespeaker_en_voxceleb_resnet34_LM.onnx ] || curl -fLO "$M/wespeaker_en_voxceleb_resnet34_LM.onnx"
cd ../../installateur
makensis -V2 greffier.nsi
