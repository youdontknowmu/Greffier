"""Installe tout depuis la fenêtre de Greffier : modèles d'écoute, puis Ollama et son modèle de rédaction."""
import json, os, re, shutil, subprocess, sys, threading, time
from pathlib import Path
import urllib.request
import httpx
import base, modeles

WINDOWS = sys.platform == "win32"
OLLAMA_VERSION = "v0.40.25"
OLLAMA_URL = f"https://github.com/ollama/ollama/releases/download/{OLLAMA_VERSION}/OllamaSetup.exe"
OLLAMA_SHA = "60604424688d1f4faf091db6fc83b7c995124f2f5880ef49385108cd8fad2489"
OLLAMA_TAILLE = 2108669680
GROS, MOYEN = "gemma4:12b", "gemma4:e4b"
TAILLES = {GROS: 7_700_000_000, MOYEN: 9_600_000_000}

etats = {"ecoute": {"actif": False, "fait": 0, "total": 0, "texte": "", "erreur": ""},
         "redaction": {"actif": False, "fait": 0, "total": 0, "texte": "", "erreur": ""},
         "precis": {"actif": False, "fait": 0, "total": 0, "texte": "", "erreur": ""},
         "dossier": {"actif": False, "fait": 0, "total": 0, "texte": "", "erreur": "", "bilan": []}}
_serveur = None            # serveur Ollama lancé par Greffier, à fermer avec lui
_verrou = threading.Lock()


# ---------- ce que le PC sait faire ----------
def materiel():
    """Mémoire vive et mémoire de la carte graphique, en Go."""
    ram = vram = 0.0
    carte = ""
    if WINDOWS:
        import ctypes, winreg
        class Etat(ctypes.Structure):
            _fields_ = [("n", ctypes.c_ulong), ("charge", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]
        e = Etat()
        e.n = ctypes.sizeof(e)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e)):
            ram = e.v0 / 2 ** 30
        cle = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for i in range(12):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{cle}\\{i:04d}") as k:
                    q = winreg.QueryValueEx(k, "HardwareInformation.qwMemorySize")[0]
                    if isinstance(q, bytes):
                        q = int.from_bytes(q, "little")
                    if q / 2 ** 30 > vram:
                        vram, carte = q / 2 ** 30, str(winreg.QueryValueEx(k, "DriverDesc")[0])
            except OSError:
                pass
    else:
        ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    return ram, vram, carte


def conseil():
    ram, vram, carte = materiel()
    if vram >= 9.5:
        modele, avis, texte = GROS, "oui", f"Ce PC est adapté : sa carte graphique ({carte}) rédigera sans attente excessive."
    elif vram >= 5.5 or ram >= 30:
        modele, avis, texte = MOYEN, "lent", "Ce PC peut le faire, mais un compte rendu prendra du temps, et un modèle plus petit sera utilisé."
    elif ram >= 15:
        modele, avis, texte = MOYEN, "lent", "Ce PC peut le faire, mais très lentement : prévoyez de le laisser travailler seul. Claude sera plus rapide et plus précis."
    else:
        modele, avis, texte = MOYEN, "non", "Ce PC n'est pas assez puissant. Choisissez plutôt Claude."
    a_telecharger = TAILLES[modele] + (0 if programme() or repond() else OLLAMA_TAILLE)
    libre = shutil.disk_usage(modeles.DOSSIER if modeles.DOSSIER.exists() else base.DONNEES).free
    return {"modele": modele, "avis": avis, "texte": texte, "go": round(a_telecharger / 1e9), "libre": round(libre / 1e9)}


# ---------- Ollama ----------
def _url():
    return base.reglages()["ollama_url"].rstrip("/")


def programme():
    for p in (Path(os.environ.get("LOCALAPPDATA", "/inexistant")) / "Programs" / "Ollama" / "ollama.exe",
              Path(os.environ.get("ProgramFiles", "/inexistant")) / "Ollama" / "ollama.exe"):
        if p.exists():
            return str(p)
    return shutil.which("ollama")


def repond(delai=1.5):
    try:
        return httpx.get(_url() + "/api/version", timeout=delai, trust_env=False).status_code == 200
    except Exception:
        return False


def modeles_ollama():
    try:
        d = httpx.get(_url() + "/api/tags", timeout=3, trust_env=False).json()
        return sorted(m["name"] for m in d.get("models", []))
    except Exception:
        return []


def demarre_ollama(attente=40):
    """Démarre Ollama sans fenêtre s'il est installé et qu'il dort. Renvoie True s'il répond."""
    global _serveur
    with _verrou:
        if repond():
            return True
        exe = programme()
        if not exe:
            return False
        env = dict(os.environ)
        for k, v in urllib.request.getproxies().items():      # Ollama ne lit pas le proxy de Windows
            if k in ("http", "https"):
                env.setdefault(k.upper() + "_PROXY", v if "://" in v else "http://" + v)
        env["NO_PROXY"] = ",".join(filter(None, [env.get("NO_PROXY"), "127.0.0.1", "localhost"]))
        _serveur = subprocess.Popen([exe, "serve"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
        for _ in range(attente):
            if repond():
                return True
            time.sleep(1)
        return False


def arrete_ollama():
    if _serveur and _serveur.poll() is None:
        if WINDOWS:                              # ferme aussi le processus qui porte le modèle
            subprocess.run(["taskkill", "/PID", str(_serveur.pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            _serveur.terminate()


# ---------- tâches ----------
def _suivi(e):
    def f(fait, total, texte):
        e.update(fait=int(fait), total=int(total), texte=texte)
    return f


def installe_ecoute():
    modeles.installe(_suivi(etats["ecoute"]))


def installe_precis():
    if shutil.disk_usage(base.DONNEES).free < 7e9:
        raise RuntimeError("Il faut environ 7 Go libres sur le disque pendant l'installation.")
    modeles.installe(_suivi(etats["precis"]), [modeles.PAQUET_PRECIS])
    base.enregistre_reglages({"moteur": "precis"})


def installe_moteur(setup):
    """Installe Ollama à partir de son programme d'installation, sans rien demander."""
    if modeles.sha256(setup) != OLLAMA_SHA:
        raise RuntimeError(f"OllamaSetup.exe n'est pas la version attendue ({OLLAMA_VERSION}) ou il est abîmé. Reprenez-le avec le lien indiqué.")
    etats["redaction"]["texte"] = "Installation du moteur de rédaction"
    r = subprocess.run([str(setup), "/SP-", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=1800)
    if r.returncode or not programme():
        raise RuntimeError(f"Le moteur de rédaction n'a pas pu s'installer (code {r.returncode}). Un antivirus ou une règle de l'entreprise l'a peut-être bloqué.")


def installe_redaction(modele):
    e = etats["redaction"]
    besoin_ollama = not (repond() or programme())
    total = TAILLES.get(modele, 8_000_000_000) + (OLLAMA_TAILLE if besoin_ollama else 0)
    base.DONNEES.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(base.DONNEES).free < total * 1.35 + 2e9:
        raise RuntimeError(f"Il faut environ {round((total * 1.35 + 2e9) / 1e9)} Go libres sur le disque.")
    fait = 0
    if besoin_ollama:
        if not WINDOWS:
            raise RuntimeError("L'installation automatique d'Ollama n'existe que sous Windows.")
        setup = modeles.DOSSIER / "OllamaSetup.exe"
        modeles.telecharge(OLLAMA_URL, setup, OLLAMA_TAILLE, lambda n: e.update(fait=n, total=total, texte="Téléchargement du moteur de rédaction"))
        e["texte"] = "Vérification du moteur de rédaction"
        try:
            installe_moteur(setup)
        except RuntimeError:
            if modeles.sha256(setup) != OLLAMA_SHA:
                setup.unlink()
            raise
        setup.unlink(missing_ok=True)
        fait = OLLAMA_TAILLE
    if not demarre_ollama():
        raise RuntimeError("Le moteur de rédaction est installé mais ne démarre pas. Redémarrez le PC, puis réessayez.")
    morceaux, essais = {}, 0
    while True:                                   # Ollama reprend lui-même un téléchargement interrompu
        try:
            with httpx.stream("POST", _url() + "/api/pull", json={"model": modele, "stream": True},
                              timeout=httpx.Timeout(30, read=600), trust_env=False) as r:
                fini = False
                for l in r.iter_lines():
                    if not l.strip():
                        continue
                    d = json.loads(l)
                    if d.get("error"):
                        raise OSError(d["error"])
                    if d.get("digest") and d.get("total"):
                        morceaux[d["digest"]] = (d.get("completed", 0), d["total"])
                        essais = 0
                    recu, attendu = (sum(m[i] for m in morceaux.values()) for i in (0, 1))
                    e.update(fait=fait + recu, total=fait + max(attendu, TAILLES.get(modele, 0)),
                             texte="Téléchargement de l'IA de rédaction" if d.get("digest") else "Vérification")
                    fini = d.get("status") == "success"
            if fini:
                break
            raise OSError("arrêt inattendu")
        except (httpx.HTTPError, OSError) as x:
            essais += 1
            if essais > 5:
                raise RuntimeError(f"Le téléchargement s'est arrêté ({x}). Réessayez : il reprendra où il en était.")
            time.sleep(3 * essais)
            demarre_ollama()
    base.enregistre_reglages({"redacteur": "ollama", "ollama_modele": modele, "choix_fait": "1"})


# ---------- sans internet ----------
def depot_ollama():
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")


def liens():
    """Ce qu'il faut télécharger à la main si le réseau bloque Greffier."""
    l = [{"nom": n, "url": modeles.adresses(u)[0], "taille": t, "present": f.exists()} for n, (u, f, _, t) in
         zip(("Découpage des voix", "Reconnaissance des timbres", "Détection des tours de parole", "Transcription"), modeles.PAQUETS)]
    return {"ecoute": l, "precis": {"nom": "Transcription précise (facultative)", "url": modeles.adresses(modeles.PAQUET_PRECIS[0])[0], "taille": modeles.PAQUET_PRECIS[3], "present": modeles.precis_present()},
            "ollama": {"nom": "Moteur de rédaction (facultatif)", "url": OLLAMA_URL, "taille": OLLAMA_TAILLE, "present": bool(programme())},
            "dossier": str(Path.home() / "Downloads")}


def _dossier(texte):
    d = Path(os.path.expandvars(texte.strip().strip('"'))).expanduser()
    if not texte.strip() or not d.is_dir():
        raise RuntimeError("Ce dossier est introuvable. Vérifiez le chemin, par exemple D:\\Kit Greffier ou \\\\serveur\\partage\\Greffier.")
    return d


def _fichiers(racine, profondeur=4):
    base_n = len(racine.parts)
    for d, sous, noms in os.walk(racine):
        if len(Path(d).parts) - base_n >= profondeur:
            sous.clear()
        for n in noms:
            yield Path(d) / n


def _copie(src, dst, avance):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".copie")
    with open(src, "rb") as a, open(tmp, "wb") as b:
        while m := a.read(1 << 22):
            b.write(m)
            avance(len(m))
    tmp.replace(dst)


def _copie_modele(source, cible, texte):
    """Copie un dossier de modèle avec progression. Il n'apparaît qu'une fois complet."""
    e, prov = etats["dossier"], modeles.DOSSIER / "copie"
    shutil.rmtree(prov, ignore_errors=True)
    fichiers = [f for f in source.iterdir() if f.is_file()]      # les sous-dossiers ne contiennent que des exemples
    total, fait = sum(f.stat().st_size for f in fichiers), [0]

    def avance(n):
        fait[0] += n
        e.update(fait=fait[0], total=total, texte=texte)
    for f in fichiers:
        _copie(f, prov / f.name, avance)
    shutil.rmtree(cible, ignore_errors=True)
    prov.replace(cible)
    e.update(fait=0, total=0)


def _manifestes(depot):
    """{nom du modèle: ([fichiers manifestes], [fichiers de données])} d'un dépôt Ollama.
    Ollama range ses manifestes dans « manifests-v2/ollama.com » (versions récentes) ou « manifests/registry.ollama.ai »."""
    sortie = {}
    for genre in ("manifests-v2", "manifests"):
        for m in (depot / genre).glob("*/library/*/*"):
            try:
                empreintes = set(re.findall(r'"digest"\s*:\s*"(sha256:[0-9a-f]{64})"', m.read_text("utf-8")))
            except (OSError, UnicodeDecodeError):
                continue
            blobs = [depot / "blobs" / d.replace(":", "-") for d in sorted(empreintes)]
            if blobs and all(b.exists() for b in blobs):
                l = sortie.setdefault(f"{m.parent.name}:{m.name}", ([], []))
                l[0].append(m)
                l[1].extend(b for b in blobs if b not in l[1])
    return sortie


def installe_dossier(texte):
    """Installe tout ce qui est reconnu dans un dossier : téléchargements faits à la main, ou kit hors ligne."""
    e, racine, bilan = etats["dossier"], _dossier(texte), []
    e.update(texte="Recherche des fichiers", bilan=[])
    vus = list(_fichiers(racine))
    # 1. écoute
    if not modeles.presents():
        for url, temoin, sha, taille in modeles.PAQUETS:
            if temoin.exists():
                continue
            nom = url.rsplit("/", 1)[1]
            deja = next((f for f in vus if modeles.sans_plus(f.name) == modeles.sans_plus(temoin.name) and (temoin.parent == modeles.DOSSIER or f.parent.name == temoin.parent.name)), None)
            archive = next((f for f in vus if f.name.startswith(temoin.parent.name) and f.name.endswith(".bz2")), None) if temoin.parent != modeles.DOSSIER else None
            if deja:
                e["texte"] = "Copie des fichiers d'écoute"
                if not modeles.valide(deja, sha):
                    raise RuntimeError(f"Le fichier {deja.name} est abîmé. Copiez-le à nouveau.")
                if temoin.parent == modeles.DOSSIER:
                    _copie(deja, temoin, lambda n: None)
                else:
                    _copie_modele(deja.parent, temoin.parent, "Copie des fichiers d'écoute")
            elif archive:
                e["texte"] = "Copie des fichiers d'écoute"
                tmp = modeles.DOSSIER / (nom + ".local")
                _copie(archive, tmp, lambda n: None)
                e["texte"] = "Installation de l'écoute"
                try:
                    modeles.deballe(tmp, url, temoin, sha)
                except ValueError:
                    raise RuntimeError(f"{archive.name} est incomplet, ou n'est pas une version contrôlée avec Greffier. Téléchargez-le à nouveau.")
        manque = [p[0].rsplit("/", 1)[1] for p in modeles.PAQUETS if not p[1].exists()]
        bilan.append(f"Écoute incomplète. Il manque : {', '.join(manque)}" if manque else "Écoute installée.")
    if not modeles.precis_present():
        url, temoin, sha, _ = modeles.PAQUET_PRECIS
        deja = next((f for f in vus if f.name == temoin.name and f.parent.name == temoin.parent.name), None)
        archive = next((f for f in vus if f.name.startswith(temoin.parent.name) and f.name.endswith(".bz2")), None)
        if deja or archive:
            e["texte"] = "Installation de la transcription précise, quelques minutes"
            if deja:
                _copie_modele(deja.parent, temoin.parent, "Copie de la transcription précise")
            else:
                tmp = modeles.DOSSIER / "precis.local"
                _copie(archive, tmp, lambda n: None)
                try:
                    modeles.deballe(tmp, url, temoin, sha)
                except ValueError:
                    raise RuntimeError(f"{archive.name} est incomplet. Téléchargez-le à nouveau.")
            base.enregistre_reglages({"moteur": "precis"})
            bilan.append("Transcription précise installée.")
    # 2. moteur de rédaction
    setup = next((f for f in vus if f.name.lower().startswith("ollamasetup") and f.stat().st_size == OLLAMA_TAILLE), None)
    if WINDOWS and setup and not programme():
        e["texte"] = "Installation du moteur de rédaction, quelques minutes"
        installe_moteur(setup)
        bilan.append("Moteur de rédaction installé.")
    # 3. modèle de rédaction, présent seulement dans un kit
    depot = next((Path(d) for d, sous, _ in os.walk(racine) if len(Path(d).parts) - len(racine.parts) <= 3 and "blobs" in sous and ("manifests" in sous or "manifests-v2" in sous)), None)
    trouves = _manifestes(depot) if depot else {}
    for nom, (fiches, blobs) in trouves.items():
        cible = depot_ollama()
        total, fait = sum(b.stat().st_size for b in blobs), [0]
        if shutil.disk_usage(base.DONNEES).free < total + 2e9:
            raise RuntimeError(f"Il faut environ {round((total + 2e9) / 1e9)} Go libres sur le disque.")

        def avance(n):
            fait[0] += n
            e.update(fait=fait[0], total=total, texte="Copie de l'IA de rédaction")
        for b in blobs:
            dst = cible / "blobs" / b.name
            if dst.exists() and dst.stat().st_size == b.stat().st_size:
                avance(b.stat().st_size)
            else:
                _copie(b, dst, avance)
                if "sha256-" + modeles.sha256(dst) != b.name:
                    dst.unlink()
                    raise RuntimeError("L'IA de rédaction a été mal copiée. Réessayez.")
        for m in fiches:
            _copie(m, cible / m.relative_to(depot), lambda n: None)
        base.enregistre_reglages({"redacteur": "ollama", "ollama_modele": nom, "choix_fait": "1"})
        bilan.append(f"IA de rédaction installée ({nom})." if demarre_ollama() else f"IA de rédaction copiée ({nom}), mais le moteur Ollama n'est pas installé.")
    if not bilan:
        raise RuntimeError("Aucun fichier de Greffier reconnu dans ce dossier. Gardez les noms d'origine et n'ouvrez pas les archives .tar.bz2.")
    e["bilan"] = bilan


def cree_kit(texte):
    """Rassemble dans un dossier tout ce qui permet d'installer Greffier sur un PC sans internet."""
    e = etats["dossier"]
    e.update(texte="Préparation du kit", bilan=[])
    if not modeles.presents():
        raise RuntimeError("Terminez d'abord l'installation de l'écoute sur ce PC.")
    kit = _dossier(texte) / "Kit Greffier"
    noms = _manifestes(depot_ollama())
    voulu = base.reglages()["ollama_modele"]
    choisi = noms.get(voulu) or noms.get(voulu + ":latest")
    ecoute = [f for f in modeles.DOSSIER.rglob("*") if f.is_file() and not f.name.endswith((".part", ".local", ".copie", ".exe"))]
    total = sum(f.stat().st_size for f in ecoute) + (sum(b.stat().st_size for b in choisi[1]) + OLLAMA_TAILLE if choisi else 0)
    if shutil.disk_usage(kit.parent).free < total * 1.02:
        raise RuntimeError(f"Il faut {round(total / 1e9 + 0.5)} Go libres dans ce dossier.")
    fait = [0]

    def avance(n):
        fait[0] += n
        e.update(fait=fait[0], total=total, texte="Création du kit")
    for f in ecoute:
        _copie(f, kit / "ecoute" / f.relative_to(modeles.DOSSIER), avance)
    if choisi:
        fiches, blobs = choisi
        for b in blobs:
            _copie(b, kit / "redaction" / "blobs" / b.name, avance)
        for m in fiches:
            _copie(m, kit / "redaction" / m.relative_to(depot_ollama()), lambda n: None)
        deja = fait[0]
        modeles.telecharge(OLLAMA_URL, kit / "redaction" / "OllamaSetup.exe", OLLAMA_TAILLE,
                           lambda n: e.update(fait=deja + n, total=total, texte="Création du kit"))
    e["bilan"] = [f"Kit créé dans {kit} ({str(round(total / 1e9, 1)).replace(".", ",")} Go)" + ("." if choisi else ", sans rédaction locale : elle n'est pas installée sur ce PC."),
                  "Ajoutez-y Greffier-Installation.exe, puis copiez le tout sur l'autre PC."]


def lance(quoi, *args):
    e = etats["dossier" if quoi == "kit" else quoi]
    if e["actif"]:
        return
    e.update(actif=True, fait=0, total=0, texte="Préparation", erreur="")

    def tache():
        try:
            {"ecoute": installe_ecoute, "precis": installe_precis, "redaction": installe_redaction, "dossier": installe_dossier, "kit": cree_kit}[quoi](*args)
        except Exception as x:
            e["erreur"] = str(x) or type(x).__name__
            print("installation", quoi, repr(x), flush=True)
        finally:
            e["actif"] = False
    threading.Thread(target=tache, daemon=True).start()


def occupe():
    return any(e["actif"] for e in etats.values())
