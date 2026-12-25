"""Traitement audio : décodage, transcription, séparation et reconnaissance des voix."""
import bisect, difflib, gc, os, threading, unicodedata
from pathlib import Path
import av
import numpy as np
import sherpa_onnx as so
import modeles

SR = 16000
FILS = max(1, min(8, (os.cpu_count() or 4) // 2))
SEUIL_DECOUPE = 0.60     # premier découpage, volontairement fin
SEUIL_FUSION = 0.68      # deux voix plus proches que ça sont la même personne
# Seuils mesurés sur 3 réunions réelles du corpus SUMM-RE (11 personnes), micros individuels et salle simulée.
SEUIL_CERTAIN = 0.72     # timbre reconnu
SEUIL_PROBABLE = 0.55    # timbre proposé, à confirmer
_cache, _verrou = {}, threading.Lock()


# ---------- fichiers ----------
def decode(chemin):
    morceaux = []
    with av.open(str(chemin)) as c:
        if not c.streams.audio:
            raise ValueError("Ce fichier ne contient pas de piste audio.")
        rs = av.AudioResampler(format="s16", layout="mono", rate=SR)
        for f in c.decode(c.streams.audio[0]):
            for r in rs.resample(f):
                morceaux.append(r.to_ndarray().reshape(-1).copy())
        for r in rs.resample(None):
            morceaux.append(r.to_ndarray().reshape(-1).copy())
    if not morceaux:
        raise ValueError("Le fichier audio est vide.")
    x = np.concatenate(morceaux).astype(np.float32) / 32768.0
    if len(x) < SR:
        raise ValueError("L'enregistrement dure moins d'une seconde.")
    return x


def en_mp3(source, dest):
    """Copie d'écoute compacte (environ 30 Mo par heure) et facile à parcourir."""
    with av.open(str(source)) as e, av.open(str(dest), "w", format="mp3") as s:
        flux = s.add_stream("libmp3lame", rate=44100, layout="mono")
        flux.bit_rate = 64000
        rs = av.AudioResampler(format="s16p", layout="mono", rate=44100, frame_size=1152)
        pts = 0
        def ecrit(trames):
            nonlocal pts
            for t in trames:
                t.pts = pts
                pts += t.samples
                s.mux(flux.encode(t))
        for f in e.decode(e.streams.audio[0]):
            f.pts = None
            ecrit(rs.resample(f))
        ecrit(rs.resample(None))
        s.mux(flux.encode(None))


# ---------- modèles ----------
def _modele(nom, fabrique):
    with _verrou:
        if nom not in _cache:
            _cache[nom] = fabrique()
        return _cache[nom]


def libere(*noms):
    """Rend la mémoire des modèles (tous par défaut) : la rédaction locale en a besoin ensuite."""
    with _verrou:
        for n in noms or list(_cache):
            _cache.pop(n, None)
    gc.collect()


def _asr():
    p = modeles.PARAKEET
    return _modele("asr", lambda: so.OfflineRecognizer.from_transducer(
        str(p / "encoder.int8.onnx"), str(p / "decoder.int8.onnx"), str(p / "joiner.int8.onnx"),
        str(p / "tokens.txt"), num_threads=FILS, model_type="nemo_transducer",
        blank_penalty=1.0))      # moins de mots oubliés


def _extracteur():
    return _modele("voix", lambda: so.SpeakerEmbeddingExtractor(
        so.SpeakerEmbeddingExtractorConfig(model=str(modeles.VOIX), num_threads=FILS)))


# ---------- transcription ----------
def decoupe(x, mini=2, maxi=5):
    """Coupe aux silences, entre 2 et 5 s. Mesuré sur de vraies réunions (SUMM-RE) : avec des blocs de 10 à 20 s,
    le modèle saute la moitié des mots dès que plusieurs personnes se répondent, et glisse vers l'anglais."""
    h = 320
    e = np.sqrt(np.add.reduceat(x ** 2, np.arange(0, len(x), h)) / h)
    e = np.convolve(e, np.ones(15) / 15, "same")
    sortie, a = [], 0
    while a < len(x):
        if len(x) - a <= maxi * SR:
            sortie.append((a, len(x)))
            break
        i, j = int((a + mini * SR) / h), int((a + maxi * SR) / h)
        k = (i + int(np.argmin(e[i:j]))) * h
        sortie.append((a, k))
        a = k
    return sortie


def _mots(res, dep, fin_bloc):
    """Mots horodatés. Les espaces viennent du texte final, plus fiable que les jetons."""
    durees = list(res.durations) or [0.2] * len(res.tokens)
    reperes = []                      # un repère de temps par caractère non blanc
    for tok, t, d in zip(res.tokens, res.timestamps, durees):
        reperes += [(dep + t, min(dep + t + max(d, 0.08), fin_bloc))] * len(tok.replace(" ", ""))
    mots, i = [], 0
    for w in res.text.split():
        if not reperes:
            break
        a = reperes[min(i, len(reperes) - 1)]
        i += len(w)
        b = reperes[min(i, len(reperes)) - 1]
        mots.append([a[0], b[1], w])
    return mots


def transcris(x, avance=lambda p: None):
    """Renvoie la liste des mots : [début, fin, texte]."""
    r, mots, blocs = _asr(), [], decoupe(x)
    for n, (a, b) in enumerate(blocs):
        if np.abs(x[a:b]).max() > 1e-4:
            st = r.create_stream()
            st.accept_waveform(SR, x[a:b])
            r.decode_stream(st)
            mots += _mots(st.result, a / SR, b / SR)
        avance((n + 1) / len(blocs))
    return mots


def _asr_precis():
    p = modeles.PRECIS
    return _modele("precis", lambda: so.OfflineRecognizer.from_cohere_transcribe(
        str(p / "encoder.int8.onnx"), str(p / "decoder.int8.onnx"), str(p / "tokens.txt"), num_threads=FILS, language="fr"))


def _cle(mot):
    m = unicodedata.normalize("NFKD", mot.lower())
    return "".join(c for c in m if c.isalnum())


def horodate(texte, reperes, debut, fin):
    """Donne une heure à chaque mot de « texte » (sans horaires) à partir de mots déjà datés du même passage :
    les mots communs servent d'ancres, les autres sont répartis entre elles."""
    mots = []
    for w in texte.split():
        if _cle(w) or not mots:
            mots.append(w)
        else:
            mots[-1] += w if w in ",.…" else " " + w     # ponctuation isolée
    if not mots:
        return []
    ancres = {}
    comp = difflib.SequenceMatcher(None, [_cle(w) for w in mots], [_cle(r[2]) for r in reperes], autojunk=False)
    for i, j, n in comp.get_matching_blocks():
        for k in range(n):
            ancres[i + k] = (reperes[j + k][0], reperes[j + k][1])
    if reperes:                                    # la parole ne commence pas forcément au début du bloc
        debut, fin = max(debut, reperes[0][0] - 1.0), min(fin, reperes[-1][1] + 1.0)
    sortie, i = [], 0
    while i < len(mots):
        if i in ancres:
            sortie.append([*ancres[i], mots[i]])
            i += 1
            continue
        j = i
        while j < len(mots) and j not in ancres:
            j += 1
        a = sortie[-1][1] if sortie else debut
        b = max(a, ancres[j][0] if j in ancres else fin)
        poids = [len(w) + 1 for w in mots[i:j]]
        t = a
        for w, p in zip(mots[i:j], poids):
            u = t + min((b - a) * p / sum(poids), 0.12 * p)
            sortie.append([t, u, w])
            t = u
        i = j
    return sortie


def transcris_precis(x, avance=lambda p: None):
    """Texte par le modèle précis, horaires par le modèle rapide."""
    rapides = transcris(x, lambda p: avance(0.25 * p))
    libere("asr")
    r, blocs, sortie, k = _asr_precis(), decoupe(x, 10, 20), [], 0
    for n, (a, b) in enumerate(blocs):
        lot = []
        while k < len(rapides) and (rapides[k][0] + rapides[k][1]) / 2 < b / SR:
            lot.append(rapides[k])
            k += 1
        texte = ""
        if np.abs(x[a:b]).max() > 1e-4:
            st = r.create_stream()
            st.accept_waveform(SR, x[a:b])
            r.decode_stream(st)
            texte = st.result.text.strip()
        nb = len(texte.split())
        if nb > 12 and nb > 7 * (b - a) / SR:      # plus de 7 mots par seconde : le modèle tourne en boucle
            sortie += lot
        else:
            sortie += horodate(texte, lot, a / SR, b / SR)
        avance(0.25 + 0.75 * (n + 1) / len(blocs))
    libere("precis")
    return sortie


# ---------- séparation des voix ----------
def _tours(x, nombre, avance):
    d = so.OfflineSpeakerDiarization(so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(modeles.SEGMENTATION), window_shift_ratio=0.5), num_threads=FILS),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(modeles.DECOUPE), num_threads=FILS),
        clustering=so.FastClusteringConfig(num_clusters=nombre or -1, threshold=SEUIL_DECOUPE)))

    def suivi(fait, total):
        avance(0.7 * fait / max(1, total))
        return 0
    return [(s.start, s.end, int(s.speaker)) for s in d.process(x, callback=suivi).sort_by_start_time()]


def separe(x, nombre=0, avance=lambda p: None):
    """Renvoie les tours de parole : [(début, fin, numéro de voix)].
    Le premier découpage éclate souvent une personne en plusieurs voix : on les regroupe ensuite par timbre."""
    tours = _tours(x, 0, avance)
    if nombre and len({t[2] for t in tours}) < nombre:
        return _tours(x, nombre, avance)
    plages = {}
    for a, b, v in tours:
        plages.setdefault(v, []).append((a, b))
    duree = {v: sum(b - a for a, b in l) for v, l in plages.items()}
    poids, groupes = {}, {}
    for n, (v, l) in enumerate(plages.items()):
        e, _ = empreinte(x, l)
        if e is not None:
            poids[v], groupes[v] = e * min(duree[v], 60), [v]
        avance(0.7 + 0.3 * (n + 1) / len(plages))
    if not groupes:
        return tours

    def centre(g):
        z = sum(poids[v] for v in groupes[g])
        return z / (np.linalg.norm(z) + 1e-9)

    def total(g):
        return sum(duree[v] for v in groupes[g])

    def rattache(g):
        z = centre(g)
        h = max((k for k in groupes if k != g), key=lambda k: float(centre(k) @ z))
        groupes[h] += groupes.pop(g)
    while len(groupes) > max(1, nombre):          # les plus proches d'abord
        cles = list(groupes)
        c = np.array([centre(g) for g in cles])
        s = c @ c.T
        np.fill_diagonal(s, -1)
        i, j = np.unravel_index(s.argmax(), s.shape)
        if s[i, j] < SEUIL_FUSION:
            break
        groupes[cles[i]] += groupes.pop(cles[j])
    # Une voix de quelques secondes est presque toujours un rire, un bruit ou deux personnes mêlées.
    mini = max(6.0, min(15.0, 0.015 * sum(duree.values())))
    while len(groupes) > max(1, nombre):
        g = min(groupes, key=total)
        if total(g) >= mini and not nombre:
            break
        if total(g) >= mini:                      # nombre imposé : on fusionne les deux plus proches
            cles = list(groupes)
            c = np.array([centre(k) for k in cles])
            s = c @ c.T
            np.fill_diagonal(s, -1)
            i, j = np.unravel_index(s.argmax(), s.shape)
            groupes[cles[i]] += groupes.pop(cles[j])
        else:
            rattache(g)
    vers = {v: g for g, l in groupes.items() for v in l}
    return [(a, b, vers[v]) for a, b, v in tours if v in vers]


def _voix_a(tours, debut, fin):
    """Voix dominante sur l'intervalle, sinon la plus proche."""
    cumul = {}
    for a, b, v in tours:
        r = min(b, fin) - max(a, debut)
        if r > 0:
            cumul[v] = cumul.get(v, 0) + r
    if cumul:
        return max(cumul, key=cumul.get)
    m = (debut + fin) / 2
    return min(tours, key=lambda t: min(abs(t[0] - m), abs(t[1] - m)))[2] if tours else 0


def _phrases(mots):
    lot = []
    for i, m in enumerate(mots):
        lot.append(i)
        if m[2][-1:] in ".?!" or i == len(mots) - 1 or mots[i + 1][0] - m[1] > 0.8:
            yield lot
            lot = []


def attribue(x, mots, tours, avance=lambda p: None):
    """Associe chaque mot à une voix : d'abord par les horaires, puis phrase par phrase en
    comparant le timbre entendu à celui de chaque intervenant (rattrape les échanges rapides)."""
    if not mots:
        return []
    debuts = [t[0] for t in tours]
    voix = []
    for a, b, _ in mots:
        i = bisect.bisect_right(debuts, b)
        voix.append(_voix_a(tours[max(0, i - 12):i + 3], a, b))
    centres = {}
    for v in {t[2] for t in tours}:
        e, _ = empreinte(x, [(a, b) for a, b, w in tours if w == v])
        if e is not None:
            centres[v] = e
    phrases = list(_phrases(mots))
    for n, phrase in enumerate(phrases):
        compte = {}
        for k in phrase:
            compte[voix[k]] = compte.get(voix[k], 0) + 1
        chef = max(compte, key=compte.get)
        if compte[chef] >= 0.7 * len(phrase) or mots[phrase[-1]][1] - mots[phrase[0]][0] < 2.5:
            lots = [phrase]
        else:                         # deux voix dans la même phrase : on juge chaque morceau
            lots = [[phrase[0]]]
            for k in phrase[1:]:
                if voix[k] == voix[lots[-1][-1]]:
                    lots[-1].append(k)
                else:
                    lots.append([k])
        for lot in lots:
            c = {}
            for k in lot:
                c[voix[k]] = c.get(voix[k], 0) + 1
            gagnant = max(c, key=c.get)
            a, b = mots[lot[0]][0] - 0.05, mots[lot[-1]][1] + 0.05
            if len(centres) > 1 and b - a >= 0.8:
                e, _ = empreinte(x, [(max(0, a), max(b, a + 1.05))])
                if e is not None:
                    notes = {v: float(e @ q) for v, q in centres.items()}
                    mieux = max(notes, key=notes.get)
                    if notes[mieux] > notes.get(gagnant, 0) + 0.05:
                        gagnant = mieux
            for k in lot:
                voix[k] = gagnant
        avance((n + 1) / len(phrases))
    return voix


def segmente(mots, voix):
    """Regroupe les mots en interventions courtes (repères précis pour les preuves)."""
    segs = []
    for m, v in zip(mots, voix):
        s = segs[-1] if segs else None
        if (s is None or s["voix"] != v or m[0] - s["fin"] > 2.0
                or (s["mots"][-1][2][-1:] in ".?!" and m[0] - s["debut"] > 15)
                or m[0] - s["debut"] > 45):
            segs.append({"debut": m[0], "fin": m[1], "voix": v, "mots": [m]})
        else:
            s["mots"].append(m)
            s["fin"] = m[1]
    for s in segs:
        s["texte"] = " ".join(m[2] for m in s["mots"])
        s["mots"] = [[round(m[0], 2), m[2]] for m in s["mots"]]
    return segs


# ---------- timbres ----------
def empreinte(x, plages, maxi=45.0):
    """Empreinte moyenne d'une voix, sur ses plus longues interventions. (vecteur, secondes)"""
    ex, somme, total = _extracteur(), None, 0.0
    for a, b in sorted(plages, key=lambda p: p[0] - p[1]):
        if b - a < 1.0 or total >= maxi:
            break
        b = min(b, a + 12)
        st = ex.create_stream()
        st.accept_waveform(SR, x[int(a * SR):int(b * SR)])
        st.input_finished()
        if not ex.is_ready(st):
            continue
        v = np.array(ex.compute(st), dtype=np.float32)
        v /= np.linalg.norm(v) + 1e-9
        somme = v * (b - a) if somme is None else somme + v * (b - a)
        total += b - a
    if somme is None:
        return None, 0.0
    return somme / (np.linalg.norm(somme) + 1e-9), total


def rapproche(empreintes, connus):
    """empreintes {voix: vecteur}, connus {personne: [vecteurs]} -> {voix: (personne, score)}.
    Une personne ne peut être attribuée qu'à une seule voix."""
    paires = []
    for v, e in empreintes.items():
        for p, liste in connus.items():
            c = np.mean(liste, axis=0)
            c = c / (np.linalg.norm(c) + 1e-9)
            paires.append((float(e @ c), v, p))
    pris_v, pris_p, sortie = set(), set(), {}
    for score, v, p in sorted(paires, reverse=True, key=lambda t: t[0]):
        if score < SEUIL_PROBABLE:
            break
        if v in pris_v or p in pris_p:
            continue
        pris_v.add(v); pris_p.add(p)
        sortie[v] = (p, score)
    return sortie


# ---------- transcription par API (option) ----------
def transcris_mistral(mp3, cle, vocabulaire=(), modele="voxtral-mini-transcribe-3"):
    import httpx, reseau
    champs = {"model": modele, "diarize": "true", "timestamp_granularities": "segment"}
    if vocabulaire:
        champs["context_bias"] = list(vocabulaire)[:100]
    with open(mp3, "rb") as f:
        r = httpx.post("https://api.mistral.ai/v1/audio/transcriptions",
                       headers={"Authorization": f"Bearer {cle}"}, data=champs,
                       files={"file": (Path(mp3).name, f, "audio/mpeg")}, timeout=1800,
                       verify=reseau.contexte())
    if r.status_code != 200:
        raise RuntimeError(f"Mistral a répondu {r.status_code} : {r.text[:300]}")
    ids, segs = {}, []
    for s in r.json().get("segments") or []:
        t = (s.get("text") or "").strip()
        if not t:
            continue
        v = ids.setdefault(s.get("speaker_id"), len(ids))
        d = segs[-1] if segs else None
        if d and d["voix"] == v and s["start"] - d["fin"] < 2 and s["end"] - d["debut"] < 25:
            d["texte"] += " " + t
            d["fin"] = s["end"]
        else:
            segs.append({"debut": s["start"], "fin": s["end"], "voix": v, "texte": t, "mots": []})
    if not segs:
        raise RuntimeError("Mistral n'a renvoyé aucune parole horodatée.")
    return segs
