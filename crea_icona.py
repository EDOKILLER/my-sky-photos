#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Icona di «Le mie foto del cielo»: una fotografia con cornice chiara, leggermente inclinata, con dentro
una nebulosa rosata e stelle (la Rosetta, prima immagine provata), tre puntini rosso-verde-blu nell'angolo
(il colore fatto con tre filtri) e un piccolo telescopio robotico dorato che la «scatta» dall'angolo in
basso a sinistra. Fondo blu notte stellato. © 2026 Edoardo Battistel"""
import math
import random
from PIL import Image, ImageDraw, ImageFilter

LATO = 512
S = 4


def crea(png="mie_foto.png", ico="mie_foto.ico"):
    L = LATO * S
    fondo = Image.new("RGBA", (L, L))
    d = ImageDraw.Draw(fondo)
    for y in range(L):
        u = y / L
        d.line([(0, y), (L, y)], fill=(int(12 + 10 * u), int(16 + 8 * u), int(52 - 18 * u), 255))
    maschera = Image.new("L", (L, L), 0)
    ImageDraw.Draw(maschera).rounded_rectangle([0, 0, L - 1, L - 1], radius=int(0.18 * L), fill=255)
    img = Image.new("RGBA", (L, L), (0, 0, 0, 0))
    img.paste(fondo, (0, 0), maschera)
    d = ImageDraw.Draw(img)
    rnd = random.Random(2244)
    for _ in range(150):
        x, y = rnd.uniform(0.04, 0.96) * L, rnd.uniform(0.04, 0.96) * L
        r = rnd.choice([1, 1, 1, 2, 2, 3]) * S
        d.ellipse([x - r, y - r, x + r, y + r], fill=(225, 235, 255, rnd.randint(70, 200)))

    # la fotografia: cornice chiara e immagine della nebulosa
    F = int(0.62 * L)
    foto = Image.new("RGBA", (F, F), (0, 0, 0, 0))
    df = ImageDraw.Draw(foto)
    bordo = int(0.055 * F)
    df.rounded_rectangle([0, 0, F - 1, F - 1], radius=int(0.04 * F), fill=(244, 240, 230, 255))
    dentro = Image.new("RGBA", (F - 2 * bordo, F - 2 * bordo), (8, 6, 18, 255))
    W = dentro.size[0]
    neb = Image.new("RGBA", dentro.size, (0, 0, 0, 0))
    dn = ImageDraw.Draw(neb)
    cx, cy = 0.52 * W, 0.5 * W
    for k in range(36, 0, -1):                 # anello rosato della Rosetta, vuoto al centro
        r = 0.42 * W * k / 36
        a = int(30 + 40 * math.sin(math.pi * k / 36))
        dn.ellipse([cx - r, cy - r * 0.9, cx + r, cy + r * 0.9], fill=(240, 80, 110, a))
    for k in range(12, 0, -1):
        r = 0.14 * W * k / 12
        dn.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(8, 6, 18, 70))
    neb = neb.filter(ImageFilter.GaussianBlur(S * 9))
    dentro = Image.alpha_composite(dentro, neb)
    dd = ImageDraw.Draw(dentro)
    for _ in range(90):
        x, y = rnd.uniform(0.03, 0.97) * W, rnd.uniform(0.03, 0.97) * W
        r = rnd.choice([1, 1, 2, 2, 3]) * S
        c = rnd.choice([(255, 255, 255), (255, 230, 190), (200, 220, 255), (255, 210, 160)])
        dd.ellipse([x - r, y - r, x + r, y + r], fill=c + (rnd.randint(150, 255),))
    for (x, y) in ((0.5, 0.47), (0.56, 0.53), (0.47, 0.56), (0.6, 0.45)):   # ammasso al centro
        r = 4 * S
        dd.ellipse([x * W - r, y * W - r, x * W + r, y * W + r], fill=(235, 245, 255, 255))
    foto.paste(dentro, (bordo, bordo))
    df = ImageDraw.Draw(foto)
    for k, c in enumerate([(230, 60, 60), (70, 200, 90), (70, 120, 240)]):  # R G B in basso sulla cornice
        r = int(0.03 * F)
        x = F - bordo - (3 - k) * 2.6 * r - r
        y = F - bordo // 2
        df.ellipse([x - r, y - r // 1.6, x + r, y + r // 1.6], fill=c + (255,))
    ombra = Image.new("RGBA", (L, L), (0, 0, 0, 0))
    ombra.paste(Image.new("RGBA", (F, F), (0, 0, 0, 120)), (int(0.27 * L), int(0.13 * L)))
    ombra = ombra.filter(ImageFilter.GaussianBlur(S * 10))
    img = Image.alpha_composite(img, ombra)
    ruotata = foto.rotate(-8, resample=Image.BICUBIC, expand=True)
    strato = Image.new("RGBA", (L, L), (0, 0, 0, 0))
    strato.paste(ruotata, (int(0.25 * L), int(0.08 * L)), ruotata)
    img = Image.alpha_composite(img, strato)

    # telescopio robotico dorato (tubo corto su forcella) in basso a sinistra
    tel = Image.new("RGBA", (L, L), (0, 0, 0, 0))
    dt = ImageDraw.Draw(tel)
    oro, scuro = (240, 196, 90, 255), (150, 105, 35, 255)
    bx, by = 0.25 * L, 0.80 * L
    dt.polygon([(bx - 0.11 * L, by + 0.11 * L), (bx + 0.11 * L, by + 0.11 * L), (bx + 0.06 * L, by + 0.04 * L),
                (bx - 0.06 * L, by + 0.04 * L)], fill=scuro)                              # base
    dt.rectangle([bx - 0.02 * L, by - 0.03 * L, bx + 0.02 * L, by + 0.05 * L], fill=scuro)  # colonna
    ang = math.radians(48)
    lt, rt = 0.25 * L, 0.075 * L
    ax, ay = math.cos(ang), -math.sin(ang)
    px, py = -ay, ax
    cx0, cy0 = bx - 0.04 * L * ax, by - 0.04 * L * ay
    p = [(cx0 - px * rt, cy0 - py * rt), (cx0 + px * rt, cy0 + py * rt),
         (cx0 + px * rt + ax * lt, cy0 + py * rt + ay * lt), (cx0 - px * rt + ax * lt, cy0 - py * rt + ay * lt)]
    dt.polygon(p, fill=oro)
    bocca = (cx0 + ax * lt, cy0 + ay * lt)
    dt.ellipse([bocca[0] - rt * 0.95, bocca[1] - rt * 0.95, bocca[0] + rt * 0.95, bocca[1] + rt * 0.95],
               fill=(255, 226, 150, 255))
    dt.ellipse([bocca[0] - rt * 0.6, bocca[1] - rt * 0.6, bocca[0] + rt * 0.6, bocca[1] + rt * 0.6],
               fill=(40, 30, 20, 255))
    dt.line([(cx0 + ax * 0.06 * L - px * rt, cy0 + ay * 0.06 * L - py * rt),
             (cx0 + ax * 0.06 * L + px * rt, cy0 + ay * 0.06 * L + py * rt)], fill=scuro, width=3 * S)
    alone = tel.filter(ImageFilter.GaussianBlur(S * 6))
    img = Image.alpha_composite(img, Image.blend(Image.new("RGBA", (L, L), (0, 0, 0, 0)), alone, 0.6))
    img = Image.alpha_composite(img, tel)
    finale = img.resize((LATO, LATO), Image.LANCZOS)
    finale.save(png)
    finale.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return png


if __name__ == "__main__":
    print(crea())
