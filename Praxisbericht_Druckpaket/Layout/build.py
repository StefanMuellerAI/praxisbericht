#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Praxisbericht bauen:  Inhalt/*.md  ->  Ausgabe/
    Praxisbericht_Printausgabe_A4_NN-Seiten_CMYK_3mm-Beschnitt.pdf   (Druck: CMYK, 3 mm Beschnitt, FOGRA39)
    Praxisbericht_Downloadausgabe_A4_NN-Seiten_RGB.pdf               (Bildschirm: sRGB, ohne Beschnitt, klickbare Links)

Aufruf (aus dem Projektordner "printbericht"):
    .venv/bin/python Praxisbericht_Druckpaket/Layout/build.py

Ablauf: Markdown einlesen -> HTML-Seiten nach Vorlage setzen (stil.css) -> mit WeasyPrint zweimal rendern
(1. Lauf misst Texthöhen, 2. Lauf setzt Notizlinien/Titelgrößen passend) -> PDF druckfertig nachbearbeiten
(Seitenboxen, Ausgabebedingung FOGRA39) -> Prüfbericht ausgeben.
"""
import os
import sys

# WeasyPrint lädt Pango & Co. aus Homebrew; auf macOS muss der Suchpfad schon beim Prozessstart gesetzt sein.
if sys.platform == "darwin" and "/opt/homebrew/lib" not in os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", ""):
    os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = "/opt/homebrew/lib:" + os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")
    os.execv(sys.executable, [sys.executable] + sys.argv)

import argparse
import html
import io
import math
import re
import tempfile
from pathlib import Path

LAYOUT = Path(__file__).resolve().parent
PAKET = LAYOUT.parent
INHALT = PAKET / "Inhalt"
AUSGABE = PAKET / "Ausgabe"
LINKS = PAKET / "Links"
BILDER = PAKET.parent / "Bilder"      # Originalbilder des Nutzers (RGB); zweiter Suchort nach Links

PX2MM = 25.4 / 96
BESCHNITT_PT = 3 / 25.4 * 72

PINK = "device-cmyk(0 1 0.15 0)"
WEISS = "device-cmyk(0 0 0 0)"
K100 = "device-cmyk(0 0 0 1)"

MODUS = "print"                # "print" oder "download"; wird in baue() gesetzt
DOWNLOAD_PPI = 200             # Bildauflösung der Download-Fassung
DOWNLOAD_CSS = """
@page { bleed: 0; }
a { color: inherit; text-decoration: none; }
.qr a { display: block; width: 100%; height: 100%; }
"""
BILDCACHE = None               # temporärer Ordner für die nach sRGB gewandelten Bilder

SATZSPIEGEL_UNTEN = 267.0      # mm; Unterkante von Text und Notizlinien
NOTIZ_MAX = 6                  # höchstens so viele Notizlinien
NOTIZ_ABSTAND = 14.0           # mm Mindestabstand zwischen Text und Notizfeld

warnungen = []


def warne(text):
    if text not in warnungen:
        warnungen.append(text)


# --------------------------------------------------------------------------- Markdown einlesen

class Block:
    def __init__(self, titel=""):
        self.titel = titel
        self.kv = {}        # "- Schlüssel: Wert"
        self.punkte = []    # (Nummer oder None, Text) für Listenpunkte ohne Schlüssel
        self.absaetze = []
        self.teile = []     # Unterabschnitte
        self.folge = []     # alles in Dateireihenfolge: ("p", Text), ("li", Nummer, Text), ("kv", Schlüssel, Wert)

    def teil(self, *namen):
        for t in self.teile:
            if norm(t.titel) in namen:
                return t
        return None

    def alle(self, name):
        return [t for t in self.teile if norm(t.titel) == name]


def norm(s):
    return re.sub(r"\s+", " ", s.strip().lower())


KV = re.compile(r"^[-*]\s+([^:|]{1,40}?):\s+(.*)$")


def lies_md(pfad):
    quelltext = pfad.read_text(encoding="utf-8")
    roh = re.sub(r"<!--.*?-->", "", quelltext, flags=re.S)
    doc = Block()
    doc.datei = pfad.name
    # Kommentare der Form <!-- ENTWURF: … --> markieren Text, den der Nutzer noch bestätigen muss
    doc.entwuerfe = [re.sub(r"\s+", " ", e).strip() for e in re.findall(r"<!--\s*ENTWURF:(.*?)-->", quelltext, flags=re.S)]
    abschnitt = None
    akt = doc
    absatz = []

    def schliesse():
        if absatz:
            akt.absaetze.append("\n".join(absatz))
            akt.folge.append(("p", "\n".join(absatz)))
            absatz.clear()

    for zeile in roh.splitlines():
        z = zeile.strip()
        if not z:
            schliesse()
        elif z.startswith("### "):
            schliesse()
            akt = Block(z[4:].strip())
            (abschnitt or doc).teile.append(akt)
        elif z.startswith("## "):
            schliesse()
            abschnitt = akt = Block(z[3:].strip())
            doc.teile.append(akt)
        elif z.startswith("# "):
            schliesse()
            doc.titel = z[2:].strip()
        elif KV.match(z):
            schliesse()
            m = KV.match(z)
            akt.kv[norm(m.group(1))] = m.group(2).strip()
            akt.folge.append(("kv", norm(m.group(1)), m.group(2).strip(), re.sub(r"^[-*]\s+", "", z)))
        elif re.match(r"^\d+[.)]\s+", z):
            schliesse()
            m = re.match(r"^(\d+)[.)]\s+(.*)$", z)
            akt.punkte.append((m.group(1), m.group(2).strip()))
            akt.folge.append(("li", m.group(1), m.group(2).strip()))
        elif re.match(r"^[-*]\s+", z):
            schliesse()
            akt.punkte.append((None, re.sub(r"^[-*]\s+", "", z)))
            akt.folge.append(("li", None, re.sub(r"^[-*]\s+", "", z)))
        else:
            absatz.append(z)
    schliesse()
    fassungsschluessel(doc)
    return doc


def fassungsschluessel(block):
    """Schlüssel mit dem Zusatz „(Download)“ ersetzen in der Download-Fassung den gleichnamigen Schlüssel ohne Zusatz."""
    for k in [k for k in block.kv if k.endswith("(download)")]:
        wert = block.kv.pop(k)
        if MODUS == "download":
            block.kv[k[:-len("(download)")].strip()] = wert
    for t in block.teile:
        fassungsschluessel(t)


# --------------------------------------------------------------------------- Text -> HTML

def esc(s):
    s = s.replace("\u2011", "-").replace("\u2010", "-")      # geschützter Bindestrich aus kopierten Texten: fehlt in Montserrat
    return html.escape(s, quote=False).replace("&amp;nbsp;", "&nbsp;")


def attr(s):
    return html.escape(s, quote=True)


KOMPOSITUM = re.compile(r"(?<![\w&;/.])([A-Za-zÄÖÜäöüß0-9]+(?:-[A-Za-zÄÖÜäöüß0-9]+)+)(?![\w/])")


CMYK_WERT = re.compile(r"device-cmyk\(\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\)")
VERWEIS = re.compile(r"(https?://[^\s<*]+|www\.[^\s<*·]+|(?:[\w-]+\.)+[a-z]{2,}/[^\s<*·]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+)")
TAGS = re.compile(r"(<a\b.*?</a>|<[^>]+>)", re.S)
_wandler = None
_farben = {}


def nach_srgb():
    """Farbumrechnung Druck -> Bildschirm über das FOGRA39-Profil (relativ farbmetrisch, Tiefenkompensierung)."""
    global _wandler
    if _wandler is None:
        from PIL import ImageCms
        _wandler = ImageCms.buildTransform(
            ImageCms.getOpenProfile(str(LAYOUT / "FOGRA39L_coated.icc")), ImageCms.createProfile("sRGB"), "CMYK", "RGB",
            renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC, flags=ImageCms.Flags.BLACKPOINTCOMPENSATION)
    return _wandler


def bildschirmfarben(text):
    """Ersetzt jedes device-cmyk(...) in CSS/HTML durch den entsprechenden sRGB-Wert."""
    from PIL import Image, ImageCms

    def um(m):
        if m.group(0) not in _farben:
            px = Image.new("CMYK", (1, 1), tuple(round(float(v) * 255) for v in m.groups()))
            _farben[m.group(0)] = "#%02x%02x%02x" % ImageCms.applyTransform(px, nach_srgb()).getpixel((0, 0))
        return _farben[m.group(0)]
    return CMYK_WERT.sub(um, text)


def adresse_url(adresse):
    a = adresse.strip()
    if "@" in a and "://" not in a:
        return "mailto:" + a
    return a if re.match(r"^[a-z]+://", a) else "https://" + a


def link(inhalt, ziel):
    """Klickbarer Verweis – nur in der Download-Fassung. Das Druck-PDF bleibt frei von Verknüpfungen."""
    if MODUS != "download" or not ziel.strip():
        return inhalt
    return f'<a href="{attr(adresse_url(ziel))}">{inhalt}</a>'


def verlinke(s):
    """Macht ausgeschriebene Adressen (https://…, www.…, E-Mail) in bereits maskiertem Text anklickbar."""
    if MODUS != "download":
        return s

    def um(m):
        adresse, ende = m.group(0), ""
        while adresse and adresse[-1] in ".,;:)":
            adresse, ende = adresse[:-1], adresse[-1] + ende
        return link(adresse, adresse) + ende
    return VERWEIS.sub(um, s)


def ausserhalb_tags(s, fn):
    return "".join(teil if i % 2 else fn(teil) for i, teil in enumerate(TAGS.split(s)))


def fliess(s, komposita=True):
    """Fließtext: **fett**, Zeilenumbruch = neue Zeile; Zahl und %, Wörter mit Bindestrich bleiben zusammen."""
    s = verlinke(esc(s))
    if komposita:
        s = ausserhalb_tags(s, lambda teil: KOMPOSITUM.sub(r'<span class="nw">\1</span>', teil))
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(\d) (%|×)", "\\1\u00a0\\2", s)
    return s.replace("\n", "<br>")


_trennungen = None


def trenne(s):
    """Setzt weiche Trennstellen nach Layout/trennungen.txt (nur dort darf im Fließtext getrennt werden)."""
    global _trennungen
    if _trennungen is None:
        _trennungen = []
        datei = LAYOUT / "trennungen.txt"
        if datei.exists():
            for zeile in datei.read_text(encoding="utf-8").splitlines():
                w = zeile.split("#")[0].strip()
                if "-" in w:
                    _trennungen.append((re.compile(r"(?<![\wäöüÄÖÜß\u00ad])" + re.escape(w.replace("-", "")) + r"(?![\wäöüÄÖÜß\u00ad])"),
                                        w.replace("-", "\u00ad")))
    for muster, ersatz in _trennungen:
        s = muster.sub(ersatz, s)
    return s


def spaltentext(s):
    """Fließtext in den Textspalten: wie fliess(), zusätzlich mit Trennstellen aus der Trennliste."""
    return trenne(fliess(s))


def kurz(s):
    """Kurze Beschriftungen: ' / ' erzwingt einen Zeilenumbruch."""
    return re.sub(r"\s+/\s+", "<br>", esc(s))


def klebe(s):
    """Hält die letzten zwei Wörter zusammen (kein einzelnes Wort in der letzten Zeile)."""
    return re.sub(r"(\S) (\S+)$", "\\1\u00a0\\2", s.strip())


def zitat(s):
    s = s.strip().strip("„“”\"»«").strip()
    return "„" + s + "“"


def fluss(folge, fn=None, absatz=None):
    """Absätze und Aufzählungen in der Reihenfolge der Datei. Angaben („- Schlüssel: Wert“) am Anfang werden übersprungen;
    ein Listenpunkt mit Doppelpunkt, der erst nach dem Text kommt, gilt als normaler Aufzählungspunkt."""
    fn = fn or spaltentext
    out, liste, begonnen = "", [], False
    for e in list(folge) + [("ende",)]:
        if e[0] == "li" or (e[0] == "kv" and begonnen):
            liste.append(f"<li>{fn(e[2] if e[0] == 'li' else e[3])}</li>")
            begonnen = True
            continue
        if liste:
            out += "<ul>" + "".join(liste) + "</ul>"
            liste = []
        if e[0] == "p":
            out += (absatz(e[1]) if absatz else None) or f"<p>{fn(e[1])}</p>"
            begonnen = True
    return out


def absaetze(liste, fn=spaltentext):
    return "".join(f"<p>{fn(a)}</p>" for a in liste)


def teile(s, n=None):
    t = [x.strip() for x in s.split("|")]
    if n:
        t += [""] * (n - len(t))
    return t


def bild(name, breite_mm=None):
    """Pfad zum Bild. Druck: die CMYK-Datei aus Links. Download: nach sRGB gewandelt und auf Bildschirmauflösung verkleinert.
    Gesucht wird in Links, danach im Ordner Bilder neben dem Paket (RGB-Originale, gedacht für „Bild (Download)“)."""
    quelle = next((o / name for o in (LINKS, BILDER) if (o / name).is_file()), None)
    if quelle is None:
        warne(f"Bild „{name}“ fehlt (gesucht in Links und im Ordner Bilder).")
        return "../Links/" + name.replace(" ", "%20")
    if MODUS != "download":
        return quelle.as_uri()
    ziel = BILDCACHE / f"{quelle.stem}_{breite_mm or 0}.jpg"
    if not ziel.exists():
        from PIL import Image, ImageCms
        im = Image.open(quelle)
        if im.mode == "CMYK":
            im = ImageCms.applyTransform(im, nach_srgb())
        else:
            profil = im.info.get("icc_profile")
            im = im.convert("RGB")
            if profil:                      # z. B. Adobe RGB -> sRGB, sonst wirken die Farben am Bildschirm flau
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(profil)), ImageCms.createProfile("sRGB"), outputMode="RGB")
        if breite_mm:
            px = round(breite_mm / 25.4 * DOWNLOAD_PPI)
            if im.width > px:
                im = im.resize((px, round(im.height * px / im.width)), Image.LANCZOS)
        im.save(ziel, "JPEG", quality=88, optimize=True)
    return ziel.as_uri()


_signet = None


def signet():
    global _signet
    if _signet is None:
        svg = (PAKET / "Logo" / "Signet_Offen_Schwarz_RGB.svg").read_text(encoding="utf-8")
        d = re.search(r'<path d="([^"]+)"', svg).group(1)
        _signet = f'<svg class="signet" viewBox="291.6 216 398.8 550"><path d="{d}" fill="{K100}"/></svg>'
    return _signet


def qr(adresse):
    import segno
    url = adresse.strip()
    if not re.match(r"^[a-z]+://", url):
        url = "https://" + url
    matrix = [list(r) for r in segno.make(url, error="m", micro=False).matrix]
    n = len(matrix)
    d = []
    for y, reihe in enumerate(matrix):
        x = 0
        while x < n:
            if reihe[x]:
                x0 = x
                while x < n and reihe[x]:
                    x += 1
                d.append(f"M{x0} {y}h{x - x0}v1h-{x - x0}z")
            else:
                x += 1
    return f'<div class="qr">{link(f'<svg viewBox="0 0 {n} {n}"><path d="{"".join(d)}" fill="{K100}"/></svg>', url)}</div>'


def pfeil(pink=False, klasse=""):
    return (f'<svg class="pfeil {klasse}" viewBox="0 0 9 3.25">'
            f'<path d="M0 1.275H6.25V1.975H0ZM5.75 0L9 1.625L5.75 3.25Z" fill="{PINK if pink else WEISS}"/></svg>')


def messpunkt(n, name):
    return f'<div class="m" id="m{n}-{name}"></div>'


# --------------------------------------------------------------------------- Seitenrahmen

def kopf(ctx, kapitel=""):
    knr = f'<span class="knr">{esc(kapitel)}</span>' if kapitel else ""
    return f'<div class="kopf">{esc(ctx["kopfzeile"])}{knr}</div>'


def fuss(ctx, n, nur_nr=False):
    extra = " nur-nr" if nur_nr else ""
    nr = f'<span class="nr">{n}</span>'
    firma = f'<span class="firma">{esc(ctx["fusszeile"])}</span>'
    if n % 2 == 0:
        return f'<div class="fuss links{extra}">{nr}{firma}</div>'
    return f'<div class="fuss rechts{extra}">{firma}{nr}</div>'


def seite(n, klasse, inhalt, lesezeichen=None):
    bm = f' data-bm="{attr(lesezeichen)}"' if lesezeichen else ""
    return f'<section class="page {klasse}" id="seite{n}"{bm}><div class="blatt">{inhalt}</div></section>'


# --------------------------------------------------------------------------- Vorlagen

def v_titelseite(doc, ctx):
    def render(n, fit):
        k = doc.kv
        return seite(n, "titel", f'''
<img class="bild" src="{bild(k.get("bild", "nine_cmyk.jpg"), 97)}" alt="">
<div class="dach sperr"><i></i><span>{kurz(k.get("dachzeile", ""))}</span></div>
{signet()}
<h1>{kurz(doc.titel)}</h1>
<div class="unter">{kurz(k.get("untertitel", ""))}</div>
<div class="anreisser">{"<br>".join(fliess(a) for a in doc.absaetze)}</div>
<div class="abbinder"><div><b>{esc(k.get("autor", ""))}</b><br>{esc(k.get("firma", ""))}</div><div>{link(esc(k.get("website", "")), k.get("website", ""))}</div></div>
''', "Titel")
    return [dict(render=render)]


def terminbox(t):
    return (f'<div class="tt"><div class="t1">{esc(t.kv.get("überschrift", ""))}</div>'
            f'<div class="t2">{link(esc(t.kv.get("adresse", "")), t.kv.get("adresse", ""))}</div>'
            f'<div class="t3">{esc(t.kv.get("hinweis", ""))}</div></div>')


def v_vorbemerkung(doc, ctx):
    def render(n, fit):
        termin = doc.teil("termin")
        schluss = doc.teil("schluss")
        box = am_rand = ""
        if termin and norm(termin.kv.get("platz", "")) == "rand":      # kleiner Terminkasten unten in der Randspalte
            am_rand = (f'<div class="randtermin">{qr(termin.kv["adresse"])}<div class="rt1">{esc(termin.kv.get("überschrift", ""))}</div>'
                       f'<div class="rt2">{link(esc(termin.kv.get("adresse", "")), termin.kv.get("adresse", ""))}</div>'
                       f'<div class="rt3">{esc(termin.kv.get("hinweis", ""))}</div></div>')
        elif termin:
            box = f'<div class="terminbox">{qr(termin.kv["adresse"])}{terminbox(termin)}</div>'
        ende = f'<div class="schluss">{absaetze(schluss.absaetze)}</div>' if schluss else ""
        return seite(n, "vorbem", f'''
{kopf(ctx)}
<h1>{esc(doc.titel)}</h1>
<div class="satz">
  <div class="rand"><div class="lab sperr">Lesezeit</div><div class="wert">{esc(doc.kv.get("lesezeit", ""))}</div></div>
  <div class="text">{fluss(doc.folge)}{box}{ende}{messpunkt(n, "ende")}</div>
</div>
{am_rand}
{fuss(ctx, n)}''', doc.titel)

    def pruefe(n, mp):
        y = mp.get("ende")
        if y and y > 270:
            warne(f"Seite {n} ({doc.datei}): Text reicht bis {y:.0f} mm, Platz ist bis 270 mm. Bitte um etwa {y - 270:.0f} mm kürzen.")
    return [dict(render=render, pruefe=pruefe)]


def quelle(s):
    """Fußnote; in der Download-Fassung wird die Adresse am Ende anklickbar (auch ohne www. oder https://)."""
    s = fliess(s, False)
    m = re.search(r"(?:^|(?<=\s))((?:[\w-]+\.)+[a-z]{2,}/\S+)$", s) if MODUS == "download" else None
    return s[:m.start(1)] + link(m.group(1), m.group(1)) if m and "<" not in m.group(1) else s


def v_zahlenseite(doc, ctx):
    def wert(t, schluessel="wert", quelle="quelle"):
        ref = f'<span class="ref">{esc(t.kv[quelle])}</span>' if t.kv.get(quelle) else ""
        return f'<div class="wert">{esc(t.kv.get(schluessel, ""))}{ref}</div>'

    def render(n, fit):
        k = doc.kv
        dach = f'<div class="dach sperr">{esc(k["dachzeile"])}</div>' if k.get("dachzeile") else ""
        zeilen = ""
        for z in doc.alle("zahl"):
            zusatz = f'<div class="zusatz">{esc(z.kv["zusatz"])}</div>' if z.kv.get("zusatz") else ""
            zeilen += (f'<div class="zrow"><div class="zw">{zusatz}{wert(z)}</div><div class="zt">'
                       f'<div class="studie">{fliess(z.kv.get("studie", ""))}</div>'
                       f'<div class="lesart">{fliess(z.kv.get("lesart", ""))}</div></div></div>')
        vgl, fazit, quellen = doc.teil("vergleich"), doc.teil("fazit"), doc.teil("quellen")
        box = ""
        if vgl:
            v = vgl.kv
            box = f'''<div class="zbox gross"><div class="vgl">
<div class="sp l">{wert(vgl, "wert links", "quelle links")}<div class="vt">{fliess(v.get("text links", ""))}</div></div>
<div class="sp r">{wert(vgl, "wert rechts", "quelle rechts")}<div class="vt">{fliess(v.get("text rechts", ""))}</div></div></div>
<div class="hinweis">{fliess(v.get("hinweis", ""))}</div>'''
            if fazit:
                box += f'<div class="kern">{fliess(klebe(fazit.kv.get("kernaussage", "")))}</div>'
                if fazit.kv.get("lesart"):
                    box += f'<div class="lesart">{fliess(klebe(fazit.kv["lesart"]))}</div>'
            box += "</div>"
        elif fazit:
            box = f'<div class="zbox klein"><div class="kern">{fliess(klebe(fazit.kv.get("kernaussage", "")))}</div></div>'
        fn = ""
        if quellen:
            fn = '<div class="fn">' + "".join(f"<p><b>{nr}</b> {quelle(t)}</p>" for nr, t in quellen.punkte)
            fn += absaetze(quellen.absaetze, lambda a: fliess(a, False)) + "</div>"
        return seite(n, "zahlen" + (" mit-dach" if dach else ""), f'''
{kopf(ctx)}
<div class="satz">{dach}<h1>{esc(doc.titel)}</h1>
<div class="intro">{"<br>".join(fliess(klebe(a)) for a in doc.absaetze)}</div>
<div class="legende">{esc(k.get("legende", ""))}</div>
{zeilen}{box}{fn}{messpunkt(n, "ende")}</div>
{fuss(ctx, n)}''', doc.titel)

    def pruefe(n, mp):
        y = mp.get("ende")
        if y and y > 275:
            warne(f"Seite {n} ({doc.datei}): Inhalt reicht bis {y:.0f} mm und läuft in die Fußzeile (Grenze 275 mm). Bitte kürzen.")
    return [dict(render=render, pruefe=pruefe)]


# ----- Infografiken „Auf einen Blick“ ------------------------------------------------------------

def g_treppe(t, n):
    s = [kurz(t.kv.get(f"stufe {i}", "")) for i in range(1, 5)]
    return ("treppe", f'''<div class="stufen"><div class="st">
<div class="kasten s1"><span>{s[0]}</span></div><div class="kasten s2"><span>{s[1]}</span></div>
<div class="kasten strich s3"><span>{s[2]}</span></div><div class="kasten s4"><span>{s[3]}</span></div></div></div>''')


KETTEN = {
    # Klasse, Pfeile ja/nein, Kastenstil je Zeile ("" weiß, "p" pink, "pf" pink gefüllt), pinke Pfeile, pinke Zeilenbeschriftung
    "werkzeug-ketten":     dict(klasse="werkzeug", pfeile=True,  stil=[["", "", ""], ["pf", "p", ""]], ppink=[[0, 0], [1, 0]], lpink=[0, 1]),
    "richtung-und-zahl":   dict(klasse="richtung", pfeile=False, stil=[["", ""], ["p", "p"]],          ppink=[[], []],         lpink=[0, 1]),
    "ferrari-und-fahrrad": dict(klasse="ferrari",  pfeile=True,  stil=[["p", ""], ["", ""]],           ppink=[[1], [0]],       lpink=[0, 0]),
}


def g_ketten(t, n, name):
    cfg = KETTEN[name]
    out = ""
    for z in (1, 2):
        kaesten = teile(t.kv.get(f"zeile {z} kästen", ""))
        stil = cfg["stil"][z - 1]
        pp = cfg["ppink"][z - 1]
        reihe = ""
        for i, text in enumerate(kaesten):
            if i and cfg["pfeile"]:
                reihe += pfeil(bool(pp[i - 1]) if i - 1 < len(pp) else False)
            reihe += f'<div class="kasten {stil[i] if i < len(stil) else ""}"><span>{kurz(text)}</span></div>'
        lab = f'<div class="zl{" tp" if cfg["lpink"][z - 1] else ""}">{kurz(t.kv.get(f"zeile {z}", ""))}</div>'
        out += f'<div class="zeile">{lab}{reihe}<div class="hin">{kurz(t.kv.get(f"zeile {z} hinweis", ""))}</div></div>'
    return ("ketten " + cfg["klasse"], out)


def g_raster(t, n):
    a = teile(t.kv.get("zeile 1 werte", ""))
    b = teile(t.kv.get("zeile 2 werte", ""))
    r1 = "".join(f'<div class="kasten"><span>{esc(x)}</span></div>' for x in a)
    r2 = "".join(f'<div class="kasten{" p" if i >= len(a) or a[i] != x else ""}"><span>{esc(x)}</span></div>' for i, x in enumerate(b))
    return ("raster", f'<div class="zeile"><div class="zl">{kurz(t.kv.get("zeile 1", ""))}</div>{r1}</div>'
                      f'<div class="zeile"><div class="zl tp">{kurz(t.kv.get("zeile 2", ""))}</div>{r2}</div>')


def g_seminar(t, n):
    p = [esc(t.kv.get(f"punkt {i}", "")) for i in range(1, 5)]
    punkte = "".join(f'<circle cx="{x}" cy="{y}" r="1.7" fill="{PINK}"/>' for x, y in ((36, 6.9), (78, 7.6), (120, 8.3), (158, 8.9)))
    return ("kurve", f'''
<div class="lb tp" style="left:20mm;top:0">{p[0]}</div><div class="lb tp" style="left:62mm;top:0">{p[1]}</div>
<div class="lb tp" style="left:101mm;top:0">{p[2]}</div><div class="lb tp" style="right:0.2mm;top:0">{p[3]}</div>
<svg style="top:7.045mm" viewBox="0 0 166 39">
<path d="M2 36L164 36" fill="none" stroke="{WEISS}" stroke-width="0.3"/>
<path d="M4 6C28 8 44 30 162 33" fill="none" stroke="{WEISS}" stroke-width="0.5" stroke-dasharray="1.8 1.3"/>
<path d="M4 6C40 7 100 8 162 9" fill="none" stroke="{PINK}" stroke-width="0.8"/>{punkte}</svg>
<div class="lb med" style="left:70mm;top:27mm">{esc(t.kv.get("kurve", ""))}</div>
<div class="lb" style="left:0;top:47mm">{esc(t.kv.get("achse links", ""))}</div>
<div class="lb" style="right:0;top:47mm">{esc(t.kv.get("achse rechts", ""))}</div>
<div class="m" id="m{n}-dia" style="position:absolute;top:52mm"></div>''')


def g_hype(t, n):
    return ("kurve", f'''
<div class="lb" style="left:20mm;top:0">{esc(t.kv.get("gipfel", ""))}</div>
<div class="lb" style="right:6mm;top:5mm">{esc(t.kv.get("anstieg", ""))}</div>
<svg style="top:6.045mm" viewBox="0 0 166 39">
<path d="M2 34L164 34" fill="none" stroke="{WEISS}" stroke-width="0.3"/>
<path d="M4 30C18 30 26 5 42 5C58 5 60 30 80 30C112 30 134 22 162 6" fill="none" stroke="{PINK}" stroke-width="0.8"/></svg>
<div class="lb tp" style="left:70mm;top:28mm">{esc(t.kv.get("tal", ""))}</div>
<div class="lb med" style="left:0;top:45mm">{esc(t.kv.get("achse", ""))}</div>
<div class="m" id="m{n}-dia" style="position:absolute;top:50mm"></div>''')


def g_filter(t, n):
    ein = "".join(f'<div class="kasten"><span>{kurz(t.kv[f"eingang {i}"])}</span></div>' for i in range(1, 6) if t.kv.get(f"eingang {i}"))
    return ("filter", f'''<div class="fl"><div class="reihe"><div class="ein">{ein}</div>{pfeil(False, "rein")}
<div class="kasten pf mitte"><span>{kurz(t.kv.get("mitte", ""))}</span></div>{pfeil()}
<div class="aus"><div class="kasten p"><span>{kurz(t.kv.get("ausgang 1", ""))}</span></div><div class="kasten"><span>{kurz(t.kv.get("ausgang 2", ""))}</span></div></div>
</div></div>''')


def g_schatten(t, n):
    k = [kurz(t.kv.get(f"kasten {i}", "")) for i in range(1, 5)]
    return ("schatten", f'''<div class="zeile"><div class="kasten"><span>{k[0]}</span></div>{pfeil()}<div class="kasten p"><span>{k[1]}</span></div>{pfeil(True)}
<div class="kasten p breit"><span>{k[2]}</span></div>{pfeil()}<div class="kasten"><span>{k[3]}</span></div></div>
<div class="klammer">{kurz(t.kv.get("klammer", ""))}</div>''')


def g_felder(t, n):
    stark = t.kv.get("hervorgehoben", "").strip()
    f = []
    for i in range(1, 5):
        titel, text = teile(t.kv.get(f"feld {i}", ""), 2)[:2]
        f.append(f'<div class="kasten{" stark" if stark == str(i) else ""}"><span><b>{esc(titel)}</b>{esc(text)}</span></div>')
    return ("felder", f'<div class="zeile">{f[0]}{f[1]}</div><div class="zeile">{f[2]}{f[3]}</div>')


GRAFIKEN = {
    "treppe": g_treppe,
    "aufgaben-raster": g_raster,
    "seminar-kurve": g_seminar,
    "filter": g_filter,
    "schatten-kette": g_schatten,
    "hype-kurve": g_hype,
    "vier-felder": g_felder,
}
for _name in KETTEN:
    GRAFIKEN[_name] = (lambda t, n, _n=_name: g_ketten(t, n, _n))


def abschnitt(t, art, n, doc, ctx, zusatz=""):
    """Abschnitt mit Randtitel links und Text rechts (Absätze und Aufzählungen). Ein Absatz „PLATZHALTER: …“ wird zum gestrichelten Kasten."""
    def platzhalter(a):
        if not a.upper().startswith("PLATZHALTER:"):
            return None
        ctx["platzhalter"].append(f"Seite {n} ({doc.datei}), Abschnitt „{t.titel}“")
        return (f'<div class="platzhalter"><div class="pl sperr">Platzhalter</div>'
                f'<div class="pt">{fliess(a.split(":", 1)[1].strip())}</div></div>')
    return (f'<div class="absch {art}"><div class="lab sperr">{esc(t.titel)}</div>'
            f'<div class="absatz">{fluss(t.folge, absatz=platzhalter)}{zusatz}</div></div>')


def art(i):
    """Farbe der Abschnittslinie nach Reihenfolge: erster Abschnitt pink, zweiter petrol, weitere neutral."""
    return ("wahrheit", "loesung")[i] if i < 2 else "neutral"


def g_abstand(t, n):
    k = t.kv
    return ("kurve", f'''
<svg style="top:3mm;height:54mm" viewBox="0 0 166 54">
<path d="M2 50L164 50M80.6 49V51M134 49V51" fill="none" stroke="{WEISS}" stroke-width="0.3"/>
<path d="M80.6 33.1L134 33.1" fill="none" stroke="{WEISS}" stroke-width="0.5"/>
<circle cx="80.6" cy="33.1" r="1.2" fill="{WEISS}"/>
<path d="M4 44C48 43 96 36 134 5" fill="none" stroke="{PINK}" stroke-width="0.8"/>
<path d="M136.5 5H139.5M138 5V33.1M136.5 33.1H139.5" fill="none" stroke="{PINK}" stroke-width="0.4" stroke-dasharray="1.2 1"/></svg>
<div class="lb tp" style="right:38mm;top:2.6mm">{esc(k.get("kurve oben", ""))}</div>
<div class="lb" style="left:84mm;top:38.6mm">{esc(k.get("kurve unten", ""))}</div>
<div class="lb tp" style="left:141mm;top:17mm">{kurz(k.get("abstand", ""))}</div>
<div class="lb med" style="left:60.6mm;width:40mm;text-align:center;top:55.5mm">{esc(k.get("achse links", ""))}</div>
<div class="lb med" style="left:114mm;width:40mm;text-align:center;top:55.5mm">{esc(k.get("achse rechts", ""))}</div>
<div class="lb med kl" style="left:0;top:65mm">{esc(k.get("unterzeile", ""))}</div>
<div class="m" id="m{n}-dia" style="position:absolute;top:71mm"></div>''')


GRAFIKEN["abstand"] = g_abstand


# Schriftgrade der Kapitel-Textseite, je nach Textmenge; die letzte Stufe ist die Grenze dessen, was eine Seite fasst
STUFEN = [("", "11,3 pt"), ("mittel", "10,6 pt"), ("kompakt", "10 pt"), ("kompakt eng", "10 pt mit engerem Zeilenabstand")]


def v_kapitel(doc, ctx):
    nummer = doc.kv.get("nummer", "")
    gelb = norm(doc.kv.get("farbe", "")) == "gelb"
    blick = doc.teil("auf einen blick")
    zit = doc.teil("zitat")
    einstieg = doc.teil("einstieg")
    check = doc.teil("selbstcheck")
    termin = doc.teil("termin")
    rest = [t for t in doc.teile if t not in (blick, zit, einstieg, check, termin)]
    lesezeichen = (f"{nummer} · " if nummer else "") + re.sub(r"\s+/\s+", " ", doc.titel)   # „ / “ im Titel = Zeilenumbruch, im Lesezeichen Leerzeichen
    # Einstieg auf der Auftaktseite (links unter der Überschrift) oder auf der Textseite: Vorgabe aus 00_Allgemein.md, je Kapitel überschreibbar
    einstieg_links = norm(doc.kv.get("einstieg", ctx["kapitel_einstieg"])) in ("auftaktseite", "links")
    zustand = {}

    def auftakt(n, fit):
        dia = ""
        if blick:
            name = norm(blick.kv.get("grafik", ""))
            if name in GRAFIKEN:
                klasse, inhalt = GRAFIKEN[name](blick, n)
                cap = f'<div class="cap">{fliess(blick.kv["bildunterschrift"])}</div>' if blick.kv.get("bildunterschrift") else ""
                ende = "" if "kurve" in klasse else messpunkt(n, "dia")
                dia = (f'<div class="blick-lab sperr">{esc(blick.titel)}</div>'
                       f'<div class="dia {klasse}">{inhalt}{cap}{ende}</div>')
            else:
                warne(f"{doc.datei}: Grafik „{blick.kv.get('grafik', '')}“ kennt die Vorlage nicht. Möglich: {', '.join(sorted(GRAFIKEN))}.")
        z = ""
        if zit and zit.absaetze:
            z = f'<div class="zitat" id="m{n}-zitat">{fliess(klebe(zitat(" ".join(zit.absaetze))))}</div>'
        links = ""
        if einstieg and einstieg_links:
            links = f'<div class="alead">{fluss(einstieg.folge, lambda a: fliess(klebe(a)))}</div>{messpunkt(n, "lead")}'
        wort = "" if nummer.isdigit() else " wort"
        dach = doc.kv.get("dachzeile", ctx["kapitel_dachzeile"] if nummer.isdigit() else "")
        kdach = f'<div class="kdach{wort}">{esc(dach)}</div>' if dach else ""
        return seite(n, "auftakt " + ("gelb" if gelb else "dunkel"), f'''
{kdach}<div class="num{wort}">{esc(nummer)}</div>
<div class="h1w"><h1 class="{"lang" if fit.get("lang") else ""}">{kurz(doc.titel)}</h1>{messpunkt(n, "h1")}{links}</div>
{dia}{z}
{fuss(ctx, n, nur_nr=True)}''', lesezeichen)

    def auftakt_fit(n, mp, bisher):
        hoehe = mp.get("h1", 86) - 86
        return {"lang": bool(bisher.get("lang")) or hoehe > 2.5 * 16.6}          # mehr als zwei Zeilen in 42 pt -> 36 pt

    def auftakt_pruefe(n, mp):
        if mp.get("h1", 0) - 86 > 3.2 * 14.8:
            warne(f"Seite {n} ({doc.datei}): Die Überschrift braucht mehr als drei Zeilen. Bitte kürzen.")
        if mp.get("lead") and mp.get("zitat") and mp["lead"] + 8 > mp["zitat"]:
            warne(f"Seite {n} ({doc.datei}): Einstieg und Zitat kommen sich zu nahe (Einstieg endet bei {mp['lead']:.0f} mm, "
                  f"Zitat beginnt bei {mp['zitat']:.0f} mm). Einstieg oder Zitat kürzen.")
        if mp.get("dia") and mp.get("zitat") and mp["dia"] + 5 > mp["zitat"]:
            warne(f"Seite {n} ({doc.datei}): Grafik und Zitat kommen sich zu nahe (Grafik endet bei {mp['dia']:.0f} mm, "
                  f"Zitat beginnt bei {mp['zitat']:.0f} mm). Zitat oder Bildunterschrift kürzen.")

    def textseite(n, fit):
        lead = ""
        if einstieg and not einstieg_links:
            lead = f'<div class="lead">{fluss(einstieg.folge, lambda a: fliess(klebe(a)))}</div>'
        abschnitte = ""
        for i, teil in enumerate(rest):
            box = ""
            if termin and i == len(rest) - 1:             # Terminkasten mit QR-Code unter dem letzten Abschnitt
                box = f'<div class="terminbox">{qr(termin.kv["adresse"])}{terminbox(termin)}</div>'
            abschnitte += abschnitt(teil, art(i), n, doc, ctx, box)
        selbstcheck = ""
        if check and check.absaetze:
            selbstcheck = (f'<div class="selbstcheck" id="m{n}-check"><div class="lab sperr">{esc(check.titel)}</div><div class="aussage">'
                           f'<div class="t">{fliess(klebe(" ".join(check.absaetze)))}</div>'
                           f'<div class="kreuz"><i></i>{esc(check.kv.get("kästchen", ctx["kreuztext"]))}</div></div></div>')
        notizen = ""
        if fit.get("linien", 0) >= 2:
            notizen = (f'<div class="notizen" id="m{n}-notiz" style="bottom:{297 - fit["unten"]:.2f}mm">'
                       f'<div class="lab sperr">{esc(ctx["notizfeld"])}</div><div class="linien">{"<i></i>" * fit["linien"]}</div></div>')
        return seite(n, "textseite " + STUFEN[fit.get("stufe", 0)][0], f'''
{kopf(ctx, nummer)}
<div class="satz">{lead}{abschnitte}{messpunkt(n, "ende")}</div>
{notizen}{selbstcheck}
{fuss(ctx, n)}''')

    def unten(mp):
        """Unterkante für Text und Notizfeld: der Satzspiegel, oder 6 mm über dem Selbstcheck."""
        return mp["check"] - 6 if "check" in mp else SATZSPIEGEL_UNTEN

    def text_fit(n, mp, bisher):
        stufe = bisher.get("stufe", 0)
        if mp.get("ende", 0) > unten(mp) + 0.5 and stufe < len(STUFEN) - 1:
            return {"stufe": stufe + 1, "linien": 0, "unten": unten(mp)}        # passt nicht: nächstkleinerer Schriftgrad
        zustand["stufe"] = stufe
        frei = unten(mp) - NOTIZ_ABSTAND - mp.get("ende", 0) - 10.41       # 10,41 mm = Kopf des Notizfelds mit erster Linie
        return {"stufe": stufe, "unten": unten(mp),
                "linien": max(0, min(NOTIZ_MAX, math.floor(frei / 9.657) + 1)) if ctx["notizfeld"] else 0}

    def text_pruefe(n, mp):
        ende, grenze = mp.get("ende", 0), unten(mp)
        if zustand.get("stufe"):
            ctx["hinweise"].append(f"Seite {n} ({doc.datei}): Der Text ist für 11,3 pt zu lang und deshalb in {STUFEN[zustand['stufe']][1]} gesetzt.")
        if ende > grenze + 0.5:
            warne(f"Seite {n} ({doc.datei}): Der Text reicht bis {ende:.0f} mm, Platz ist bis {grenze:.0f} mm. "
                  f"Bitte um etwa {ende - grenze:.0f} mm kürzen.")

    return [dict(render=auftakt, fit=auftakt_fit, pruefe=auftakt_pruefe),
            dict(render=textseite, fit=text_fit, pruefe=text_pruefe)]


def v_abschluss(doc, ctx):
    def render(n, fit):
        seitentext = fluss(doc.folge)
        gesetzt = None
        for i, t in enumerate(doc.teile):
            name = norm(t.titel)
            danach = doc.teile[i + 1] if i + 1 < len(doc.teile) else None
            schritte = [(k, v) for k, v in t.kv.items() if k.startswith("schritt")]
            if name == "termin":
                if t is not gesetzt:                         # Termin ohne Abschnitt davor: eigener Block
                    seitentext += (f'<div class="angebot"><div class="an-l"><p class="adr">{esc(t.kv.get("überschrift", ""))} '
                              f'<b>{link(esc(t.kv.get("adresse", "")), t.kv.get("adresse", ""))}</b></p></div>'
                              f'<div class="an-r">{qr(t.kv["adresse"])}</div></div>')
            elif schritte:
                if t.kv.get("einleitung"):
                    seitentext += f'<p class="ueber">{fliess(t.kv["einleitung"])}</p>'
                seitentext += f'<div class="weg-lab sperr">{esc(t.titel)}</div><div class="weg">'
                for nr, (_, v) in enumerate(schritte, 1):
                    titel, text = teile(v, 2)[:2]
                    seitentext += (f'<div class="schritt"><div class="sn">{nr}</div><div class="stt">{kurz(titel)}</div>'
                              f'<div class="stx">{kurz(text)}</div></div>')
                seitentext += "</div>"
            elif name == "auswertung":                      # Stufen des Selbstchecks: "- 0–2: Text"
                seitentext += '<div class="stufen">' + "".join(
                    f'<div class="stufe"><div class="sn">{esc(k)}</div><div class="stx">{fliess(v)}</div></div>' for k, v in t.kv.items())
                seitentext += "</div>" + fluss(t.folge)
            elif danach is not None and norm(danach.titel) == "termin":
                # Termin steht direkt dahinter: Überschrift und Aufzählung über die volle Breite,
                # die Absätze nach der Aufzählung und die Adresse links neben dem QR-Code
                gesetzt = danach
                schnitt = max((i + 1 for i, e in enumerate(t.folge) if e[0] == "li"), default=0)
                adresse = (f'<p class="adr">{esc(danach.kv.get("überschrift", ""))} '
                           f'<b>{link(esc(danach.kv.get("adresse", "")), danach.kv.get("adresse", ""))}</b></p>')
                seitentext += (f'<h2>{esc(t.titel)}</h2>{fluss(t.folge[:schnitt])}<div class="angebot"><div class="an-l">'
                          f'{fluss(t.folge[schnitt:])}{adresse}</div><div class="an-r">{qr(danach.kv["adresse"])}</div></div>')
            else:
                seitentext += f"<h2>{esc(t.titel)}</h2>{fluss(t.folge)}"
        return seite(n, "abschluss pink", f'''
<div class="satz"><h1>{esc(doc.titel)}</h1>{seitentext}{messpunkt(n, "ende")}</div>
{fuss(ctx, n, nur_nr=True)}''', doc.titel)

    def pruefe(n, mp):
        y = mp.get("ende")
        if y and y > 272:
            warne(f"Seite {n} ({doc.datei}): Der Inhalt reicht bis {y:.0f} mm und läuft in die Fußzeile (Grenze 272 mm). Bitte kürzen.")
    return [dict(render=render, pruefe=pruefe)]


def v_auftaktseite(doc, ctx):
    """Nur die dunkle Auftaktseite eines Kapitels (großes Wort, Überschrift, Grafik, Zitat), ohne Textseite."""
    return v_kapitel(doc, ctx)[:1]


def v_bildtermin(doc, ctx):
    """Foto oben, darunter auf Pink: Überschrift, Text und Termin mit QR-Code."""
    def render(n, fit):
        k, termin = doc.kv, doc.teil("termin")
        lage = AUSSCHNITT.get(norm(k.get("bildausschnitt", "mitte")), k.get("bildausschnitt", "50% 50%"))
        t = ""
        if termin:
            t = (f'<p class="adr">{esc(termin.kv.get("überschrift", ""))}'
                 f'<b>{link(esc(termin.kv.get("adresse", "")), termin.kv.get("adresse", ""))}</b></p>')
        return seite(n, "bildtermin pink", f'''
<img class="bild" src="{bild(k.get("bild", ""), 216)}" style="object-position:{lage}" alt="">
<div class="feld"><div class="tx"><h1>{esc(doc.titel)}</h1>{absaetze(doc.absaetze)}{t}{messpunkt(n, "ende")}</div>
{qr(termin.kv["adresse"]) if termin else ""}</div>
{fuss(ctx, n, nur_nr=True)}''', doc.titel)

    def pruefe(n, mp):
        y = mp.get("ende")
        if y and y > 272:
            warne(f"Seite {n} ({doc.datei}): Der Text reicht bis {y:.0f} mm und läuft in die Fußzeile (Grenze 272 mm). Bitte kürzen.")
    return [dict(render=render, pruefe=pruefe)]


def v_themenseite(doc, ctx):
    """Textseite mit Dachzeile, Überschrift, Einstieg, Abschnitten mit Randtitel und optionalem Fazit-Kasten."""
    def render(n, fit):
        dach = f'<div class="dach sperr">{esc(doc.kv["dachzeile"])}</div>' if doc.kv.get("dachzeile") else ""
        lead = f'<div class="lead">{absaetze(doc.absaetze, lambda a: fliess(klebe(a)))}</div>' if doc.absaetze else ""
        abschnitte = kasten = ""
        vgl, fazit = doc.teil("vergleich"), doc.teil("fazit")
        kern = fliess(klebe(fazit.kv.get("kernaussage", " ".join(fazit.absaetze)))) if fazit else ""
        for teil in doc.teile:
            if teil not in (vgl, fazit):
                abschnitte += abschnitt(teil, "wahrheit", n, doc, ctx)
        if vgl:
            v = vgl.kv
            kasten = f'''<div class="zbox gross"><div class="vgl">
<div class="sp l"><div class="wert">{esc(v.get("wert links", ""))}</div><div class="vt">{fliess(v.get("text links", ""))}</div></div>
<div class="sp r"><div class="wert">{esc(v.get("wert rechts", ""))}</div><div class="vt">{fliess(v.get("text rechts", ""))}</div></div></div>
{f'<div class="hinweis">{fliess(v["hinweis"])}</div>' if v.get("hinweis") else ""}{f'<div class="kern">{kern}</div>' if kern else ""}</div>'''
        elif fazit:
            kasten = f'<div class="zbox klein"><div class="kern">{kern}</div></div>'
        return seite(n, "thema", f'''
{kopf(ctx)}
<div class="satz">{dach}<h1>{esc(doc.titel)}</h1>{lead}{abschnitte}{kasten}{messpunkt(n, "ende")}</div>
{fuss(ctx, n)}''', doc.titel)

    def pruefe(n, mp):
        y = mp.get("ende")
        if y and y > 272:
            warne(f"Seite {n} ({doc.datei}): Inhalt reicht bis {y:.0f} mm und läuft in die Fußzeile (Grenze 272 mm). Bitte kürzen.")
    return [dict(render=render, pruefe=pruefe)]


AUSSCHNITT = {"oben": "50% 0%", "mitte": "50% 50%", "unten": "50% 100%"}


def v_bildseite(doc, ctx):
    def render(n, fit):
        z = doc.teil("zitat")
        text = fliess(klebe(zitat(" ".join(z.absaetze)))) if z else ""
        return seite(n, "bildseite dunkel", f'''
<img class="bild" src="{bild(doc.kv.get("bild", ""), 216)}" style="object-position:{AUSSCHNITT.get(norm(doc.kv.get("bildausschnitt", "mitte")), doc.kv.get("bildausschnitt", "50% 50%"))}" alt="">
<div class="unten" id="m{n}-zitat"><div class="zitat">{text}</div><div class="quelle">{esc(doc.kv.get("quelle", ""))}</div></div>''')

    def pruefe(n, mp):
        y = mp.get("zitat")
        if y and y < 257:
            warne(f"Seite {n} ({doc.datei}): Das Zitat ist zu lang und ragt ins Foto. Bitte kürzen.")
    return [dict(render=render, pruefe=pruefe)]


def v_team(doc, ctx):
    def render(n, fit):
        team, brief = doc.teil("team"), doc.teil("brief")
        leute = ""
        if team:
            for k, v in team.kv.items():
                name, rolle, datei = teile(v, 3)[:3]
                leute += (f'<div class="mensch"><img src="{bild(datei, 44)}" alt=""><div class="name">{esc(name)}</div>'
                          f'<div class="rolle">{esc(rolle)}</div></div>')
        brief_html = ""
        if brief:
            li, re_ = brief.teil("linke spalte"), brief.teil("rechte spalte")
            sig = f'<div class="sig">{esc(brief.kv["unterschrift"])}</div>' if brief.kv.get("unterschrift") else ""
            brief_html = (f'<div class="brief-h">{esc(brief.kv.get("überschrift", ""))}</div><div class="brief">'
                          f'<div class="sp">{absaetze(li.absaetze) if li else ""}{messpunkt(n, "links")}</div>'
                          f'<div class="sp">{absaetze(re_.absaetze) if re_ else ""}{sig}{messpunkt(n, "rechts")}</div></div>')
        medien = ""
        for t in doc.teile:
            if t not in (team, brief):
                zeilen = "<br>".join(esc(z).replace(" · ", " <i>·</i> ") for a in t.absaetze for z in a.split("\n"))
                medien += f'<div class="sp"><div class="ml">{esc(t.titel)}</div><div class="mi">{zeilen}</div></div>'
        return seite(n, "team", f'''
{kopf(ctx)}
<h1>{esc(doc.titel)}</h1>
<div class="leute">{leute}</div>
{brief_html}
<div class="medien">{medien}</div>
{fuss(ctx, n)}''', doc.titel)

    def pruefe(n, mp):
        y = max(mp.get("links", 0), mp.get("rechts", 0))
        if y > 219:
            warne(f"Seite {n} ({doc.datei}): Der Brieftext reicht bis {y:.0f} mm und stößt an den Block darunter (ab 222 mm). Bitte kürzen.")
    return [dict(render=render, pruefe=pruefe)]


def v_rueckseite(doc, ctx):
    def render(n, fit):
        termin, imp = doc.teil("termin"), doc.teil("impressum")
        t = ""
        if termin:
            t = (f'{qr(termin.kv["adresse"])}<div class="tt">{esc(termin.kv.get("überschrift", ""))}'
                 f'<b>{link(esc(termin.kv.get("adresse", "")), termin.kv.get("adresse", ""))}</b></div>')
        i = ""
        if imp:
            zeilen = "".join(f"<div>{verlinke(esc(v))}</div>" for k, v in imp.kv.items() if k.startswith("zeile"))
            i = (f'<div class="impressum"><div><div class="firma">{esc(imp.kv.get("firma", ""))}</div>{zeilen}</div>'
                 f'<div>{esc(imp.kv.get("stand", ""))}</div></div>')
        return seite(n, "rueck", f'{signet()}<h1>{kurz(doc.titel)}</h1>{t}{i}', re.sub(r"\s+/\s+", " ", doc.titel))
    return [dict(render=render)]


VORLAGEN = {
    "titelseite": v_titelseite,
    "vorbemerkung": v_vorbemerkung,
    "zahlenseite": v_zahlenseite,
    "kapitel": v_kapitel,
    "abschluss": v_abschluss,
    "themenseite": v_themenseite,
    "auftaktseite": v_auftaktseite,
    "bild-termin": v_bildtermin,
    "bildseite": v_bildseite,
    "team": v_team,
    "rückseite": v_rueckseite,
    "rueckseite": v_rueckseite,
}


# --------------------------------------------------------------------------- Rendern

def dokument(seiten, ctx, fits):
    koerper = "".join(s["render"](n, fits.get(n, {})) for n, s in enumerate(seiten, 1))
    stil = '<link rel="stylesheet" href="stil.css">'
    if MODUS == "download":       # dieselbe Vorlage, aber Bildschirmfarben statt Druckfarben und kein Beschnitt
        stil = "<style>" + bildschirmfarben((LAYOUT / "stil.css").read_text(encoding="utf-8") + DOWNLOAD_CSS) + "</style>"
        koerper = bildschirmfarben(koerper)
    return (f'<!doctype html><html lang="de"><head><meta charset="utf-8"><title>{esc(ctx["pdf_titel"])}</title>'
            f'<meta name="author" content="{attr(ctx["pdf_autor"])}">{stil}</head>'
            f"<body>{koerper}</body></html>")


def rendere(seiten, ctx, fits):
    from weasyprint import HTML
    ctx["platzhalter"] = []
    doc = HTML(string=dokument(seiten, ctx, fits), base_url=str(LAYOUT) + "/").render()
    punkte = {}
    for i, p in enumerate(doc.pages, 1):
        for name, pos in p.anchors.items():
            y = pos[1]
            m = re.match(r"^m(\d+)-(.+)$", name)
            if m:
                if int(m.group(1)) != i:
                    warne(f"Seite {m.group(1)}: Der Inhalt ist zu lang und läuft über die Seite hinaus. Bitte kürzen.")
                punkte.setdefault(int(m.group(1)), {})[m.group(2)] = y * PX2MM
    return doc, punkte


# --------------------------------------------------------------------------- PDF druckfertig machen und prüfen

def druckfertig(quelle, ziel, ctx):
    import pikepdf
    from pikepdf import Name, Array, Dictionary, Stream
    pdf = pikepdf.open(quelle)
    for page in pdf.pages:
        mb = [float(v) for v in page.obj.MediaBox]
        dx, dy = -mb[0], -mb[1]
        if abs(dx) > 0.001 or abs(dy) > 0.001:          # Ursprung auf 0/0 legen wie im Original-Druck-PDF
            page.contents_add(Stream(pdf, f"q 1 0 0 1 {dx:.4f} {dy:.4f} cm\n".encode()), prepend=True)
            page.contents_add(Stream(pdf, b"\nQ\n"))
        w, h = mb[2] - mb[0], mb[3] - mb[1]
        voll = Array([0, 0, round(w, 3), round(h, 3)])
        page.obj.MediaBox = voll
        page.obj.CropBox = voll
        page.obj.BleedBox = voll
        page.obj.TrimBox = Array([round(BESCHNITT_PT, 3), round(BESCHNITT_PT, 3), round(w - BESCHNITT_PT, 3), round(h - BESCHNITT_PT, 3)])
        if "/ArtBox" in page.obj:
            del page.obj["/ArtBox"]
        if "/Annots" in page.obj:
            del page.obj["/Annots"]
    icc = Stream(pdf, (LAYOUT / "FOGRA39L_coated.icc").read_bytes())
    icc["/N"] = 4
    pdf.Root.OutputIntents = Array([pdf.make_indirect(Dictionary(
        Type=Name.OutputIntent, S=Name.GTS_PDFX, OutputConditionIdentifier="FOGRA39",
        OutputCondition="Offset, glaenzend/matt gestrichen (ISO 12647-2:2004)",
        RegistryName="http://www.color.org", Info="Coated FOGRA39 (ISO 12647-2:2004)",
        DestOutputProfile=pdf.make_indirect(icc)))])
    pdf.Root.Lang = "de"
    with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
        meta["dc:title"] = ctx["pdf_titel"]
        meta["dc:creator"] = [ctx["pdf_autor"]]
        meta["pdf:Trapped"] = "False"
    pdf.docinfo = pdf.make_indirect(Dictionary(Title=ctx["pdf_titel"], Author=ctx["pdf_autor"], Trapped=Name.False_))
    pdf.remove_unreferenced_resources()
    pdf.save(ziel, force_version="1.6")
    pdf.close()


def bildschirmfertig(quelle, ziel, ctx):
    """Download-Fassung: Metadaten setzen, für schnelles Öffnen im Browser linearisieren. Links bleiben erhalten."""
    import pikepdf
    from pikepdf import Dictionary
    pdf = pikepdf.open(quelle)
    pdf.Root.Lang = "de"
    with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
        meta["dc:title"] = ctx["pdf_titel"]
        meta["dc:creator"] = [ctx["pdf_autor"]]
    pdf.docinfo = pdf.make_indirect(Dictionary(Title=ctx["pdf_titel"], Author=ctx["pdf_autor"]))
    for page in pdf.pages:                      # Link-Rechtecke normalisieren, doppelte Verknüpfungen entfernen
        gesehen, behalten = set(), []
        for a in page.obj.get("/Annots", []):
            if a.get("/Subtype") == "/Link":
                x0, y0, x1, y1 = (float(v) for v in a.Rect)
                a.Rect = pikepdf.Array([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)])
                marke = (tuple(round(float(v), 1) for v in a.Rect), str(a.get("/A", {}).get("/URI", "")))
                if marke in gesehen:
                    continue
                gesehen.add(marke)
            behalten.append(a)
        if "/Annots" in page.obj:
            page.obj.Annots = pikepdf.Array(behalten)
    pdf.remove_unreferenced_resources()
    pdf.save(ziel, linearize=True)
    pdf.close()


def pruefe_pdf(pfad, download=False):
    """Technische Kontrolle des fertigen PDFs. Liefert (Zeilen für den Bericht, Fehler, Seitenzahl)."""
    import pikepdf
    pdf = pikepdf.open(pfad)
    fehler, schriften, bilder, links = [], set(), 0, 0
    soll = "/DeviceRGB" if download else "/DeviceCMYK"
    fremd_op = ("k", "K") if download else ("rg", "RG", "g", "G")
    for nr, page in enumerate(pdf.pages, 1):
        res = page.obj.get("/Resources", {})
        for f in (res.get("/Font", {}) or {}).values():
            name = str(f.get("/BaseFont", "?")).lstrip("/").split("+")[-1]
            schriften.add(name)
            desc = f.get("/DescendantFonts", [f])[0].get("/FontDescriptor", {})
            if not any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                fehler.append(f"Seite {nr}: Schrift {name} ist nicht eingebettet.")
        for x in (res.get("/XObject", {}) or {}).values():
            if x.get("/Subtype") == "/Image":
                bilder += 1
                if str(x.get("/ColorSpace")) != soll:
                    fehler.append(f"Seite {nr}: Bild liegt nicht in {soll[7:]} vor ({x.get('/ColorSpace')}).")
                if "/SMask" in x:
                    fehler.append(f"Seite {nr}: Bild mit Transparenz.")
        for gs in (res.get("/ExtGState", {}) or {}).values():
            for k in ("/CA", "/ca"):
                if k in gs and float(gs[k]) < 0.999:
                    fehler.append(f"Seite {nr}: Transparenz ({k} = {float(gs[k]):.2f}).")
        for operanden, op in pikepdf.parse_content_stream(page):
            o = str(op)
            if o in fremd_op:
                fehler.append(f"Seite {nr}: Farbe außerhalb von {soll[7:]} (Operator {o}).")
                break
            if o in ("cs", "CS") and str(operanden[0]) != soll:
                fehler.append(f"Seite {nr}: Farbraum {operanden[0]} statt {soll[7:]}.")
                break
        for a in page.obj.get("/Annots", []):
            if a.get("/Subtype") == "/Link":
                links += 1
    fremd = sorted(s for s in schriften if not re.match(r"^(Mont|Bree)", s))
    if fremd:
        fehler.append("Fremde Schrift im PDF: " + ", ".join(fremd) + " – vermutlich ein Zeichen, das Montserrat/Bree Serif nicht enthält.")
    p1 = pdf.pages[0].obj
    mb = [float(v) for v in p1.MediaBox]
    tb = [float(v) for v in p1.get("/TrimBox", p1.MediaBox)]
    mm = lambda pt: pt / 72 * 25.4
    zeilen = [
        f"Seiten:        {len(pdf.pages)}",
        f"Format:        {mm(tb[2] - tb[0]):.0f} × {mm(tb[3] - tb[1]):.0f} mm, " + ("ohne Beschnitt" if download else f"Beschnitt {mm(tb[0] - mb[0]):.0f} mm umlaufend"),
        f"Schriften:     {', '.join(sorted(schriften))} (eingebettet)",
        f"Bilder:        {bilder}" + ("" if any("Bild" in f for f in fehler) else f", alle {soll[7:]}"),
    ]
    if download:
        if mm(mb[2] - mb[0]) > 210.5 or "/OutputIntents" in pdf.Root:
            fehler.append("Download-Fassung enthält Beschnitt oder eine Druck-Ausgabebedingung.")
        zeilen += [f"Farben:        nur RGB (sRGB, aus den Druckfarben über FOGRA39 umgerechnet)",
                   f"Links:         {links} klickbar",
                   f"Dateigröße:    {Path(pfad).stat().st_size / 1e6:.1f} MB"]
    else:
        if links:
            fehler.append(f"Druck-PDF enthält {links} Verknüpfungen.")
        zeilen.append(f"Farben:        nur CMYK, Ausgabebedingung {pdf.Root.OutputIntents[0].OutputConditionIdentifier}")
    n = len(pdf.pages)
    pdf.close()
    return zeilen, fehler, n


def flatterrand(pfad, ctx):
    """Sucht im Fließtext Zeilen, die weit vor dem Rand enden, weil ein langes Wort nicht mehr passte."""
    try:
        import pymupdf
    except ImportError:
        return
    mm = lambda pt: (pt - BESCHNITT_PT) / 72 * 25.4
    for nr, page in enumerate(pymupdf.open(pfad), 1):
        zeilen = []
        for block in page.get_text("dict")["blocks"]:
            for l in block.get("lines", []):
                sp = [s for s in l["spans"] if s["text"].strip()]
                if sp and abs(sp[0]["size"] - 11.3) < 0.05 and sp[0]["font"].endswith("Mont"):
                    zeilen.append((mm(sp[0]["origin"][1]), mm(sp[0]["origin"][0]), mm(sp[-1]["bbox"][2]),
                                   "".join(s["text"] for s in sp).strip()))
        zeilen.sort()
        for (y, x, xr, text), (y2, x2, _, text2) in zip(zeilen, zeilen[1:]):
            wort = re.match(r"[A-Za-zÄÖÜäöüß]{11,}", text2)
            frei = x + 126 - xr
            if abs(x - 62) < 0.5 and abs(x2 - x) < 0.5 and 5.8 < y2 - y < 6.8 and frei > 20 and wort and not text.endswith("‐") and len(text2.split()) > 1:
                ctx["hinweise"].append(f"Seite {nr}: Zeile endet {frei:.0f} mm vor dem Rand, weil „{wort.group()}“ nicht mehr passte. "
                                       f"Falls das unruhig wirkt: Trennstelle in Layout/trennungen.txt eintragen.")


# --------------------------------------------------------------------------- Hauptprogramm

def baue(modus, dateien, zielordner):
    """Baut eine Fassung ("print" oder "download") und liefert Pfad, Prüfbericht, Fehler, Warnungen, Hinweise, Platzhalter."""
    global MODUS, BILDCACHE
    MODUS = modus
    warnungen.clear()
    docs = [lies_md(p) for p in dateien]
    ctx = dict(kopfzeile="", fusszeile="", pdf_titel="Praxisbericht", pdf_autor="", notizfeld="Notizen", kreuztext="Trifft auf uns zu",
               kapitel_dachzeile="", kapitel_einstieg="textseite",
               platzhalter=[], hinweise=[])
    entwuerfe = [f"{doc.datei}: {e}" for doc in docs for e in doc.entwuerfe]
    seiten = []
    unbekannt = []
    for doc in docs:
        vorlage = norm(doc.kv.get("vorlage", ""))
        if vorlage == "allgemein":
            ctx["kopfzeile"] = doc.kv.get("kopfzeile", "")
            ctx["fusszeile"] = doc.kv.get("fußzeile", doc.kv.get("fusszeile", ""))
            ctx["pdf_titel"] = doc.kv.get("pdf-titel", ctx["kopfzeile"])
            ctx["pdf_autor"] = doc.kv.get("pdf-autor", "")
            ctx["notizfeld"] = doc.kv.get("notizfeld", "Notizen")
            ctx["kreuztext"] = doc.kv.get("selbstcheck-kästchen", ctx["kreuztext"])
            ctx["kapitel_dachzeile"] = doc.kv.get("kapitel-dachzeile", "")
            ctx["kapitel_einstieg"] = doc.kv.get("kapitel-einstieg", "Textseite")
            if norm(ctx["notizfeld"]) in ("aus", "nein", "ohne", "-"):
                ctx["notizfeld"] = ""
        elif vorlage in VORLAGEN:
            for s in VORLAGEN[vorlage](doc, ctx):
                s["datei"] = doc.datei
                seiten.append(s)
        else:
            unbekannt.append(f"{doc.datei}: Vorlage „{doc.kv.get('vorlage', '')}“ unbekannt – Datei übersprungen. Möglich: {', '.join(sorted(VORLAGEN))}.")

    with tempfile.TemporaryDirectory() as tmp:
        BILDCACHE = Path(tmp)
        # Rendern, messen, anpassen (Notizlinien, Titelgröße, Schriftgrad) – so oft, bis sich nichts mehr ändert
        fits = {}
        for _ in range(6):
            warnungen.clear()
            ctx["hinweise"] = []
            doc, punkte = rendere(seiten, ctx, fits)
            neu = {n: s["fit"](n, punkte.get(n, {}), fits.get(n, {})) for n, s in enumerate(seiten, 1) if s.get("fit")}
            if neu == fits:
                break
            fits = neu
        for n, s in enumerate(seiten, 1):
            if s.get("pruefe"):
                s["pruefe"](n, punkte.get(n, {}))
        for u in unbekannt:
            warne(u)
        if len(doc.pages) != len(seiten):
            warne(f"Es sind {len(doc.pages)} PDF-Seiten entstanden, erwartet waren {len(seiten)} – Inhalt läuft irgendwo über eine Seite hinaus.")
        n = len(doc.pages)
        if modus == "download":
            ziel = zielordner / f"Praxisbericht_Downloadausgabe_A4_{n}-Seiten_RGB.pdf"
        else:
            ziel = zielordner / f"Praxisbericht_Printausgabe_A4_{n}-Seiten_CMYK_3mm-Beschnitt.pdf"
        for alt in zielordner.glob(re.sub(r"_\d+-Seiten", "_*-Seiten", ziel.name)):
            if alt != ziel:
                alt.unlink()                    # ältere Ausgabe mit anderer Seitenzahl, damit nur der aktuelle Stand im Ordner liegt
        roh = Path(tmp) / "roh.pdf"
        doc.write_pdf(str(roh))
        (bildschirmfertig if modus == "download" else druckfertig)(roh, ziel, ctx)
    bericht, fehler, n = pruefe_pdf(ziel, download=(modus == "download"))
    if modus == "print":
        flatterrand(ziel, ctx)
        if n % 4:
            warne(f"{n} Seiten sind nicht durch 4 teilbar – für Rückendrahtheftung muss die Seitenzahl ein Vielfaches von 4 sein.")
    return dict(ziel=ziel, bericht=bericht, fehler=fehler, warnungen=list(warnungen), hinweise=ctx["hinweise"], platzhalter=ctx["platzhalter"],
                entwuerfe=entwuerfe)


def main():
    ap = argparse.ArgumentParser(description="Baut den Praxisbericht aus den Markdown-Dateien in Inhalt/: Druck-PDF und Download-PDF.")
    ap.add_argument("--fassung", choices=("beide", "print", "download"), default="beide", help="welche Ausgabe gebaut wird (Standard: beide)")
    ap.add_argument("--ausgabe", help="anderer Zielordner (Standard: Ausgabe/)")
    ap.add_argument("--inhalt", help="anderer Ordner mit den Markdown-Dateien (Standard: Inhalt/), z. B. für Tests")
    args = ap.parse_args()

    inhalt = Path(args.inhalt) if args.inhalt else INHALT
    dateien = sorted(p for p in inhalt.glob("*.md") if not p.name.startswith("_"))
    if not dateien:
        sys.exit(f"Keine Markdown-Dateien in {inhalt} gefunden.")
    zielordner = Path(args.ausgabe) if args.ausgabe else AUSGABE
    zielordner.mkdir(parents=True, exist_ok=True)

    ergebnisse = [baue(m, dateien, zielordner) for m in (("print", "download") if args.fassung == "beide" else (args.fassung,))]

    print("\nPRAXISBERICHT GEBAUT")
    for e in ergebnisse:
        print(f"\n{'DOWNLOAD-PDF' if 'Download' in e['ziel'].name else 'DRUCK-PDF'}")
        print(f"Datei:         {e['ziel']}")
        for z in e["bericht"]:
            print(z)

    def sammle(schluessel):
        alle = []
        for e in ergebnisse:
            alle += [x for x in e[schluessel] if x not in alle]
        return alle
    fehler, warn, platzhalter = sammle("fehler"), sammle("warnungen"), sammle("platzhalter") + sammle("entwuerfe")
    for titel, liste in (("TECHNISCHE FEHLER", fehler), ("WARNUNGEN", warn), ("HINWEISE", sammle("hinweise")),
                         ("NOCH OFFEN: PLATZHALTER", sammle("platzhalter")), ("NOCH OFFEN: ENTWÜRFE ZU BESTÄTIGEN", sammle("entwuerfe"))):
        if liste:
            print(f"\n{titel}")
            for x in liste:
                print("  - " + x)
    if fehler or warn:
        print("\nERGEBNIS: NICHT fertig – bitte die Punkte oben beheben und neu bauen.")
    elif platzhalter:
        print("\nERGEBNIS: technisch in Ordnung, inhaltlich noch offen (Platzhalter oder unbestätigte Entwürfe).")
    else:
        print("\nERGEBNIS: fertig.")
    sys.exit(1 if fehler or warn else 0)


if __name__ == "__main__":
    main()
