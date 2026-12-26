"""Lance Greffier sans terminal : dossier de données, journal, serveur local, fenêtre."""
import os, socket, subprocess, sys, threading, time, traceback
from pathlib import Path

ICI = Path(__file__).resolve().parent
DOSSIER = Path(os.environ.get("GREFFIER_DOSSIER") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Greffier")
DOSSIER.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("GREFFIER_DONNEES", str(DOSSIER / "donnees"))
os.environ.setdefault("GREFFIER_MODELES", str(DOSSIER / "modeles"))
journal = DOSSIER / "journal.txt"
if journal.exists() and journal.stat().st_size > 2_000_000:
    journal.unlink()
sys.stdout = sys.stderr = open(journal, "a", encoding="utf-8", buffering=1)   # pas de console : tout va au journal
sys.path.insert(0, str(ICI / "app"))


def message(texte):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, texte, "Greffier", 0x30)


def fenetre(port):
    """Fenêtre d'application (Edge ou Chrome, sans barre d'adresse), sinon navigateur par défaut."""
    url = f"http://127.0.0.1:{port}/"
    if os.environ.get("GREFFIER_SANS_FENETRE"):
        return
    racines = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for suite in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for r in racines:
            if r and (Path(r) / suite).exists():
                subprocess.Popen([str(Path(r) / suite), f"--app={url}", "--window-size=1440,900"])
                return
    import webbrowser
    webbrowser.open(url)


def deja_ouvert(port):
    import urllib.request
    try:
        ouvre = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return b"ecoute_prete" in ouvre.open(f"http://127.0.0.1:{port}/api/installation", timeout=3).read()
    except Exception:
        return False


def libre(port):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def principal():
    port = 8765
    while not libre(port):
        if deja_ouvert(port):
            return fenetre(port)
        port += 1
        if port > 8785:
            return message("Greffier n'a pas trouvé de port libre. Redémarrez le PC, puis réessayez.")
    os.environ["GREFFIER_PORT"] = str(port)
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "démarrage, port", port)
    import uvicorn
    import installation, serveur
    serveur.demarre()
    srv = uvicorn.Server(uvicorn.Config(serveur.app, host="127.0.0.1", port=port, log_level="warning", log_config=None,
                                       timeout_graceful_shutdown=5))

    def arret():
        srv.should_exit = True

        def force():                      # une connexion restée ouverte ne doit pas laisser Greffier tourner sans fenêtre
            print("arrêt forcé")
            installation.arrete_ollama()
            os._exit(0)
        minuterie = threading.Timer(20, force)
        minuterie.daemon = True
        minuterie.start()
    threading.Thread(target=serveur.veille, args=(arret,), daemon=True).start()

    def ouvre():
        for _ in range(100):
            if srv.started:
                return fenetre(port)
            time.sleep(0.1)
    threading.Thread(target=ouvre, daemon=True).start()
    try:
        srv.run()
    finally:
        installation.arrete_ollama()
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "fermeture")


if __name__ == "__main__":
    try:
        principal()
    except Exception:
        traceback.print_exc()
        message(f"Greffier n'a pas pu démarrer. Le détail est dans :\n{journal}")
    os._exit(0)
