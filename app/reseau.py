"""Connexions sécurisées. Python ne voit que les certificats déjà présents dans Windows, qui en récupère
certains à la demande : on y ajoute la liste publique de certifi. La vérification reste toujours active."""
import os, shutil, ssl, subprocess, sys, time
from pathlib import Path


def contexte():
    c = ssl.create_default_context()              # magasin de Windows : certificats d'entreprise compris
    try:
        import certifi
        c.load_verify_locations(cafile=certifi.where())
    except Exception as e:
        print("certifi indisponible :", repr(e), flush=True)
    return c


def curl():
    """curl est fourni avec Windows 10 et 11, et utilise le réseau et les certificats de Windows comme Edge."""
    p = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"
    return str(p) if p.exists() else (shutil.which("curl") if sys.platform != "win32" else None)


def par_curl(url, dest, avance):
    """Télécharge ou reprend avec curl. Lève OSError avec le message de curl en cas d'échec."""
    exe = curl()
    if not exe:
        raise OSError("curl est absent")
    options = ["--ssl-revoke-best-effort"] if sys.platform == "win32" else []
    p = subprocess.Popen([exe, "-fsSL", "--connect-timeout", "30", "--speed-limit", "1000", "--speed-time", "60", *options,
                          "-C", "-", "-o", str(dest), url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
    while p.poll() is None:
        time.sleep(0.5)
        if dest.exists():
            avance(dest.stat().st_size)
    if p.returncode:
        raise OSError(p.stderr.read().decode("utf-8", "replace").strip()[:300] or f"curl : code {p.returncode}")
