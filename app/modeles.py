"""Modèles d'écoute locaux : emplacement, téléchargement (une seule fois), vérification."""
import hashlib, os, shutil, subprocess, sys, tarfile, time, urllib.request
from pathlib import Path
import reseau

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = Path(os.environ.get("GREFFIER_MODELES", RACINE / "modeles"))
BASE = os.environ.get("GREFFIER_SOURCE_MODELES", "https://github.com/k2-fsa/sherpa-onnx/releases/download/")

# Copies contrôlées, dans le dépôt de Greffier. L'adresse d'origine (BASE) sert de secours.
MIROIR = "https://github.com/youdontknowmu/Greffier/releases/download/modeles-1/"

PARAKEET = DOSSIER / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
SEGMENTATION = DOSSIER / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx"
DECOUPE = DOSSIER / "wespeaker_en_voxceleb_CAM++_LM.onnx"       # rapide : premier découpage des voix
VOIX = DOSSIER / "wespeaker_en_voxceleb_resnet34_LM.onnx"        # plus sûr : regroupement et reconnaissance

# (url, fichier témoin, empreinte SHA-256 du témoin, taille du téléchargement)
PAQUETS = [
    (BASE + "speaker-recongition-models/wespeaker_en_voxceleb_CAM++_LM.onnx", DECOUPE, "0be5daa2973ccf935ff75016ac908e78a2b8bba6b0d92a4d51474a6f4e767704", 29281678),
    (BASE + "speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx", VOIX, "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b", 26530589),
    (BASE + "speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2", SEGMENTATION, "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079", 6958444),
    (BASE + "asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2", PARAKEET / "encoder.int8.onnx", "269c3819b33395c9a85b68afa6378d76cb52ccb2f38cb9e657285c23e0a1ebe8", 488251891),
]

# Transcription précise, facultative : un peu moins d'erreurs sur un micro de table, mais 3 à 4 fois plus lente.
PRECIS = DOSSIER / "sherpa-onnx-cohere-transcribe-14-lang-int8-2026-04-01"
PAQUET_PRECIS = (BASE + "asr-models/sherpa-onnx-cohere-transcribe-14-lang-int8-2026-04-01.tar.bz2",
                 PRECIS / "encoder.int8.onnx", "cf704f8cfa90e3f0a76f9ffc05998bdf00ba9ae983192c14a85a3a5eb008b367", 1699791751)

# Versions republiées par l'éditeur et contrôlées : empreinte du témoin -> (fichier annexe, empreinte)
REPUBLIES = {
    # 25/12/2026 : poids de l'encodeur sortis dans un fichier séparé
    "d3b34b1c10a55f1346d8d7d9ab20e162ecda65dc128c3eb46cc80580d5e126ec":
        ("encoder.int8.weights", "20ae5418d9d0a91e0ebe711d1c308dc01b63995aa7e46da42ab2b4e53106e98f"),
}


def presents():
    return all(p[1].exists() for p in PAQUETS)


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def telecharge(url, dest, taille, avance):
    """Téléchargement qui reprend là où il s'est arrêté, y compris après fermeture.
    Essaie Python puis curl, et note chaque échec dans le journal."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    nom = url.rsplit("/", 1)[1]
    echecs = 0
    while True:
        deja = dest.stat().st_size if dest.exists() else 0
        if deja > taille:
            dest.unlink()
            deja = 0
        if deja == taille:
            return
        moyen = "curl" if echecs % 2 and reseau.curl() else "python"
        try:
            if moyen == "curl":
                reseau.par_curl(url, dest, avance)
            else:
                req = urllib.request.Request(url, headers={"Range": f"bytes={deja}-", "User-Agent": "Greffier"} if deja else {"User-Agent": "Greffier"})
                with urllib.request.urlopen(req, timeout=60, context=reseau.contexte()) as r:
                    if deja and r.status != 206:      # le serveur ne sait pas reprendre
                        deja = 0
                    with open(dest, "ab" if deja else "wb") as f:
                        while b := r.read(1 << 18):
                            f.write(b)
                            deja += len(b)
                            avance(deja)
            recu = dest.stat().st_size if dest.exists() else 0
            if recu != taille:
                raise OSError(f"{recu} octets reçus sur {taille}")
        except OSError as e:                          # URLError et HTTPError en font partie
            print(time.strftime("%Y-%m-%d %H:%M:%S"), f"téléchargement de {nom} par {moyen} :", repr(e), flush=True)
            if getattr(e, "code", None) in (404, 410):
                raise RuntimeError(f"{nom} n'est pas disponible à cette adresse.")
            if getattr(e, "errno", None) == 28 or getattr(e, "winerror", None) == 112:
                raise RuntimeError("Il n'y a plus assez de place sur le disque.")
            if isinstance(e, PermissionError):
                raise RuntimeError(f"Windows refuse l'écriture dans {dest.parent}. Un antivirus bloque peut-être Greffier.")
            apres = dest.stat().st_size if dest.exists() else 0
            echecs = 1 if apres > deja + 1_000_000 else echecs + 1      # il avance : on persévère
            if echecs > 5:
                raise RuntimeError(f"Le téléchargement de {nom} a échoué. Réessayez, ou téléchargez les fichiers avec votre navigateur "
                                   f"(« Installer sans internet », plus bas). Détail : {getattr(e, 'reason', None) or e}")
            time.sleep(min(15, 2 ** echecs))


def sans_plus(nom):
    """GitHub n'accepte pas « + » dans les noms de fichiers publiés."""
    return nom.replace("++", "plusplus")


def adresses(url):
    """La copie contrôlée d'abord, puis l'adresse de l'éditeur."""
    return [MIROIR + sans_plus(url.rsplit("/", 1)[1]), url]


def taille_publiee(url, prevue):
    """Taille annoncée par le serveur : un fichier peut être republié avec une autre taille."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Greffier"})
        with urllib.request.urlopen(req, timeout=20, context=reseau.contexte()) as r:
            return int(r.headers.get("Content-Length") or prevue)
    except Exception as e:
        print("taille non lue :", repr(e), flush=True)
        return prevue


def precis_present():
    return PAQUET_PRECIS[1].exists()


def fonctionne(dossier):
    """Une version encore inconnue, publiée par le même éditeur : on l'essaie à part avant de l'accepter,
    car un modèle incompatible ferme brutalement le programme."""
    exe = Path(sys.executable)
    if sys.platform == "win32":           # Greffier.exe n'a pas de sortie texte
        exe = exe.with_name("python.exe")
    try:
        r = subprocess.run([str(exe), str(Path(__file__).with_name("essai_modele.py")), str(dossier)], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=300, creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
    except (OSError, subprocess.TimeoutExpired) as e:
        print("essai du modèle :", repr(e), flush=True)
        return False
    print("essai du modèle", dossier.name, ": code", r.returncode, flush=True)
    return r.returncode == 0 and b"ESSAI-OK" in r.stdout


def valide(temoin, sha):
    """Le fichier fait-il partie des versions contrôlées ?"""
    h = sha256(temoin)
    if h == sha:
        return True
    annexe = REPUBLIES.get(h)
    return bool(annexe) and (temoin.parent / annexe[0]).exists() and sha256(temoin.parent / annexe[0]) == annexe[1]


def deballe(tmp, url, temoin, sha):
    """Met en place un fichier téléchargé. Rien n'apparaît tant que le contrôle n'est pas passé."""
    prov = DOSSIER / "decompression"
    shutil.rmtree(prov, ignore_errors=True)
    try:
        if url.endswith(".tar.bz2"):
            with tarfile.open(tmp) as t:
                t.extractall(prov, filter="data")
            neuf = prov / temoin.parent.name
            if not (neuf / temoin.name).exists() or not (valide(neuf / temoin.name, sha) or (temoin != SEGMENTATION and fonctionne(neuf))):
                raise ValueError("version inconnue")
            shutil.rmtree(temoin.parent, ignore_errors=True)
            (prov / temoin.parent.name).replace(temoin.parent)
            tmp.unlink()
        else:
            if not valide(tmp, sha):
                raise ValueError("version inconnue")
            tmp.replace(temoin)
    except (ValueError, OSError, EOFError, tarfile.TarError) as e:
        print("contrôle de", tmp.name, ":", repr(e), flush=True)
        if isinstance(e, PermissionError) or getattr(e, "errno", None) == 28:
            raise RuntimeError(f"Écriture impossible dans {DOSSIER} (disque plein ou antivirus). Détail : {e}")
        tmp.unlink(missing_ok=True)
        raise ValueError(str(e))
    finally:
        shutil.rmtree(prov, ignore_errors=True)


def installe(avance=lambda fait, total, texte: None, paquets=None):
    a_faire = [p for p in (paquets or PAQUETS) if not p[1].exists()]
    total, base = sum(p[3] for p in a_faire), 0
    for url, temoin, sha, prevue in a_faire:
        tmp = DOSSIER / (url.rsplit("/", 1)[1] + ".part")
        erreur = None
        for adresse in adresses(url):
            taille = taille_publiee(adresse, prevue)
            total_vu = total - prevue + taille
            try:
                for essai in (1, 2):              # un reste d'une autre version est écarté, puis repris à zéro
                    telecharge(adresse, tmp, taille, lambda n: avance(base + n, total_vu, "Téléchargement"))
                    avance(base + taille, total_vu, "Installation")
                    try:
                        deballe(tmp, url, temoin, sha)
                        erreur = None
                        break
                    except ValueError as e:
                        erreur = RuntimeError(f"{tmp.stem} n'est pas utilisable ({e}). Une mise à jour de Greffier est sans doute disponible.")
                if not erreur:
                    break
            except RuntimeError as e:
                erreur = e
                if any(m in str(e) for m in ("place sur le disque", "refuse l'écriture", "Écriture impossible")):
                    raise
        if erreur:
            raise erreur
        base += taille
        total = total_vu
