"""Export Word du compte rendu."""
import io
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ENCRE, GRIS = RGBColor(0x15, 0x32, 0x4A), RGBColor(0x5B, 0x6B, 0x78)


def hms(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()


def date_fr(d):
    try:
        a, m, j = (int(x) for x in d.split("-"))
        return f"{'1er' if j == 1 else j} {MOIS[m - 1]} {a}"
    except (ValueError, IndexError):
        return d


def _fond(cellule, couleur):
    e = OxmlElement("w:shd")
    e.set(qn("w:val"), "clear"); e.set(qn("w:color"), "auto"); e.set(qn("w:fill"), couleur)
    cellule._tc.get_or_add_tcPr().append(e)


def document(reunion, rapport, participants, segs, noms, avec_transcription):
    d = Document()
    s = d.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2.2)
    s.top_margin = s.bottom_margin = Cm(2)
    n = d.styles["Normal"]
    n.font.name, n.font.size = "Calibri", Pt(11)
    n.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    n.paragraph_format.space_after = Pt(6)
    for nom, t in (("Title", 22), ("Heading 1", 15), ("Heading 2", 12)):
        st = d.styles[nom]
        st.font.name, st.font.size, st.font.color.rgb, st.font.bold = "Calibri", Pt(t), ENCRE, True
        rf = st.element.get_or_add_rPr().get_or_add_rFonts()
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            rf.attrib.pop(qn(a), None)
    debuts = {x["ordre"]: x["debut"] for x in segs}

    def ref(r):
        t = [hms(debuts[i]) for i in r if i in debuts]
        return f"  [{', '.join(t)}]" if t else ""

    def para(texte, refs=(), style=None, gras=""):
        p = d.add_paragraph(style=style)
        if gras:
            p.add_run(gras).bold = True
        p.add_run(texte)
        if ref(refs):
            r = p.add_run(ref(refs)); r.font.size = Pt(9); r.font.color.rgb = GRIS
        return p

    def tableau(entetes, lignes, largeurs):
        t = d.add_table(rows=1, cols=len(entetes), style="Table Grid")
        t.alignment, t.autofit = WD_TABLE_ALIGNMENT.CENTER, False
        for c, h in zip(t.rows[0].cells, entetes):
            c.text = ""; c.paragraphs[0].add_run(h).bold = True; _fond(c, "DCE7EE")
        e = OxmlElement("w:tblHeader"); e.set(qn("w:val"), "true")
        t.rows[0]._tr.get_or_add_trPr().append(e)
        for l in lignes:
            for c, v in zip(t.add_row().cells, l):
                c.text = v or "À préciser"
        for col, w in zip(t.columns, largeurs):
            col.width = Cm(w)
        for r in t.rows:
            for c, w in zip(r.cells, largeurs):
                c.width = Cm(w)
                for p in c.paragraphs:
                    p.paragraph_format.space_after = Pt(2)
        d.add_paragraph().paragraph_format.space_after = Pt(2)

    d.add_paragraph((rapport or {}).get("titre") or reunion["titre"], style="Title")
    para(f"{date_fr(reunion['date'])}, durée {hms(reunion['duree'])}", gras="Date : ")
    para(", ".join(participants), gras="Participants : ")
    if rapport:
        d.add_heading("Résumé", 1); para(rapport["resume"])
        if rapport["decisions"]:
            d.add_heading("Décisions", 1)
            for x in rapport["decisions"]:
                para(x["decision"] + (" (à confirmer)" if x["statut"] == "à confirmer" else ""), x["refs"], "List Bullet")
        if rapport["actions"]:
            d.add_heading("Actions", 1)
            tableau(["Action", "Responsable", "Échéance"],
                    [[x["action"] + ref(x["refs"]), x["responsable"], x["echeance"]] for x in rapport["actions"]], [9.4, 3.6, 3.6])
        if rapport["echeances"]:
            d.add_heading("Dates à retenir", 1)
            for x in rapport["echeances"]:
                para(x["quoi"], x["refs"], "List Bullet", x["date"] + " : ")
        if rapport["sujets"]:
            d.add_heading("Sujets abordés", 1)
            for x in rapport["sujets"]:
                d.add_heading(x["titre"], 2); para(x["synthese"], x["refs"])
                for p in x["positions"]:
                    para(p["argument"], p["refs"], "List Bullet", f"{p['qui']} ({p['avis']}) : ")
        for cle, titre in (("adhesions", "Points d'adhésion"), ("rejets", "Réserves et rejets")):
            if rapport[cle]:
                d.add_heading(titre, 1)
                for x in rapport[cle]:
                    t = x["point"] + (f". Motif : {x['motif']}" if x.get("motif") else "")
                    para(t, x["refs"], "List Bullet", x["qui"] + " : " if x["qui"] else "")
        if rapport["questions_ouvertes"]:
            d.add_heading("Questions ouvertes", 1)
            for x in rapport["questions_ouvertes"]:
                para(x["question"], x["refs"], "List Bullet")
        p = para("Compte rendu préparé automatiquement à partir de l'enregistrement. Les repères entre crochets renvoient au moment correspondant.")
        p.runs[0].italic = True; p.runs[0].font.color.rgb = GRIS; p.runs[0].font.size = Pt(9)
    if avec_transcription:
        if rapport:
            d.add_page_break()
        d.add_heading("Transcription", 1)
        for x in segs:
            p = d.add_paragraph()
            r = p.add_run(f"{hms(x['debut'])}  "); r.font.color.rgb = GRIS; r.font.size = Pt(9)
            p.add_run(noms.get(x["voix"], "?") + " : ").bold = True
            p.add_run(x["texte"])
    b = io.BytesIO(); d.save(b)
    return b.getvalue()
