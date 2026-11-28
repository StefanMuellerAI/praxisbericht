#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Wandelt ein RGB-Original (z. B. aus dem Ordner Bilder) in ein druckfähiges CMYK-JPEG für den Ordner Links:
Zuschnitt auf das Rahmenmaß, 300 ppi, Farbumrechnung nach FOGRA39, Gesamtfarbauftrag auf 300 % begrenzt.

    .venv/bin/python Praxisbericht_Druckpaket/Layout/bild_cmyk.py QUELLE ZIEL --breite-mm 216 --hoehe-mm 196 [--oben 0.02]

--oben: wo der Ausschnitt beginnt, als Anteil der überstehenden Bildhöhe (0 = ganz oben, 0.5 = mittig, 1 = ganz unten).
"""
import argparse
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms

LAYOUT = Path(__file__).resolve().parent
MAX_AUFTRAG = 300      # Prozent, Vorgabe aus LIESMICH.txt


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("quelle")
    ap.add_argument("ziel")
    ap.add_argument("--breite-mm", type=float, required=True)
    ap.add_argument("--hoehe-mm", type=float, required=True)
    ap.add_argument("--oben", type=float, default=0.5)
    ap.add_argument("--ppi", type=int, default=300)
    a = ap.parse_args()

    im = Image.open(a.quelle)
    profil = im.info.get("icc_profile")
    quelle = ImageCms.ImageCmsProfile(io.BytesIO(profil)) if profil else ImageCms.createProfile("sRGB")
    im = im.convert("RGB")

    soll = a.breite_mm / a.hoehe_mm
    if im.width / im.height > soll:                 # Bild zu breit: seitlich mittig beschneiden
        w = round(im.height * soll)
        x = (im.width - w) // 2
        im = im.crop((x, 0, x + w, im.height))
    else:                                           # Bild zu hoch: oben/unten beschneiden
        h = round(im.width / soll)
        y = round((im.height - h) * a.oben)
        im = im.crop((0, y, im.width, y + h))
    px = (round(a.breite_mm / 25.4 * a.ppi), round(a.hoehe_mm / 25.4 * a.ppi))
    if im.width > px[0]:
        im = im.resize(px, Image.LANCZOS)

    wandler = ImageCms.buildTransform(quelle, ImageCms.getOpenProfile(str(LAYOUT / "FOGRA39L_coated.icc")), "RGB", "CMYK",
                                      renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC, flags=ImageCms.Flags.BLACKPOINTCOMPENSATION)
    cmyk = np.asarray(ImageCms.applyTransform(im, wandler)).astype(np.float32)
    grenze = MAX_AUFTRAG / 100 * 255
    summe = cmyk.sum(axis=2)
    vorher = summe.max() / 255 * 100
    zuviel = summe > grenze
    if zuviel.any():                                # Buntfarben in den Tiefen zurücknehmen, Schwarz bleibt
        bunt = cmyk[..., :3].sum(axis=2)
        faktor = np.where(zuviel, np.clip((grenze - cmyk[..., 3]) / np.maximum(bunt, 1), 0, 1), 1)
        cmyk[..., :3] *= faktor[..., None]
    aus = Image.fromarray(np.clip(np.rint(cmyk), 0, 255).astype(np.uint8), "CMYK")
    aus.save(a.ziel, "JPEG", quality=92, optimize=True, dpi=(a.ppi, a.ppi))
    nachher = np.asarray(aus).astype(np.float32).sum(axis=2).max() / 255 * 100
    print(f"{a.ziel}: {aus.width}×{aus.height} px, {aus.width / a.breite_mm * 25.4:.0f} ppi, "
          f"Farbauftrag max. {vorher:.0f} % -> {nachher:.0f} %")


if __name__ == "__main__":
    main()
