"""Greffier : serveur local. N'écoute que sur ce PC (127.0.0.1)."""
import datetime, json, os, queue, re, shutil, threading, time, traceback, uuid
from pathlib import Path
from urllib.parse import quote, urlparse
import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
import audio, base, export, installation, modeles, redaction

PORT = int(os.environ.get("GREFFIER_PORT", 8765))
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
STATIQUE = Path(__file__).parent / "static"
taches = queue.Queue()
en_cours = {"n": 0}
SOURCE = "source"


@app.middleware("http")
async def local_seulement(req: Request, suite):
    # Empêche un site web ouvert dans le navigateur de piloter l'outil.
    hotes = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
    origine = req.headers.get("origin")
    if req.headers.get("host") not in hotes or (origine and urlparse(origine).netloc not in hotes):
        return JSONResponse({"detail": "Accès refusé."}, 403)
    if req.method not in ("GET", "HEAD") and req.headers.get("x-greffier") != "1":
        return JSONResponse({"detail": "Accès refusé."}, 403)
    r = await suite(req)
    r.headers["Cache-Control"] = "no-store"
    return r


# ---------- traitement en arrière-plan ----------
def dossier(rid):
    return base.REUNIONS / rid


def etat(rid, etape, p):
    base.maj(rid, etape=etape, avancement=round(p, 3))


class Supprimee(Exception):
    pass


def suivi(rid, etape, a, b):
    dernier = [0.0]

    def f(p, texte=None):
        if time.time() - dernier[0] > 0.4 or p >= 1:
            dernier[0] = time.time()
            if not base.un("SELECT id FROM reunions WHERE id=?", rid):
                raise Supprimee
            etat(rid, texte or etape, a + (b - a) * min(1, p))
    f(0)
    return f


def reconnais(rid, x, plages):
    """Compare les voix aux timbres mémorisés. Les empreintes calculées ici ne sont pas conservées."""
    connus = base.empreintes_connues()
    if not connus:
        return
    emp = {}
    for v, l in plages.items():
        e, sec = audio.empreinte(x, l)
        if e is not None and sec >= 2:
            emp[v] = e
    deja = {i["num"]: i for i in base.tous("SELECT * FROM intervenants WHERE reunion=?", rid)}
    pris = {i["personne"] for i in deja.values() if i["confirme"] and i["personne"]}
    connus = {p: e for p, e in connus.items() if p not in pris}
    libres = {v: e for v, e in emp.items() if not deja.get(v, {}).get("confirme")}
    for v, (p, score) in audio.rapproche(libres, connus).items():
        nom = base.un("SELECT nom FROM personnes WHERE id=?", p)["nom"]
        if score >= audio.SEUIL_CERTAIN:
            base.db().execute("UPDATE intervenants SET nom=?, personne=?, propose=NULL, score=? WHERE reunion=? AND num=?", (nom, p, score, rid, v))
        else:
            base.db().execute("UPDATE intervenants SET propose=?, score=? WHERE reunion=? AND num=?", (p, score, rid, v))


def renumerote(segs):
    """Intervenant 1 = premier à parler, et ainsi de suite."""
    ordre = {}
    for s in segs:
        s["voix"] = ordre.setdefault(s["voix"], len(ordre) + 1)
    return segs


def cree_intervenants(rid, segs, anciens=None):
    base.db().execute("DELETE FROM intervenants WHERE reunion=?", (rid,))
    for v in sorted({s["voix"] for s in segs}):
        a = (anciens or {}).get(v)
        base.db().execute("INSERT INTO intervenants(reunion,num,nom,personne,confirme) VALUES(?,?,?,?,?)",
                          (rid, v, a["nom"] if a else f"Intervenant {v}", a["personne"] if a else None, 1 if a else 0))


def plages_de(segs):
    p = {}
    for s in segs:
        p.setdefault(s["voix"], []).append((s["debut"], s["fin"]))
    return p


def traite(rid):
    m = base.un("SELECT * FROM reunions WHERE id=?", rid)
    if not m:
        return
    base.maj(rid, etat="traitement", erreur="")
    d = dossier(rid)
    src = next(d.glob(SOURCE + ".*"), None)
    f = suivi(rid, "Préparation de l'audio", 0, 0.05)
    mp3 = d / "ecoute.mp3"
    if src:
        audio.en_mp3(src, d / "ecoute.part")
        (d / "ecoute.part").replace(mp3)
    x = audio.decode(src or mp3)
    base.maj(rid, duree=len(x) / audio.SR)
    f(1)
    termes, regles = base.vocabulaire()
    if m["moteur"] == "mistral":
        suivi(rid, "Transcription par Mistral", 0.1, 0.9)
        cle = base.reglages()["mistral_cle"]
        if not cle:
            raise RuntimeError("Ajoutez une clé API Mistral dans Réglages, ou choisissez la transcription locale.")
        segs = audio.transcris_mistral(mp3, cle, termes)
    else:
        if not modeles.presents():
            raise RuntimeError("L'écoute n'est pas encore installée. Ouvrez Réglages pour terminer l'installation.")
        precis = m["moteur"] == "precis" and modeles.precis_present()
        mots = (audio.transcris_precis if precis else audio.transcris)(x, suivi(rid, "Transcription", 0.05, 0.75 if precis else 0.6))
        if not mots:
            raise RuntimeError("Aucune parole détectée dans cet enregistrement.")
        tours = audio.separe(x, m["nombre"], suivi(rid, "Séparation des voix", 0.75 if precis else 0.6, 0.88))
        voix = audio.attribue(x, mots, tours, suivi(rid, "Attribution des paroles", 0.88, 0.97))
        segs = audio.segmente(mots, voix)
    renumerote(segs)
    for s in segs:
        s["texte"] = base.corrige(s["texte"], regles)
    suivi(rid, "Reconnaissance des voix", 0.97, 1)
    base.remplace_segments(rid, segs)
    cree_intervenants(rid, segs)
    if modeles.VOIX.exists():
        reconnais(rid, x, plages_de(segs))
    if src:
        src.unlink(missing_ok=True)       # la copie MP3 suffit ensuite
    base.maj(rid, etat="pret", etape="", avancement=1)


def reseparation(rid, nombre):
    """Refait la séparation avec un nombre imposé, sans retranscrire."""
    segs = base.segments(rid)
    anciens_noms = {i["num"]: i for i in base.tous("SELECT * FROM intervenants WHERE reunion=?", rid)
                    if not re.fullmatch(r"Intervenant \d+", i["nom"])}
    x = audio.decode(dossier(rid) / "ecoute.mp3")
    tours = audio.separe(x, nombre, suivi(rid, "Séparation des voix", 0, 0.7))
    mots, extra = [], {}
    for s in segs:                         # mots d'origine, ou segment entier s'il a été corrigé à la main
        if s["mots"] and not s["modifie"] and " ".join(w[1] for w in s["mots"]) == s["texte"]:
            for i, (t, w) in enumerate(s["mots"]):
                fin = s["mots"][i + 1][0] if i + 1 < len(s["mots"]) else s["fin"]
                mots.append([t, min(fin, t + 1.0), w])
        else:
            extra[len(mots)] = s
            mots.append([s["debut"], s["fin"], s["texte"]])
    voix = audio.attribue(x, mots, tours, suivi(rid, "Attribution des paroles", 0.7, 0.97))
    neufs, lot = [], []
    def vide():
        if lot:
            neufs.extend(audio.segmente([mots[k] for k in lot], [voix[k] for k in lot]))
            lot.clear()
    for k in range(len(mots)):
        if k in extra:
            vide()
            s = extra[k]
            neufs.append({"debut": s["debut"], "fin": s["fin"], "voix": voix[k], "texte": s["texte"], "mots": s["mots"], "modifie": s["modifie"]})
        else:
            lot.append(k)
    vide()
    renumerote(neufs)
    # Chaque nouvelle voix reprend le nom de l'ancienne qu'elle recouvre le plus.
    commun = {}
    for n in neufs:
        for s in segs:
            r = min(n["fin"], s["fin"]) - max(n["debut"], s["debut"])
            if r > 0 and s["voix"] in anciens_noms:
                commun[(n["voix"], s["voix"])] = commun.get((n["voix"], s["voix"]), 0) + r
    garde, pris = {}, set()
    for (nv, av), _ in sorted(commun.items(), key=lambda t: -t[1]):
        if nv not in garde and av not in pris:
            garde[nv] = anciens_noms[av]; pris.add(av)
    base.remplace_segments(rid, neufs)
    cree_intervenants(rid, neufs, garde)
    reconnais(rid, x, plages_de(neufs))
    base.maj(rid, etat="pret", etape="", avancement=1, nombre=nombre, rapport_perime=1)


def noms_de(rid):
    return {i["num"]: i["nom"] for i in base.tous("SELECT num, nom FROM intervenants WHERE reunion=? ORDER BY num", rid)}


def ecrit_rapport(rid):
    m = base.un("SELECT * FROM reunions WHERE id=?", rid)
    reg = base.reglages()
    t0 = time.time()
    sv = suivi(rid, "Rédaction du compte rendu", 0.05, 1)
    r = redaction.redige(m, base.segments(rid), noms_de(rid), reg, base.vocabulaire()[0], lambda p, e: sv(p, e))
    r["identites"] = [i for i in r["identites"] if re.fullmatch(r"Intervenant \d+", i["intervenant"]) and i["nom"]
                      and i["intervenant"] in noms_de(rid).values()]
    modele = {"ollama": reg["ollama_modele"], "claude": reg["claude_modele"], "mistral": reg["mistral_modele"]}[reg["redacteur"]]
    base.maj(rid, rapport=json.dumps(r, ensure_ascii=False), rapport_perime=0, etat="pret", etape="", avancement=1,
             rapport_infos=json.dumps({"modele": modele, "local": reg["redacteur"] == "ollama", "secondes": round(time.time() - t0),
                                       "date": datetime.datetime.now().strftime("%d/%m/%Y %H:%M")}))


def ouvrier():
    while True:
        f, rid, *a = taches.get()
        en_cours["n"] = 1
        try:
            f(rid, *a)
        except Supprimee:
            pass
        except Exception as e:
            traceback.print_exc()
            a_segments = base.un("SELECT 1 FROM segments WHERE reunion=? LIMIT 1", rid)
            base.maj(rid, etat="pret" if a_segments else "erreur", etape="", erreur=str(e) or type(e).__name__)
        finally:
            en_cours["n"] = 0
            if taches.empty():
                audio.libere()


def lance(f, rid, etape, *a):
    base.maj(rid, etat="traitement", etape=etape, avancement=0, erreur="")
    taches.put((f, rid, *a))


# ---------- réunions ----------
def reunion(rid):
    m = base.un("SELECT * FROM reunions WHERE id=?", rid)
    if not m:
        raise HTTPException(404, "Cette réunion n'existe plus.")
    return m


def libre(rid):
    m = reunion(rid)
    if m["etat"] in ("traitement", "enregistrement"):
        raise HTTPException(409, "Un traitement est en cours sur cette réunion.")
    return m


def nouvelle(titre, date, contexte, nombre, moteur, fichier, etat_):
    rid = uuid.uuid4().hex[:12]
    dossier(rid).mkdir(parents=True)
    date = date or datetime.date.today().isoformat()
    base.db().execute("INSERT INTO reunions(id,titre,date,contexte,nombre,moteur,fichier,etat) VALUES(?,?,?,?,?,?,?,?)",
                      (rid, titre.strip() or "Réunion du " + "/".join(reversed(date.split("-"))), date, contexte,
                       max(0, min(30, nombre)), moteur if moteur in ("local", "precis", "mistral") else "local", fichier, etat_))
    return rid


@app.get("/api/reunions")
def liste():
    return base.tous("SELECT id,titre,date,duree,etat,etape,avancement,erreur,(rapport<>'') AS redige FROM reunions ORDER BY date DESC, rowid DESC")


@app.post("/api/reunions")
def importe(fichier: UploadFile = File(...), titre: str = Form(""), date: str = Form(""), contexte: str = Form(""),
            nombre: int = Form(0), moteur: str = Form("local")):
    ext = re.sub(r"[^a-z0-9.]", "", Path(fichier.filename or "").suffix.lower()) or ".bin"
    rid = nouvelle(titre or Path(fichier.filename or "").stem, date, contexte, nombre, moteur, fichier.filename or "", "traitement")
    with open(dossier(rid) / (SOURCE + ext), "wb") as f:
        shutil.copyfileobj(fichier.file, f, 1 << 20)
    lance(traite, rid, "En attente")
    return {"id": rid}


@app.post("/api/enregistrement")
async def rec_debut(req: Request):
    d = await req.json()
    return {"id": nouvelle(d.get("titre", ""), d.get("date", ""), d.get("contexte", ""), int(d.get("nombre") or 0),
                           d.get("moteur", "local"), "Enregistrement", "enregistrement")}


@app.post("/api/enregistrement/{rid}/morceau")
async def rec_morceau(rid: str, req: Request):
    if reunion(rid)["etat"] != "enregistrement":
        raise HTTPException(409, "Cet enregistrement est terminé.")
    corps = await req.body()
    vie.update(sans_nouvelles=0, adieu=False)
    with open(dossier(rid) / (SOURCE + ".webm"), "ab") as f:
        f.write(corps)
    return {"ok": True}


@app.post("/api/reunions/{rid}/traiter")
def rec_fin(rid: str):
    m = reunion(rid)
    if m["etat"] == "traitement":
        raise HTTPException(409, "Un traitement est déjà en cours.")
    if not any(dossier(rid).iterdir()):
        raise HTTPException(400, "Aucun son n'a été enregistré.")
    lance(traite, rid, "En attente")
    return {"ok": True}


@app.get("/api/reunions/{rid}")
def detail(rid: str):
    m = reunion(rid)
    m["rapport"] = json.loads(m["rapport"]) if m["rapport"] else None
    m["rapport_infos"] = json.loads(m["rapport_infos"]) if m["rapport_infos"] else None
    m["audio"] = (dossier(rid) / "ecoute.mp3").exists()
    m["segments"] = base.segments(rid)
    m["intervenants"] = base.tous("""SELECT i.num,i.nom,i.personne,i.propose,i.score,i.confirme,p.nom AS nom_propose,
        (SELECT count(*) FROM empreintes e WHERE e.personne=i.personne) AS memorise
        FROM intervenants i LEFT JOIN personnes p ON p.id=i.propose WHERE i.reunion=? ORDER BY i.num""", rid)
    return m


@app.get("/api/reunions/{rid}/etat")
def avancement(rid: str):
    m = reunion(rid)
    return {k: m[k] for k in ("etat", "etape", "avancement", "erreur")}


@app.patch("/api/reunions/{rid}")
async def modifie(rid: str, req: Request):
    reunion(rid)
    d = {k: str(v) for k, v in (await req.json()).items() if k in ("titre", "date", "contexte")}
    if d:
        base.maj(rid, **d)
    return {"ok": True}


@app.delete("/api/reunions/{rid}")
def supprime(rid: str):
    reunion(rid)
    with base.transaction() as c:
        for t in ("segments", "intervenants", "recherche"):
            c.execute(f"DELETE FROM {t} WHERE reunion=?", (rid,))
        c.execute("DELETE FROM reunions WHERE id=?", (rid,))
    shutil.rmtree(dossier(rid), ignore_errors=True)
    return {"ok": True}


@app.get("/api/reunions/{rid}/audio")
def ecoute(rid: str):
    p = dossier(reunion(rid)["id"]) / "ecoute.mp3"
    if not p.exists():
        raise HTTPException(404, "L'audio a été supprimé.")
    return FileResponse(p, media_type="audio/mpeg")


@app.delete("/api/reunions/{rid}/audio")
def efface_audio(rid: str):
    libre(rid)
    (dossier(rid) / "ecoute.mp3").unlink(missing_ok=True)
    return {"ok": True}


# ---------- intervenants ----------
def report_nom(rid, ancien, nouveau):
    m = reunion(rid)
    if m["rapport"] and ancien != nouveau:
        r = json.loads(m["rapport"])
        r["identites"] = [i for i in r["identites"] if i["intervenant"] != ancien]
        base.maj(rid, rapport=json.dumps(redaction.renomme(r, ancien, nouveau), ensure_ascii=False))


@app.post("/api/reunions/{rid}/intervenants/{num}")
async def nomme(rid: str, num: int, req: Request):
    libre(rid)
    d = await req.json()
    nom = re.sub(r"\s+", " ", str(d.get("nom", ""))).strip()[:80]
    i = base.un("SELECT * FROM intervenants WHERE reunion=? AND num=?", rid, num)
    if not nom or not i:
        raise HTTPException(400, "Indiquez un nom.")
    autre = base.un("SELECT num FROM intervenants WHERE reunion=? AND nom=? AND num<>?", rid, nom, num)
    if autre:
        raise HTTPException(409, f"{nom} est déjà présent dans cette réunion. Utilisez « Fusionner » si c'est la même personne.")
    p = base.un("SELECT id FROM personnes WHERE nom=? COLLATE NOCASE", nom)
    pid = p["id"] if p else None
    if d.get("memoriser"):
        mp3 = dossier(rid) / "ecoute.mp3"
        if not mp3.exists():
            raise HTTPException(400, "L'audio a été supprimé : impossible de mémoriser cette voix.")
        def calcule():
            pl = [(s["debut"], s["fin"]) for s in base.segments(rid) if s["voix"] == num]
            return audio.empreinte(audio.decode(mp3), pl)
        import anyio
        e, sec = await anyio.to_thread.run_sync(calcule)
        if e is None or sec < 5:
            raise HTTPException(400, "Pas assez de parole pour mémoriser cette voix (5 secondes au minimum). Décochez l'option pour enregistrer seulement le nom.")
        if pid is None:
            pid = base.db().execute("INSERT INTO personnes(nom) VALUES(?)", (nom,)).lastrowid
        base.db().execute("DELETE FROM empreintes WHERE personne=? AND reunion=?", (pid, rid))
        base.db().execute("INSERT INTO empreintes(personne,reunion,vecteur,secondes) VALUES(?,?,?,?)", (pid, rid, e.tobytes(), sec))
    base.db().execute("UPDATE intervenants SET nom=?, personne=?, propose=NULL, confirme=1 WHERE reunion=? AND num=?", (nom, pid, rid, num))
    report_nom(rid, i["nom"], nom)
    return {"ok": True}


@app.post("/api/reunions/{rid}/fusion")
async def fusionne(rid: str, req: Request):
    libre(rid)
    d = await req.json()
    de, vers = int(d["de"]), int(d["vers"])
    n = noms_de(rid)
    if de == vers or de not in n or vers not in n:
        raise HTTPException(400, "Choisissez deux intervenants différents.")
    base.db().execute("UPDATE segments SET voix=? WHERE reunion=? AND voix=?", (vers, rid, de))
    base.db().execute("DELETE FROM intervenants WHERE reunion=? AND num=?", (rid, de))
    report_nom(rid, n[de], n[vers])
    return {"ok": True}


@app.post("/api/reunions/{rid}/separer")
async def separer(rid: str, req: Request):
    libre(rid)
    n = int((await req.json()).get("nombre") or 0)
    if not 0 <= n <= 30:
        raise HTTPException(400, "Indiquez un nombre entre 1 et 30.")
    if not (dossier(rid) / "ecoute.mp3").exists():
        raise HTTPException(400, "L'audio a été supprimé.")
    if not modeles.presents():
        raise HTTPException(400, "L'écoute n'est pas encore installée. Ouvrez Réglages.")
    lance(reseparation, rid, "En attente", n)
    return {"ok": True}


@app.post("/api/segments/{sid}")
async def corrige_segment(sid: int, req: Request):
    s = base.un("SELECT * FROM segments WHERE id=?", sid)
    if not s:
        raise HTTPException(404, "Passage introuvable.")
    libre(s["reunion"])
    d = await req.json()
    if "texte" in d and d["texte"].strip() and d["texte"].strip() != s["texte"]:
        t = re.sub(r"\s+", " ", d["texte"]).strip()
        base.db().execute("UPDATE segments SET texte=?, modifie=1 WHERE id=?", (t, sid))
        base.db().execute("UPDATE recherche SET texte=? WHERE segment=?", (t, sid))
    if "voix" in d:
        v = int(d["voix"])
        if v == 0:
            v = 1 + (base.un("SELECT max(num) AS m FROM intervenants WHERE reunion=?", s["reunion"])["m"] or 0)
            base.db().execute("INSERT INTO intervenants(reunion,num,nom) VALUES(?,?,?)", (s["reunion"], v, f"Intervenant {v}"))
        elif v not in noms_de(s["reunion"]):
            raise HTTPException(400, "Intervenant inconnu.")
        base.db().execute("UPDATE segments SET voix=? WHERE id=?", (v, sid))
        base.db().execute("DELETE FROM intervenants WHERE reunion=? AND num NOT IN (SELECT voix FROM segments WHERE reunion=?)", (s["reunion"], s["reunion"]))
    base.maj(s["reunion"], rapport_perime=1)
    return {"ok": True}


# ---------- compte rendu ----------
@app.post("/api/reunions/{rid}/rapport")
def rapport(rid: str):
    libre(rid)
    if not base.un("SELECT 1 FROM segments WHERE reunion=? LIMIT 1", rid):
        raise HTTPException(400, "Il n'y a pas encore de transcription.")
    lance(ecrit_rapport, rid, "Rédaction du compte rendu")
    return {"ok": True}


@app.put("/api/reunions/{rid}/rapport")
async def corrige_rapport(rid: str, req: Request):
    libre(rid)
    r = redaction._normalise(await req.json(), {s["ordre"] for s in base.segments(rid)})
    base.maj(rid, rapport=json.dumps(r, ensure_ascii=False))
    return {"ok": True}


@app.get("/api/reunions/{rid}/export.docx")
def exporte(rid: str, transcription: int = 1):
    m = reunion(rid)
    n = noms_de(rid)
    b = export.document(m, json.loads(m["rapport"]) if m["rapport"] else None, list(n.values()), base.segments(rid), n, transcription)
    nom = re.sub(r'[^\w .\-]', "", f"{m['date']} {m['titre']}").strip()[:100] + ".docx"
    ascii_ = base.sans_accent(nom).encode("ascii", "ignore").decode()
    return Response(b, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nom)}"})


# ---------- recherche, voix, réglages ----------
@app.get("/api/recherche")
def cherche(q: str):
    mots = re.findall(r"\w+", q)
    if not mots:
        return []
    req = " ".join(f'"{w}"*' for w in mots)
    return base.tous("""SELECT s.id, s.reunion, s.debut, i.nom, r.titre, r.date,
        snippet(recherche, 0, char(1), char(2), '…', 24) AS extrait
        FROM recherche JOIN segments s ON s.id=recherche.segment JOIN reunions r ON r.id=s.reunion
        LEFT JOIN intervenants i ON i.reunion=s.reunion AND i.num=s.voix
        WHERE recherche MATCH ? ORDER BY r.date DESC, s.debut LIMIT 200""", req)


@app.get("/api/personnes")
def personnes():
    return base.tous("""SELECT p.id, p.nom, p.cree, count(e.id) AS reunions, coalesce(sum(e.secondes),0) AS secondes
        FROM personnes p LEFT JOIN empreintes e ON e.personne=p.id GROUP BY p.id ORDER BY p.nom COLLATE NOCASE""")


@app.delete("/api/personnes/{pid}")
def oublie(pid: int):
    with base.transaction() as c:
        c.execute("DELETE FROM empreintes WHERE personne=?", (pid,))
        c.execute("DELETE FROM personnes WHERE id=?", (pid,))
        c.execute("UPDATE intervenants SET personne=NULL WHERE personne=?", (pid,))
        c.execute("UPDATE intervenants SET propose=NULL WHERE propose=?", (pid,))
    return {"ok": True}


@app.get("/api/reglages")
def lit_reglages():
    r = base.reglages()
    for k in base.CLES:
        r[k + "_presente"] = bool(r[k])
        r[k] = None
    r["modeles"] = modeles.presents()
    r["precis_present"] = modeles.precis_present()
    return r


@app.get("/api/ollama")
def ollama():
    """Relu à chaque ouverture des réglages. Réveille Ollama s'il est installé mais arrêté."""
    actif = installation.demarre_ollama(8)
    return {"actif": actif, "modeles": installation.modeles_ollama() if actif else []}


# ---------- installation et vie de l'application ----------
vie = {"sans_nouvelles": 0, "adieu": False}


@app.get("/api/installation")
def etat_installation():
    vie.update(sans_nouvelles=0, adieu=False)
    r = base.reglages()
    return {"ecoute_prete": modeles.presents(), "choix_fait": bool(r["choix_fait"]), **installation.etats}


@app.get("/api/conseil")
def conseil():
    return installation.conseil()


@app.post("/api/installation/ecoute")
def installe_ecoute():
    if not modeles.presents():
        installation.lance("ecoute")
    return {"ok": True}


@app.post("/api/installation/precis")
def installe_precis():
    if not modeles.precis_present():
        installation.lance("precis")
    return {"ok": True}


@app.post("/api/installation/redaction")
async def installe_redaction(req: Request):
    m = str((await req.json()).get("modele") or installation.GROS)
    if not re.fullmatch(r"[\w./:-]{1,120}", m):
        raise HTTPException(400, "Nom de modèle incorrect.")
    installation.lance("redaction", m)
    return {"ok": True}


@app.get("/api/installation/liens")
def liens():
    return installation.liens()


@app.post("/api/installation/{quoi}/lancer")
async def depuis_dossier(quoi: str, req: Request):
    if quoi not in ("dossier", "kit"):
        raise HTTPException(404, "Action inconnue.")
    installation.lance(quoi, str((await req.json()).get("chemin") or ""))
    return {"ok": True}


@app.post("/api/adieu")
def adieu():
    vie["adieu"] = True
    return {"ok": True}


def veille(arret):
    """Ferme Greffier quand sa fenêtre est fermée, sauf s'il reste du travail en cours.
    On compte des tours de boucle et non l'heure : une mise en veille du PC ne ferme rien."""
    while True:
        time.sleep(5)
        if en_cours["n"] or not taches.empty() or installation.occupe():
            vie["sans_nouvelles"] = 0
            continue
        vie["sans_nouvelles"] += 5
        if vie["sans_nouvelles"] >= (75 if vie["adieu"] else 300):
            arret()
            return


@app.post("/api/reglages")
async def ecrit_reglages(req: Request):
    base.enregistre_reglages(await req.json())
    return {"ok": True}


@app.get("/")
def accueil():
    return FileResponse(STATIQUE / "index.html")


app.mount("/static", StaticFiles(directory=STATIQUE), name="static")


def demarre():
    for m in base.tous("SELECT id, etat FROM reunions WHERE etat IN ('traitement','enregistrement')"):
        a = base.un("SELECT 1 FROM segments WHERE reunion=? LIMIT 1", m["id"])
        if a:
            base.maj(m["id"], etat="pret", etape="", erreur="Le dernier traitement a été interrompu.")
        else:
            base.maj(m["id"], etat="interrompu", etape="", erreur="")
    threading.Thread(target=ouvrier, daemon=True).start()


if __name__ == "__main__":           # pour les essais ; l'application passe par Greffier.pyw
    import uvicorn
    demarre()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
