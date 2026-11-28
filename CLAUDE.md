# Praxisbericht „Hässliche Wahrheiten“ – Arbeitsanweisung

Leadmagnet der StefanAI Solutions GmbH: Download und Printausgabe (A4, 32 Seiten, Rückendrahtheftung).
Der Nutzer pflegt die Inhalte selbst in Markdown. Claude baut daraus auf Zuruf das Druck-PDF und das Download-PDF und verantwortet das Layout.

## Ordner

```
Praxisbericht_Druckpaket/
  Inhalt/     Texte als Markdown, eine Datei pro Abschnitt. Gehört dem Nutzer. _ANLEITUNG.md erklärt die Schreibregeln.
  Layout/     build.py (Markdown -> PDF), stil.css (alle Maße/Farben), trennungen.txt, FOGRA39L_coated.icc,
              bild_cmyk.py (RGB-Original -> druckfähiges CMYK-JPEG für Links, begrenzt auf 300 % Farbauftrag)
  Ausgabe/    die gebauten PDFs: Printausgabe (CMYK, Beschnitt) und Downloadausgabe (sRGB, Links); bei jedem Build überschrieben
  Links/, Logo/, Document fonts/   Bilder (CMYK-JPEG), Signet, Schriften
  Praxisbericht_Printausgabe_…pdf, .idml, LIESMICH.txt   Original-Stand vom 26.11.2026, Referenz, nicht verändern
Praxisbericht_Druckpaket.zip   Originalpaket, nicht verändern
Bilder/       RGB-Originale des Nutzers (Cover, Porträts, Signet); Quelle für „Bild (Download)“ und neue Druckbilder
Archiv/       ältere Stände (Inhalt, PDFs, Vorlage), z. B. der 28-Seiten-Stand vom 26.11.2026
Vorschlaege_Meta-Frames.md   Vorschläge nach den Baulig-Meta-Frames; als Entwurf umgesetzt am 26.11.2026
.venv/        Python-Umgebung für den Build
```

## Bauen

```bash
.venv/bin/python Praxisbericht_Druckpaket/Layout/build.py
```

Baut beide Fassungen (`--fassung print|download` für nur eine). Der Bericht am Ende nennt Fehler, Warnungen (Text zu lang, Seitenzahl nicht durch 4 teilbar, fehlende Bilder, unbekannte Grafik),
Hinweise (unruhiger Flatterrand), offene Platzhalter und unbestätigte Entwürfe (`<!-- ENTWURF: … -->` in den Markdown-Dateien).
Exit-Code 1 heißt: nicht fertig.

Wenn der Nutzer „bau neu“ sagt:

1. Build ausführen, Bericht lesen.
2. Layoutprobleme selbst lösen (Trennstelle ergänzen, Vorlage anpassen). Inhaltliche Kürzungen nicht eigenmächtig vornehmen,
   sondern mit Seite und Millimetern zurückmelden und einen Kürzungsvorschlag machen.
3. Geänderte Seiten ansehen: `pdftoppm -r 80 -png -f N -l N <pdf> <ziel>` in den Scratchpad rendern und prüfen.
4. Ergebnis melden: Pfad des PDFs, Warnungen, offene Platzhalter.

Fehlt `.venv`: `uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r Praxisbericht_Druckpaket/Layout/requirements.txt`
(braucht Pango aus Homebrew; build.py setzt den Bibliothekspfad selbst).

## Was die Vorlage festlegt und nicht aufgeweicht werden darf

- Nur CMYK: Farben in stil.css ausschließlich als `device-cmyk()`. In SVG kein `currentColor` (wird RGB), Farbwert direkt ins Attribut.
- Farbfelder: Pink 0/100/15/0, Tiefschwarz 50/40/40/100 (Flächen), Schwarz 0/0/0/100 (Text), Petrol 86/45/38/45, Gelb 0/8/100/0.
- Schriften nur Montserrat (Regular, Medium, SemiBold, Bold) und Bree Serif Regular aus `Document fonts`. Kein Kursiv vorhanden.
  Bree Serif hat keinen Trennstrich U+2010, deshalb in Bree-Texten nie trennen.
- 3 mm Beschnitt, Ausgabebedingung FOGRA39, keine Transparenzen, keine Link-Annotationen. build.py prüft das nach jedem Build.
- Die Maße in stil.css sind am Original-PDF auf rund 0,1 mm abgeglichen. Bei Änderungen an einer Stelle die Nachbarn mitprüfen.

## Wie Inhalt und Vorlage zusammenhängen

- Jede Markdown-Datei nennt in `- Vorlage:` ihren Seitentyp: Allgemein, Titelseite, Vorbemerkung, Zahlenseite, Kapitel (Auftakt + Textseite),
  Auftaktseite (nur die dunkle Seite), Bild-Termin (Foto mit CTA), Themenseite, Abschluss, Bildseite, Team, Rückseite.
  Reihenfolge im Heft = Sortierung der Dateinamen. Kapitel beginnen auf einer linken Seite; neue Seiten deshalb paarweise einfügen.
- Kapitel-Auftakt: Über der Nummer steht die Dachzeile aus `00_Allgemein.md` (`Kapitel-Dachzeile`, derzeit „Hässliche Wahrheit“);
  ein Kapitel kann sie mit `- Dachzeile:` überschreiben (Bonus) oder weglassen (Halbzeit).
- Vorbemerkung: Fließtext mit Aufzählungen, wegen der Länge in 10 pt gesetzt. `- Platz: Rand` im Baustein Termin setzt den QR-Code klein in die Randspalte.
  Das Foto mit Zitat (Bildseite) steht auf Seite 3 direkt daneben; die Zahlenseiten stehen hinten nebeneinander (S. 28/29).
- Selbstcheck: `## Selbstcheck` in einem Kapitel setzt unten auf der Textseite einen Kasten zum Ankreuzen; das Notizfeld füllt nur noch
  den Platz darüber. Die Auswertung steht auf der Abschluss-Seite (`## Auswertung`).
- Infografiken „Auf einen Blick“: seit 28.11.2026 auf Wunsch des Nutzers von den zehn Kapitelseiten entfernt (er überlegt sich etwas Neues);
  nur die Halbzeit-Seite hat noch eine. Die Bausteine bleiben in der Vorlage: Die Datei nennt `- Grafik: <Name>` und liefert nur Beschriftungen. Form und Farben stehen in build.py
  (`g_*`-Funktionen, `KETTEN`) und stil.css (`.dia.*`). Neue Grafik = neue `g_`-Funktion plus CSS, in `GRAFIKEN` eintragen.
- Silbentrennung nur über `Layout/trennungen.txt` (weiche Trennstellen). Die Trennautomatik bleibt aus, weil das deutsche
  pyphen-Wörterbuch Fehler macht („Mita-rbeitenden“). Wörter mit Bindestrich bleiben im Fließtext zusammen.
- Der Build rendert in Runden, bis sich nichts mehr ändert: messen, dann Notizlinien, Titelgröße und Schriftgrad der Textseite anpassen
  (11,3 pt -> 10,6 pt -> 10 pt -> 10 pt mit 14,4 pt Zeilenabstand, `STUFEN` in build.py; die letzte Stufe ist die Grenze, darüber hinaus
  hilft nur Kürzen). Der Einstieg aller Kapitel steht seit 28.11.2026 links auf der Auftaktseite (`Kapitel-Einstieg: Auftaktseite` in `00_Allgemein.md`;
  je Kapitel mit `- Einstieg: Textseite` umkehrbar).
  Jede Seite steckt in einem `inline-block` (`.blatt`), damit zu langer Text nicht auf die Folgeseite wandert.

## Downloadausgabe

Gleiche Vorlage, gleicher Umbruch wie der Druck. build.py ändert nur: kein Beschnitt, jedes `device-cmyk()` wird über das
FOGRA39-Profil nach sRGB umgerechnet (`bildschirmfarben`), Bilder werden nach sRGB gewandelt und auf 200 ppi verkleinert,
Adressen werden zu Links (`link`, `verlinke`, `quelle`). Schlüssel mit Zusatz `(Download)` in den Markdown-Dateien gelten nur dort.
Im Druck-PDF dürfen keine Links und kein RGB landen; `pruefe_pdf` kontrolliert beide Fassungen.

## Offen

- Platzhalter in Wahrheit 07 und 08 (Abschnitt „Die Lösung“).
- Vier Seiten sind unbestätigte Entwürfe (Halbzeit S. 14/15, Kundenbeispiele S. 26, Ausblick S. 27); der Build listet sie.
- Die IDML-Datei entspricht dem Stand vom 26.11.2026 und wird vom Build nicht aktualisiert.
- Nach jeder Änderung an build.py alle Seiten ansehen, nicht nur die betroffenen: Der Build merkt nicht, wenn auf einer Seite Inhalt fehlt.
