# So pflegen Sie den Praxisbericht

In diesem Ordner liegt der gesamte Text des Berichts, eine Datei pro Abschnitt. Sie ändern hier nur Inhalte. Das Layout (Schriften, Farben, Abstände, Grafiken, QR-Codes, Seitenzahlen) kommt beim Bauen automatisch aus der Vorlage im Ordner `Layout`.

**Neu bauen:** Claude sagen: „Bau den Praxisbericht neu.“ Danach liegen im Ordner `Ausgabe` zwei PDFs aus demselben Text:

- **Printausgabe** für die Druckerei (CMYK, 3 mm Beschnitt)
- **Downloadausgabe** für den Bildschirm (ohne Beschnitt, Bildschirmfarben, kleine Datei, Adressen und QR-Codes anklickbar)

Claude meldet, wenn irgendwo Text zu lang ist oder noch Platzhalter offen sind.

Diese Datei wird nicht gedruckt (alles, was mit `_` beginnt, überspringt der Build).

## Welche Datei ist welche Seite

| Datei | Seite |
|---|---|
| `00_Allgemein.md` | keine eigene Seite: Kopfzeile, Fußzeile, PDF-Titel, Dachzeile und Platz des Einstiegs der Kapitel |
| `01_Titelseite.md` | 1 |
| `02_Vorbemerkung.md` | 2 |
| `03_Bildseite-Zitat.md` | 3 (Foto mit Zitat, direkt neben der Vorbemerkung) |
| `04_Wahrheit-01.md` bis `08_Wahrheit-05.md` | 4–13, je eine Doppelseite |
| `09_Halbzeit-Abstand.md` | 14 |
| `10_Halbzeit-Termin.md` | 15 (Foto mit Termin) |
| `11_Wahrheit-06.md` bis `14_Wahrheit-09.md` | 16–23, je eine Doppelseite |
| `15_Bonus.md` | 24–25 |
| `16_Was-moeglich-ist.md` | 26 (Kundenbeispiele) |
| `17_Ausblick.md` | 27 (Zukunftsthemen) |
| `18_KI-in-Zahlen.md` | 28 |
| `19_Rausschmeisser-ZDF.md` | 29 |
| `20_Wie-es-weitergeht.md` | 30 (Auswertung Selbstcheck, Erstgespräch) |
| `21_Ueber-uns.md` | 31 |
| `22_Rueckseite.md` | 32 |

Die Reihenfolge im Heft folgt der Nummer am Anfang des Dateinamens.

## Schreibregeln

- **Absatz:** Leerzeile dazwischen. Ein einfacher Zeilenumbruch (Enter) ergibt auch im Druck eine neue Zeile.
- **Fett:** `**so**`.
- **Aufzählung:** Zeilen, die mit `- ` beginnen, werden im Fließtext zu Aufzählungspunkten (Vorbemerkung, Kapiteltexte, Abschlussseite).
- **Zeilen mit `- Schlüssel: Wert`:** nur den Text hinter dem Doppelpunkt ändern, den Schlüssel stehen lassen.
- **Überschriften mit `##`** sind feste Bausteine der Vorlage (z. B. `## Zitat`, `## Einstieg`, `## Auf einen Blick`). Bitte nicht umbenennen, nur den Text darunter ändern.
- **In Kapiteln** wird jede `##`-Überschrift nach `## Einstieg` zu einem Abschnitt mit Randtitel. „Die hässliche Wahrheit“ erscheint pink, „Die Lösung“ petrol, alles andere neutral (wie „Positiver Nebeneffekt“ im Bonus-Kapitel). Sie können Abschnitte ergänzen oder weglassen.
- **Kurze Beschriftungen** (Grafiken, Schritte): ` / ` erzwingt einen Zeilenumbruch, ` | ` trennt Felder, z. B. `Feld 1: Tools | KI-Tool anschaffen`.
- **Geschütztes Leerzeichen:** `&nbsp;` hält zwei Wörter in einer Zeile zusammen, z. B. `120&nbsp;Organisationen`.
- **Abweichender Text im Download:** Steht hinter einem Schlüssel der Zusatz `(Download)`, gilt diese Zeile nur für die Downloadausgabe, z. B. `- Stand (Download): Download-Ausgabe · Stand: November 2026`. Die Zeile ohne Zusatz gilt für den Druck.
- **Selbstcheck:** In jedem Kapitel steht unter `## Selbstcheck` eine Aussage zum Ankreuzen. Die Auswertung der Kreuze steht in `19_Wie-es-weitergeht.md` unter `## Auswertung`.
- **Entwurf markieren:** Eine Zeile `<!-- ENTWURF: worum es geht -->` wird nicht gedruckt, erscheint aber bei jedem Bauen in der Liste „noch offen“. Zeile löschen, sobald der Text freigegeben ist.
- **Platzhalter:** Ein Absatz, der mit `PLATZHALTER:` beginnt, wird als gestrichelter Kasten gesetzt und beim Bauen als offen gemeldet. Zeile einfach durch den fertigen Text ersetzen.

## Das macht die Vorlage von selbst

- Kapitelüberschriften und Randtitel werden in Großbuchstaben gesetzt. Schreiben Sie normal.
- Über der Kapitelnummer steht „Hässliche Wahrheit“. Den Wortlaut ändern Sie in `00_Allgemein.md` in der Zeile `Kapitel-Dachzeile`.
- Zitate bekommen ihre Anführungszeichen automatisch.
- Zu lange Kapitelüberschriften werden eine Stufe kleiner gesetzt.
- In Kapitelüberschriften erzwingt ` / ` einen Zeilenumbruch, z. B. `# KI-Nutzung / überholt sich`. Im PDF-Lesezeichen steht dann ein Leerzeichen.
- Ist ein Kapiteltext für die Textseite zu lang, wird er von selbst etwas kleiner gesetzt (10,6 pt, dann 10 pt, zuletzt 10 pt mit engerem Zeilenabstand statt 11,3 pt). Der Baubericht nennt die Seite. Reicht auch das nicht, meldet er, um wie viele Millimeter gekürzt werden muss.
- Der Einstieg jedes Kapitels steht links auf der dunklen Seite unter der Überschrift, der übrige Text rechts. Das legt die Zeile `Kapitel-Einstieg: Auftaktseite` in `00_Allgemein.md` fest; mit `Textseite` stünde er wieder rechts über dem Text. Ein einzelnes Kapitel kann mit `- Einstieg: Textseite` abweichen.
- Das Notizfeld auf den Textseiten füllt den freien Platz (höchstens sechs Linien) und entfällt, wenn kein Platz bleibt.
- Die letzten zwei Wörter von Einstieg und Zitat bleiben zusammen, damit kein einzelnes Wort allein in der letzten Zeile steht.
- Auch der Einstieg darf Aufzählungen enthalten (Zeilen mit `- ` am Anfang); sie erscheinen wie im übrigen Text mit pinkem Strich.
- QR-Codes entstehen aus der Zeile `Adresse` im Baustein `## Termin`.
- In der Downloadausgabe werden Internet- und E-Mail-Adressen von selbst anklickbar, auch die Quellen in den Fußnoten.
- Seitenzahlen, Kopf- und Fußzeilen.

## Worauf Sie achten sollten

- **Länge:** Jede Seite hat festen Platz. Wird ein Text zu lang, steht das im Baubericht mit Seite und Millimetern.
- **Seitenzahl:** Für die Rückendrahtheftung muss sie durch 4 teilbar sein. Ein zusätzliches Kapitel bringt zwei Seiten mehr, dann müssen zwei weitere dazukommen oder wegfallen.
- **Neues Kapitel:** eine Kapiteldatei kopieren, Nummer im Dateinamen und in der Zeile `Nummer` anpassen.
- **Bilder** liegen im Ordner `Links` (CMYK-JPEG). Neuer Dateiname: in der jeweiligen Zeile `Bild` bzw. `Person` eintragen.
  Für den Download darf zusätzlich ein RGB-Original aus dem Ordner `Bilder` stehen: `- Bild (Download): Dateiname`. Ein neues Druckbild wandelt Claude aus dem Original um.
- **Grafiken „Auf einen Blick“:** Auf den Kapitelseiten stehen derzeit keine. Ein Baustein `## Auf einen Blick` mit `- Grafik: Name` setzt wieder eine; neue Grafiken baut Claude auf Zuruf in die Vorlage ein.
- **Silbentrennung:** Getrennt wird nur an den Stellen aus `Layout/trennungen.txt`. Claude ergänzt die Liste beim Bauen, wenn eine Zeile unruhig wirkt.
