"""Stockage local (SQLite) et réglages."""
import json, os, re, sqlite3, threading, unicodedata
from pathlib import Path
import numpy as np

DONNEES = Path(os.environ.get("GREFFIER_DONNEES", Path(__file__).resolve().parent.parent / "donnees"))
DONNEES.mkdir(parents=True, exist_ok=True)
REUNIONS = DONNEES / "reunions"
REUNIONS.mkdir(exist_ok=True)
_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS reunions(id TEXT PRIMARY KEY, titre TEXT, date TEXT, duree REAL DEFAULT 0,
  etat TEXT, etape TEXT DEFAULT '', avancement REAL DEFAULT 0, erreur TEXT DEFAULT '',
  moteur TEXT DEFAULT 'local', nombre INTEGER DEFAULT 0, contexte TEXT DEFAULT '', fichier TEXT DEFAULT '',
  rapport TEXT DEFAULT '', rapport_infos TEXT DEFAULT '', rapport_perime INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS intervenants(reunion TEXT, num INTEGER, nom TEXT, personne INTEGER,
  propose INTEGER, score REAL, confirme INTEGER DEFAULT 0, PRIMARY KEY(reunion, num));
CREATE TABLE IF NOT EXISTS segments(id INTEGER PRIMARY KEY, reunion TEXT, ordre INTEGER, debut REAL,
  fin REAL, voix INTEGER, texte TEXT, mots TEXT, modifie INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS i_seg ON segments(reunion, ordre);
CREATE TABLE IF NOT EXISTS personnes(id INTEGER PRIMARY KEY, nom TEXT UNIQUE, cree TEXT DEFAULT (date('now')));
CREATE TABLE IF NOT EXISTS empreintes(id INTEGER PRIMARY KEY, personne INTEGER, reunion TEXT, vecteur BLOB, secondes REAL);
CREATE VIRTUAL TABLE IF NOT EXISTS recherche USING fts5(texte, reunion UNINDEXED, segment UNINDEXED,
  tokenize='unicode61 remove_diacritics 2');
"""


def db():
    c = getattr(_local, "c", None)
    if c is None:
        c = _local.c = sqlite3.connect(DONNEES / "greffier.db", timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA secure_delete=ON")
        c.executescript(SCHEMA)
    return c


class transaction:
    def __enter__(self):
        db().execute("BEGIN IMMEDIATE")
        return db()

    def __exit__(self, typ, *_):
        db().execute("ROLLBACK" if typ else "COMMIT")


def un(q, *a):
    r = db().execute(q, a).fetchone()
    return dict(r) if r else None


def tous(q, *a):
    return [dict(r) for r in db().execute(q, a)]


def maj(rid, **k):
    db().execute(f"UPDATE reunions SET {', '.join(c + '=?' for c in k)} WHERE id=?", (*k.values(), rid))


# ---------- réglages ----------
DEFAUT = {"moteur": "local", "redacteur": "ollama", "ollama_url": "http://127.0.0.1:11434",
          "ollama_modele": "gemma4:12b", "ollama_contexte": 24576,
          "claude_cle": "", "claude_modele": "claude-sonnet-5-6",
          "mistral_cle": "", "mistral_modele": "mistral-medium-latest", "vocabulaire": "", "choix_fait": "",
          "micro_id": "", "micro_nom": ""}
CLES = ("claude_cle", "mistral_cle")
_fic = DONNEES / "reglages.json"


def reglages():
    r = dict(DEFAUT)
    if _fic.exists():
        r.update(json.loads(_fic.read_text("utf-8")))
    return r


def enregistre_reglages(n):
    r = reglages()
    for k, v in n.items():
        if k in DEFAUT and not (k in CLES and v is None):
            r[k] = int(v) if k == "ollama_contexte" else str(v).strip()
    _fic.write_text(json.dumps(r, ensure_ascii=False, indent=2), "utf-8")
    try:
        os.chmod(_fic, 0o600)
    except OSError:
        pass


def vocabulaire():
    """Une ligne = un terme, ou « mal entendu => bon terme »."""
    termes, regles = [], []
    for l in reglages()["vocabulaire"].splitlines():
        l = l.strip()
        if "=>" in l:
            a, b = (p.strip() for p in l.split("=>", 1))
            if a and b:
                regles.append((re.compile(r"(?<!\w)" + re.escape(a) + r"(?!\w)", re.I), b))
                termes.append(b)
        elif l:
            termes.append(l)
    return list(dict.fromkeys(termes)), regles


def corrige(texte, regles):
    for a, b in regles:
        texte = a.sub(lambda _: b, texte)
    return texte


# ---------- segments ----------
def remplace_segments(rid, segs):
    with transaction() as c:
        c.execute("DELETE FROM segments WHERE reunion=?", (rid,))
        c.execute("DELETE FROM recherche WHERE reunion=?", (rid,))
        for i, s in enumerate(segs, 1):
            k = c.execute("INSERT INTO segments(reunion,ordre,debut,fin,voix,texte,mots,modifie) VALUES(?,?,?,?,?,?,?,?)",
                          (rid, i, s["debut"], s["fin"], s["voix"], s["texte"],
                           json.dumps(s.get("mots") or [], ensure_ascii=False), s.get("modifie", 0))).lastrowid
            c.execute("INSERT INTO recherche VALUES(?,?,?)", (s["texte"], rid, k))


def segments(rid):
    l = tous("SELECT * FROM segments WHERE reunion=? ORDER BY ordre", rid)
    for s in l:
        s["mots"] = json.loads(s["mots"] or "[]")
    return l


def empreintes_connues():
    d = {}
    for r in tous("SELECT personne, vecteur FROM empreintes"):
        v = np.frombuffer(r["vecteur"], dtype=np.float32)
        if len(v) == 256:             # taille des empreintes du modèle actuel
            d.setdefault(r["personne"], []).append(v)
    return d


def sans_accent(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
