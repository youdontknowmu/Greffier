"""Vérifie que les modèles de voix fournis avec l'installateur sont bien ceux qui ont été contrôlés."""
import re, hashlib, os, sys
from pathlib import Path
texte = (Path(__file__).resolve().parent.parent / "app" / "modeles.py").read_text("utf-8")
connues = set(re.findall(r'"([0-9a-f]{64})"', texte))
for f in sorted(Path(os.environ["GREFFIER_MODELES"]).rglob("*.onnx")):
    if hashlib.sha256(f.read_bytes()).hexdigest() not in connues:
        sys.exit(f"Version inconnue : {f}")
    print("contrôlé :", f.name)
