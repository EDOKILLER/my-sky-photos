#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
motore_foto.py – motore di «Le mie foto del cielo» (MicroObservatory)
© 2026 Edoardo Battistel · licenza BSD-3

Senza finestra e senza astropy (FITS letti e scritti qui: i file MicroObservatory sono semplici).
  - importa(): copia i FITS MicroObservatory scaricati (email, elenco pubblico) nell'archivio
    ~/Scrivania/Astronomia/Mie_foto/<Oggetto>/<data UT>/originali/, i dark in Mie_foto/_dark/<telescopio>/
  - serie(): raggruppa le pose della stessa notte (stesso oggetto, telescopio, < 40 minuti)
  - elabora_serie(): dark, pixel caldi, allineamento sulle stelle, somma per filtro, WCS con Gaia,
    FITS calibrati + immagine a colori (nord in alto, est a sinistra) con firma e crediti
  - piano_notte(): quali bersagli di MicroObservatory sono alti e al buio in Arizona in una notte
Condizioni d'uso: MicroObservatory non permette richieste automatiche (robots.txt). Il programma
NON scarica e NON invia niente a MicroObservatory: apre solo la pagina del modulo nel browser.
"""
import csv
import datetime as dt
import json
import math
import os
import re
import shutil
import socket
import ssl
import time
import urllib.parse
import urllib.request
import warnings
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

VERSIONE = "1.4"
FIRMA = "© 2026 Edoardo Battistel"
CREDITI = "Images: MicroObservatory, Center for Astrophysics | Harvard & Smithsonian"
UA = "LeMieFoto/1.4 (personal hobby program; github.com/EDOKILLER)"

ARCHIVIO = Path.home() / "Scrivania" / "Astronomia" / "Mie_foto"
CACHE = Path.home() / ".cache" / "mie_foto"
SCARICATI = Path.home() / "Scaricati"
MODULO = "https://mo-www.cfa.harvard.edu/cgi-bin/OWN/Own.pl"
IMPOSTAZIONI_OGGETTO = "https://mo-www.cfa.harvard.edu/cgi-bin/OWN/Settings.pl?id={id}"
ELENCO_PUBBLICO = "https://waps.cfa.harvard.edu/microobservatory/MOImageDirectory/ImageDirectory.php"
# 1.2: l'elenco filtrato sui soli dark (nell'elenco i dark hanno come oggetto «Dark-B-»/«Dark-C-»: filtrando
# sull'oggetto, es. «Rosette Nebula», non compaiono)
ELENCO_DARK = ELENCO_PUBBLICO + "?SortBy=Date&SortPos=DESC&SearchFor=Darks&Type=Object&SortRange=30"

# Osservatorio Whipple, Amado (Arizona): dove stanno i telescopi Ben e Cecilia
LAT, LON, QUOTA = 31.68, -110.88, 1268.0
ALTEZZA_MINIMA = 30.0          # gradi: sotto, troppa aria
SOLE_BUIO = -12.0              # gradi: crepuscolo nautico finito

# --------------------------------------------------------------------------- catalogo di MicroObservatory
# id del modulo (Own.pl → Settings.pl?id=…), nome sul sito, nome italiano, tipo, RA, Dec (J2000, gradi)
BERSAGLI = [
    ("SS1", "Moon", "Luna", "sistema solare", None, None),
    ("SS2", "Jupiter", "Giove", "sistema solare", None, None),
    ("SS3", "JupiterMoons", "Lune di Giove", "sistema solare", None, None),
    ("SS4", "Venus", "Venere", "sistema solare", None, None),
    ("SS5", "Saturn", "Saturno", "sistema solare", None, None),
    ("SS6", "Mars", "Marte", "sistema solare", None, None),
    ("SS7", "Sun", "Sole", "sistema solare", None, None),
    ("MW2", "Orion Nebula", "Nebulosa di Orione (M 42)", "nebulosa", 83.822, -5.391),
    ("MW3", "Pleiades", "Pleiadi (M 45)", "ammasso aperto", 56.750, 24.117),
    ("MW4", "Ring Nebula", "Nebulosa Anello (M 57)", "nebulosa planetaria", 283.396, 33.029),
    ("MW7", "Dumbbell Nebula", "Nebulosa Manubrio (M 27)", "nebulosa planetaria", 299.901, 22.721),
    ("MW11", "Crab Nebula", "Nebulosa del Granchio (M 1)", "resto di supernova", 83.633, 22.015),
    ("MW12", "Cyg X-1", "Cygnus X-1 (buco nero)", "stella", 299.590, 35.202),
    ("MW13", "Messier 46", "Ammasso M 46", "ammasso aperto", 115.440, -14.810),
    ("MW14", "Messier 15", "Ammasso globulare M 15", "ammasso globulare", 322.493, 12.167),
    ("MW15", "Beehive Cluster", "Presepe (M 44)", "ammasso aperto", 130.100, 19.670),
    ("MW16", "CQ Cep", "CQ Cephei", "variabile debole", 339.225, 56.906),
    ("MW17", "Algol", "Algol", "variabile brillante", 47.042, 40.956),
    ("MW18", "Delta Cephei", "Delta Cephei", "variabile brillante", 337.293, 58.415),
    ("MW19", "Beta Lyr", "Beta Lyrae", "variabile brillante", 282.520, 33.363),
    ("MW20", "Mira", "Mira", "variabile brillante", 34.837, -2.977),
    ("MW27", "Veil Nebula East", "Velo, parte est", "resto di supernova", 314.100, 31.720),
    ("MW28", "Veil Nebula West", "Velo, parte ovest", "resto di supernova", 311.410, 30.720),
    ("MW30", "Tau Canis Majoris", "Tau Canis Majoris", "ammasso aperto", 109.677, -24.955),
    ("MW33", "Rosette Nebula", "Nebulosa Rosetta", "nebulosa", 97.980, 4.950),
    ("MW34", "T Coronae Borealis", "T Coronae Borealis", "variabile debole", 239.876, 25.920),
    ("MW35", "SS Cygni", "SS Cygni", "variabile debole", 325.678, 43.586),
    ("MW36", "Helix Nebula", "Nebulosa Elica", "nebulosa planetaria", 337.411, -20.837),
    ("GA1", "Andromeda Galaxy", "Galassia di Andromeda (M 31)", "galassia", 10.685, 41.269),
    ("GA2", "Whirlpool Galaxy", "Galassia Vortice (M 51)", "galassia", 202.470, 47.195),
    ("GA3", "Messier 33", "Galassia del Triangolo (M 33)", "galassia", 23.462, 30.660),
    ("GA4", "Pinwheel Galaxy", "Galassia Girandola (M 101)", "galassia", 210.802, 54.349),
    ("GA6", "Messier 81", "Galassia di Bode (M 81)", "galassia", 148.888, 69.065),
    ("GA7", "Messier 82", "Galassia Sigaro (M 82)", "galassia", 148.968, 69.680),
    ("GA8", "NGC 253", "Galassia dello Scultore (NGC 253)", "galassia", 11.888, -25.288),
    ("GA10", "NGC 891", "NGC 891 (di taglio)", "galassia", 35.639, 42.349),
    ("GA11", "NGC 4013", "NGC 4013", "galassia", 179.631, 43.946),
    ("GA12", "NGC 2543", "NGC 2543", "galassia", 123.241, 36.255),
    ("GA13", "NGC 4124", "NGC 4124", "galassia", 182.096, 10.379),
    ("GA14", "Messier 87", "M 87 (buco nero del 2019)", "galassia", 187.706, 12.391),
    ("GA15", "Messier 58", "Galassia M 58", "galassia", 189.431, 11.818),
    ("GA16", "Messier 95", "Galassia M 95", "galassia", 160.990, 11.704),
    ("GA17", "Messier 74", "Galassia M 74", "galassia", 24.174, 15.784),
    ("GA19", "NGC 4550", "NGC 4550", "galassia", 188.877, 12.221),
]

CONSIGLI = {
    "nebulosa": "Multiple Filters (RGB), 60 s, Normal 1°",
    "nebulosa planetaria": "Multiple Filters (RGB), 60 s, Normal 1°",
    "resto di supernova": "Multiple Filters (RGB), 60 s, Normal 1°",
    "galassia": "Multiple Filters (RGB), 60 s, Normal 1° – ripetere più notti e sommare",
    "ammasso aperto": "Multiple Filters (RGB), 30 s, Normal 1°",
    "ammasso globulare": "Multiple Filters (RGB), 45 s, Normal 1°",
    "stella": "Green, 30 s, Normal 1°",
    "variabile brillante": "Green, 15 s, Normal 1° – ogni notte (curva di luce)",
    "variabile debole": "Green, 60 s, Normal 1° – ogni notte (curva di luce)",
    "sistema solare": "posa decisa dal sito – la pagina dice se è visibile",
}

NOTE_IT = [
    ("Come si usa", "1. Nella scheda «Piano» scegli una notte: la tabella dice quali bersagli di MicroObservatory sono "
     "alti nel cielo buio dell'Arizona e per quante ore. 2. «Apri il modulo» apre la pagina dell'oggetto nel browser: "
     "scegli campo, posa e filtro (il consiglio è nella tabella), scrivi la tua email e invia. 3. Il giorno dopo arriva "
     "l'email con i collegamenti: scarica i FITS (finiscono in Scaricati). 4. «Importa da Scaricati» li copia "
     "nell'archivio, «Elabora la serie» fa il resto."),
    ("Condizioni d'uso", "MicroObservatory è un servizio educativo gratuito di Harvard e Smithsonian. Il suo sito non "
     "permette richieste automatiche: il programma non invia e non scarica niente da MicroObservatory, apre soltanto "
     "la pagina del modulo. Le immagini pubblicate vanno accompagnate dai crediti «MicroObservatory, Center for "
     "Astrophysics | Harvard & Smithsonian» (il programma li scrive già sulle immagini)."),
    ("Che cosa fa l'elaborazione", "Toglie il dark (la posa al buio dello stesso telescopio della stessa notte, "
     "se l'hai scaricata), corregge i pixel caldi, allinea le pose sulle stelle (spostamenti di decine di pixel fra "
     "un filtro e l'altro sono normali), somma le pose dello stesso filtro e cerca le stelle Gaia per scrivere nel "
     "FITS le coordinate vere (WCS). Le coordinate dell'intestazione sono quelle del bersaglio richiesto, non del "
     "centro dell'immagine: nella prima prova (Rosetta, 6/12/2026) il centro vero era a 26′ di distanza."),
    ("Pose vuote e cancellazione", "Se il cielo era coperto le pose sono «vuote»: meno di 20 stelle sicure (le notti "
     "1–3/12/2026 della Rosetta ne avevano 0–13, quelle buone 300). Il programma le esclude dall'elaborazione e dalle "
     "somme; una serie tutta vuota non produce immagini. «Cancella la serie…» toglie dall'archivio le pose originali "
     "della serie scelta e le sue immagini elaborate (nel Cestino di Ubuntu, se si può); i dark e le somme restano."),
    ("Contrasto", "«normale» va bene per stelle, ammassi e oggetti brillanti; «forte (nebulose deboli)» schiarisce "
     "molto le parti deboli (Rosetta, Velo, galassie). In tutti e due i casi si toglie un eventuale gradiente lineare "
     "del cielo (Luna, crepuscolo). Per cambiarlo su una serie già fatta: scegli il contrasto e premi di nuovo "
     "«Elabora la serie» (o «Somma le notti»)."),
    ("I telescopi", "Ben e Cecilia sono riflettori Maksutov-Newton da 15 cm f/3,6 all'osservatorio Whipple "
     "(Amado, Arizona, 1268 m). Il campo «Normal» è di circa 56′ × 43′ (650 × 500 pixel da 5,2″), quello «Wide» "
     "usa il cercatore. Le immagini hanno 12 bit (0–4095). Le pose RGB si fanno una dopo l'altra, a circa 3 minuti."),
    ("Dark", "MicroObservatory fa ogni notte pose al buio (Dark-B-… per Ben verso le 07:00 UT, Dark-C-… per Cecilia, "
     "60 s) che stanno nell'elenco pubblico delle immagini recenti (4 settimane). Nell'elenco il loro «oggetto» è "
     "«Dark-B-» o «Dark-C-»: se filtri sull'oggetto (es. Rosette Nebula) non compaiono. Usa il collegamento «Scarica "
     "i dark» o, nella pagina, la tendina «Sort by Object» → «All Darks». Scarica quello della stessa notte e dello "
     "stesso telescopio insieme alle tue foto: il programma lo mette in Mie_foto/_dark e lo usa da solo (se manca, "
     "prende il dark dello stesso telescopio più vicino, fino a 4 giorni)."),
    ("Somma di più notti", "Con «Somma le notti» le serie dello stesso oggetto prese in notti diverse vengono "
     "allineate sulle stelle, portate alla stessa luminosità (stelle in comune) e sommate filtro per filtro: il "
     "rumore scende circa come 1/√(numero di notti). Nell'elenco pubblico molti bersagli (per esempio la Rosetta, "
     "presa da Ben quasi ogni notte alle 09 UT) hanno serie di molte notti. Risultato in "
     "<Oggetto>/somme/<prima data>_<ultima data>_<n>notti/."),
]


def bersaglio(chiave):
    """Cerca un bersaglio per id (MW33), nome del sito o nome italiano."""
    k = str(chiave).strip().lower().replace(" ", "")
    for b in BERSAGLI:
        if k in (b[0].lower(), b[1].lower().replace(" ", ""), b[2].lower().replace(" ", "")):
            return b
    return None


# =========================================================================== FITS (lettura e scrittura semplici)
def _valore(testo):
    t = testo.strip()
    if t.startswith("'"):
        fine = t.find("'", 1)
        while fine != -1 and t[fine + 1:fine + 2] == "'":
            fine = t.find("'", fine + 2)
        return t[1:fine if fine != -1 else None].replace("''", "'").rstrip()
    t = t.split("/")[0].strip()
    if t in ("T", "F"):
        return t == "T"
    try:
        if re.fullmatch(r"[+-]?\d+", t):
            return int(t)
        return float(t.replace("D", "E"))
    except ValueError:
        return t


def leggi_intestazione(dati):
    """dati = byte del file. Restituisce (intestazione dict, inizio dei dati)."""
    h = {}
    storia = []
    i = 0
    while i + 80 <= len(dati):
        c = dati[i:i + 80].decode("ascii", "replace")
        i += 80
        k = c[:8].strip()
        if k == "END":
            break
        if k in ("HISTORY", "COMMENT"):
            storia.append(c[8:].strip())
        elif c[8:10] == "= ":
            h[k] = _valore(c[10:])
    inizio = ((i + 2879) // 2880) * 2880
    h["_COMMENTI"] = storia
    return h, inizio


def leggi_fits(percorso, solo_intestazione=False):
    """(intestazione, immagine float64 con la riga 0 in basso come nel FITS) – solo immagini 2D BITPIX 8/16/32/-32/-64."""
    with open(percorso, "rb") as fh:
        dati = fh.read(2880 * 4) if solo_intestazione else fh.read()
    if not dati.startswith(b"SIMPLE  ="):
        raise ValueError(f"{Path(percorso).name}: non è un file FITS")
    h, inizio = leggi_intestazione(dati)
    if solo_intestazione:
        return h, None
    nx, ny = int(h.get("NAXIS1", 0)), int(h.get("NAXIS2", 0))
    if int(h.get("NAXIS", 0)) != 2 or nx <= 0 or ny <= 0:
        raise ValueError(f"{Path(percorso).name}: non è un'immagine 2D")
    tipo = {8: ">u1", 16: ">i2", 32: ">i4", -32: ">f4", -64: ">f8"}[int(h["BITPIX"])]
    n = nx * ny * np.dtype(tipo).itemsize
    if len(dati) < inizio + n:
        raise ValueError(f"{Path(percorso).name}: file troncato ({len(dati)} byte)")
    a = np.frombuffer(dati[inizio:inizio + n], tipo).reshape(ny, nx).astype(np.float64)
    a = a * float(h.get("BSCALE", 1.0)) + float(h.get("BZERO", 0.0))
    return h, a


def _carta(k, v, commento=""):
    if isinstance(v, bool):
        s = "T".rjust(20) if v else "F".rjust(20)
    elif isinstance(v, (int, np.integer)):
        s = str(int(v)).rjust(20)
    elif isinstance(v, (float, np.floating)):
        s = (f"{float(v):.12G}" if abs(float(v)) < 1e15 else f"{float(v):.10E}").rjust(20)
    else:
        s = "'" + str(v).replace("'", "''").ljust(8) + "'"
    c = f"{k:<8}= {s}"
    if commento:
        c += " / " + commento
    return c[:80].ljust(80)


def scrivi_fits(percorso, immagine, intestazione=(), storia=()):
    """Scrive un'immagine float32 (BITPIX -32). intestazione = [(chiave, valore, commento), …]."""
    a = np.asarray(immagine, dtype=">f4")
    carte = [_carta("SIMPLE", True, "conforms to FITS standard"), _carta("BITPIX", -32, "IEEE single precision"),
             _carta("NAXIS", a.ndim)]
    for i, n in enumerate(reversed(a.shape)):
        carte.append(_carta(f"NAXIS{i + 1}", int(n)))
    vietate = {"SIMPLE", "BITPIX", "NAXIS", "NAXIS1", "NAXIS2", "NAXIS3", "BSCALE", "BZERO", "END", "EXTEND",
               "DATAMAX", "DATAMIN"}
    for voce in intestazione:
        k, v = voce[0], voce[1]
        c = voce[2] if len(voce) > 2 else ""
        if k in vietate or v is None or (isinstance(v, float) and not math.isfinite(v)):
            continue
        carte.append(_carta(k, v, c))
    for s in storia:
        for j in range(0, len(s), 70):
            carte.append(("HISTORY " + s[j:j + 70]).ljust(80))
    carte.append("END".ljust(80))
    testo = "".join(carte)
    testo += " " * ((2880 - len(testo) % 2880) % 2880)
    corpo = a.tobytes()
    corpo += b"\0" * ((2880 - len(corpo) % 2880) % 2880)
    percorso = Path(percorso)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    tmp = percorso.with_suffix(percorso.suffix + ".tmp")
    tmp.write_bytes(testo.encode("ascii", "replace") + corpo)
    os.replace(tmp, percorso)
    return percorso


# =========================================================================== informazioni di una posa
def _data(testo):
    """'2026-12-06T08:53:33.841-0000' → datetime UTC."""
    t = str(testo).strip()
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d(?:\.\d*)?)", t)
    if not m:
        return None
    y, mo, d, hh, mi, ss = m.groups()
    base = dt.datetime(int(y), int(mo), int(d), tzinfo=dt.timezone.utc)
    # le intestazioni DSS possono avere «09:60:00»: si sommano le parti (lezione del 10/11)
    data = base + dt.timedelta(hours=int(hh), minutes=int(mi), seconds=float(ss))
    z = re.search(r"([+-])(\d\d):?(\d\d)$", t)
    if z and not t.endswith("-0000") and not t.endswith("+0000"):
        segno = 1 if z.group(1) == "+" else -1
        data -= segno * dt.timedelta(hours=int(z.group(2)), minutes=int(z.group(3)))
    return data


def e_microobservatory(h):
    testo = " ".join(str(h.get(k, "")) for k in ("REFERENC", "ORIGIN", "CREATOR", "OBSERVER", "FILENAME")).lower()
    return "microobservatory" in testo or ("center for astrophysics" in testo and "TELESCOP" in h)


def info_posa(percorso, h=None):
    """Le informazioni utili di un FITS MicroObservatory (solo intestazione)."""
    if h is None:
        h, _ = leggi_fits(percorso, solo_intestazione=True)
    ut = _data(h.get("UT-OBS", "")) or _data(h.get("DATE-OBS", ""))
    filtro = str(h.get("FILTER", "")).strip() or "?"
    oggetto = str(h.get("OBJECT", "")).strip() or Path(percorso).stem
    dark = filtro.lower() == "opaque" or oggetto.lower().startswith("dark")
    return dict(file=str(percorso), nome=Path(percorso).name, oggetto=oggetto, filtro=filtro,
                telescopio=str(h.get("TELESCOP", "")).strip() or "?", ut=ut,
                posa=float(h.get("EXPTIME", 0) or 0), ra=_num(h.get("RA")), dec=_num(h.get("DEC")),
                scala=_num(h.get("IM_SCALE")) or 5.0, strumento=str(h.get("INSTRUME", "")).strip(),
                obsid=str(h.get("OBSID", "")).strip(), meteo=_num(h.get("WEATHER")),
                temperatura=_num(h.get("CAMTEMP")), altezza=_num(h.get("TELALT")),
                dark=dark, microobservatory=e_microobservatory(h))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def nome_cartella(testo):
    t = re.sub(r"[^\w\- ]", "", str(testo), flags=re.UNICODE).strip()
    return re.sub(r"\s+", "_", t) or "Senza_nome"


def _normale(t):
    return re.sub(r"[^a-z0-9]", "", str(t).lower())


def _messier(t):
    """Numero di Messier in un nome («Crab Nebula M1», «M-51», «Messier 33», «(M 42)»), o None."""
    m = re.search(r"(?:\bmessier\s*|\bm[-\s]?)(\d{1,3})\b", str(t).lower())
    return int(m.group(1)) if m else None


def bersaglio_di(nome):
    """Il bersaglio del modulo che corrisponde a un nome dell'elenco pubblico (anche «Crab Nebula M1»,
    «Spiral Galaxy M33», «Whirlpool Galaxy M-51»): serve a mostrare il nome italiano. None se non c'è."""
    b = bersaglio(nome)
    if b:
        return b
    n = _normale(nome)
    alias = {"cygnusx1": "MW12"}
    if n in alias:
        return bersaglio(alias[n])
    for x in BERSAGLI:
        s = _normale(x[1])
        if len(s) >= 5 and len(n) >= 5 and (n.startswith(s) or s.startswith(n)):
            return x
        if any(c.isdigit() for c in s) and s.startswith("ngc") and s in n:     # «Edge-on Galaxy NGC 891»
            return x
    num = _messier(nome)
    if num is not None:
        for x in BERSAGLI:
            if _messier(x[1]) == num or _messier(x[2]) == num:
                return x
    return None


def nome_italiano(nome):
    b = bersaglio_di(nome)
    return b[2] if b else str(nome)


def nome_oggetto(info):
    b = bersaglio(info["oggetto"])
    if b:
        return b[1]
    # i nomi MicroObservatory sono tagliati a 12 caratteri («Rosette Nebu»): si cerca l'inizio
    o = info["oggetto"].lower()
    for x in BERSAGLI:
        if len(o) >= 6 and x[1].lower().startswith(o[:12]):
            return x[1]
    return info["oggetto"]


# =========================================================================== archivio
def trova_fits(cartella, ricorsivo=False):
    cartella = Path(cartella)
    if not cartella.is_dir():
        return []
    modelli = ("*.fits", "*.FITS", "*.fit", "*.FIT", "*.fts")
    trovati = set()
    for m in modelli:
        trovati.update(cartella.rglob(m) if ricorsivo else cartella.glob(m))
    return sorted(trovati)


def chiave_posa(i):
    """Stessa posa = stesso istante, filtro, telescopio e durata (un file scaricato due volte, es. «…(1).FITS»)."""
    return (i["ut"].strftime("%Y%m%d%H%M%S") if i["ut"] else i["nome"], i["filtro"].lower(), i["telescopio"], i["posa"])


def importa(sorgenti, archivio=ARCHIVIO, avvisa=print, sposta=False):
    """Copia nell'archivio i FITS MicroObservatory trovati nelle sorgenti (file o cartelle).
    Restituisce dict(nuovi=[…], gia=[…], scartati=[…])."""
    archivio = Path(archivio)
    esito = dict(nuovi=[], gia=[], scartati=[])
    file = []
    for s in sorgenti:
        s = Path(s)
        file += [s] if s.is_file() else trova_fits(s)
    gia_dentro = {chiave_posa(i) for i in pose_archivio(archivio)} if archivio.exists() else set()
    for f in file:
        try:
            if archivio in f.resolve().parents:
                continue                         # già dentro l'archivio
            h, _ = leggi_fits(f, solo_intestazione=True)
            if not e_microobservatory(h):
                esito["scartati"].append((f.name, "non è un'immagine MicroObservatory"))
                continue
            i = info_posa(f, h)
            if i["ut"] is None:
                esito["scartati"].append((f.name, "data dell'osservazione mancante"))
                continue
            dest = cartella_posa(i, archivio) / f.name
            if (dest.exists() and dest.stat().st_size == f.stat().st_size) or chiave_posa(i) in gia_dentro:
                esito["gia"].append(f.name)
                continue
            gia_dentro.add(chiave_posa(i))
            dest.parent.mkdir(parents=True, exist_ok=True)
            (shutil.move if sposta else shutil.copy2)(str(f), str(dest))
            esito["nuovi"].append(str(dest))
            avvisa(f"importato {f.name} → {dest.parent.relative_to(archivio)}")
        except Exception as e:
            esito["scartati"].append((f.name, f"{type(e).__name__}: {e}"))
    if esito["nuovi"]:
        aggiorna_catalogo(archivio)
    return esito


def cartella_posa(i, archivio=ARCHIVIO):
    archivio = Path(archivio)
    if i["dark"]:
        return archivio / "_dark" / nome_cartella(i["telescopio"])
    return archivio / nome_cartella(nome_oggetto(i)) / i["ut"].strftime("%Y-%m-%d") / "originali"


def pose_archivio(archivio=ARCHIVIO):
    """Tutte le pose dell'archivio (dark compresi) come liste di info."""
    archivio = Path(archivio)
    pose = []
    for f in trova_fits(archivio, ricorsivo=True):
        if "elaborate" in f.parts:
            continue
        try:
            i = info_posa(f)
        except Exception:
            continue
        if i["ut"] is not None and i["microobservatory"]:
            pose.append(i)
    # 1.3: i doppioni già nell'archivio (es. «…085530(1).FITS») si contano una volta sola
    pose.sort(key=lambda i: (i["ut"], "(" in i["nome"], i["nome"]))
    viste, uniche = set(), []
    for i in pose:
        k = chiave_posa(i)
        if k not in viste:
            viste.add(k)
            uniche.append(i)
    return uniche


def aggiorna_catalogo(archivio=ARCHIVIO):
    archivio = Path(archivio)
    pose = pose_archivio(archivio)
    p = archivio / "catalogo_mie_foto.csv"
    archivio.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "object", "filter", "exposure_s", "telescope", "ut", "ra_deg", "dec_deg", "obsid", "weather"])
        for i in pose:
            w.writerow([os.path.relpath(i["file"], archivio), nome_oggetto(i), i["filtro"], i["posa"], i["telescopio"],
                        i["ut"].strftime("%Y-%m-%dT%H:%M:%S"), i["ra"], i["dec"], i["obsid"], i["meteo"]])
    return p


def serie(pose, intervallo_min=40):
    """Raggruppa le pose (non dark) per oggetto e telescopio, separate da meno di intervallo_min minuti."""
    luce = sorted([i for i in pose if not i["dark"]], key=lambda i: (nome_oggetto(i), i["telescopio"], i["ut"]))
    gruppi = []
    for i in luce:
        g = gruppi[-1] if gruppi else None
        if g and nome_oggetto(g[-1]) == nome_oggetto(i) and g[-1]["telescopio"] == i["telescopio"] and \
                (i["ut"] - g[-1]["ut"]).total_seconds() < intervallo_min * 60:
            g.append(i)
        else:
            gruppi.append([i])
    gruppi.sort(key=lambda g: g[0]["ut"], reverse=True)
    return gruppi


FORZA = 40.0                  # quanto si schiariscono le parti deboli (arcsinh)
# 1.3: contrasto delle immagini (scelta nella finestra)
CONTRASTI = {"normale": dict(forza=40.0, nero=1.2, liscia=0.7),
             "forte (nebulose deboli)": dict(forza=160.0, nero=0.8, liscia=1.1)}
# 1.3: una posa con meno stelle «sicure» (segnale > 10 volte il rumore) è vuota (nuvole, cupola chiusa):
# il 1–3/12/2026 la Rosetta di Ben ne aveva 0–13 (velature e pixel caldi, larghi 4,5–5 px), le pose buone 300
MIN_STELLE = 20


def stelle_sicure(st):
    """Numero di sorgenti con segnale > 10 σ (st = risultato di stelle())."""
    x, y, fl, s = st
    return int((np.asarray(fl) > 10 * s).sum())
ORDINE_FILTRI = {"red": 0, "green": 1, "blue": 2, "clear": 3}


def etichetta_serie(g):
    """Testo breve (≤ 34 caratteri, lezione di Curve di rotazione) per la tendina."""
    sigle = {"red": "R", "green": "G", "blue": "B", "clear": "L"}
    filtri = "".join(sorted({sigle.get(i["filtro"].lower(), "?") for i in g}, key=lambda s: "RGBL?".find(s)))
    testa = f"{g[0]['ut']:%d/%m} {g[0]['telescopio'][:1]} {filtri}"
    nome = nome_oggetto(g[0])
    spazio = 34 - len(testa) - 1
    if len(nome) > spazio:
        nome = nome[:spazio - 1] + "…"
    return f"{nome} {testa}"


def cartella_serie(g, archivio=ARCHIVIO):
    """Una cartella per serie: due serie della stessa notte (es. Ben e Cecilia) non si sovrascrivono."""
    return (Path(archivio) / nome_cartella(nome_oggetto(g[0])) / g[0]["ut"].strftime("%Y-%m-%d") / "elaborate"
            / f"{g[0]['ut']:%H%M}UT_{nome_cartella(g[0]['telescopio'])}")


def serie_elaborata(g, archivio=ARCHIVIO):
    c = cartella_serie(g, archivio)
    return (c / "riassunto.json").exists()


# =========================================================================== calibrazione
def scegli_dark(i, darks, massimo_giorni=4):
    """Il dark dello stesso telescopio e della stessa posa più vicino nel tempo (entro massimo_giorni)."""
    adatti = [d for d in darks if d["telescopio"] == i["telescopio"] and abs(d["posa"] - i["posa"]) < 0.6]
    if not adatti:
        adatti = [d for d in darks if d["telescopio"] == i["telescopio"]]
    if not adatti:
        return None
    d = min(adatti, key=lambda d: abs((d["ut"] - i["ut"]).total_seconds()))
    if abs((d["ut"] - i["ut"]).total_seconds()) > massimo_giorni * 86400:
        return None
    return d


def rumore(a):
    p16, p84 = np.percentile(a[np.isfinite(a)], [15.87, 84.13])
    return max((p84 - p16) / 2.0, 1e-3)


def togli_pixel_caldi(a, soglia=8.0):
    """Sostituisce i pixel isolati molto più luminosi dei vicini (pixel caldi, raggi cosmici)."""
    m = ndimage.median_filter(a, 3)
    r = a - m
    s = 1.4826 * np.median(np.abs(r - np.median(r)))
    s = max(s, rumore(r) * 0.5, 1.0)           # 12 bit: sotto 1 conteggio è solo arrotondamento
    # un pixel caldo ha i vicini bassi: la stella no (il massimo dei vicini è alto)
    vicini = ndimage.maximum_filter(np.where(np.ones_like(a, bool), a, 0), footprint=np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]]))
    caldo = (r > soglia * s) & ((vicini - m) < 0.35 * r)
    b = a.copy()
    b[caldo] = m[caldo]
    return b, int(caldo.sum())


def calibra(i, dark_info, avvisa=print):
    """Immagine calibrata (dark tolto, pixel caldi corretti) e note."""
    h, a = leggi_fits(i["file"])
    note = []
    if dark_info is not None:
        _, d = leggi_fits(dark_info["file"])
        if d.shape == a.shape:
            k = i["posa"] / dark_info["posa"] if dark_info["posa"] > 0 else 1.0
            a = a - d * (k if abs(k - 1) > 0.05 else 1.0)
            note.append(f"dark {dark_info['nome']}")
        else:
            note.append("dark di misura diversa: non usato")
            dark_info = None
    if dark_info is None:
        # senza dark: si toglie solo il fondo (il livello di zero del CCD è ~260 conteggi)
        a = a - np.median(a)
        note.append("senza dark (tolto solo il fondo)")
    a, n = togli_pixel_caldi(a)
    note.append(f"{n} pixel caldi corretti")
    return h, a, note


# =========================================================================== stelle e allineamento
def stelle(a, n=300, sigma=5.0):
    """Stelle più luminose: (x, y, flusso, rumore). x, y in pixel con 0 = centro del primo pixel."""
    b = ndimage.uniform_filter(np.nan_to_num(a), 3)
    passo = 4
    piccola = b[::passo, ::passo]
    fondo = ndimage.median_filter(piccola, size=15)
    fondo = ndimage.zoom(fondo, (a.shape[0] / fondo.shape[0], a.shape[1] / fondo.shape[1]), order=1)
    fondo = fondo[:a.shape[0], :a.shape[1]]
    if fondo.shape != a.shape:
        fondo = np.pad(fondo, ((0, a.shape[0] - fondo.shape[0]), (0, a.shape[1] - fondo.shape[1])), mode="edge")
    r = b - fondo
    s = rumore(r)
    m = (r == ndimage.maximum_filter(r, 7)) & (r > sigma * s)
    m[:6] = m[-6:] = False
    m[:, :6] = m[:, -6:] = False
    y, x = np.nonzero(m)
    f = r[y, x]
    o = np.argsort(-f)[:n]
    y, x, f = y[o], x[o], f[o]
    g = np.mgrid[-2:3, -2:3]
    xx, yy = [], []
    for yi, xi in zip(y, x):
        w = np.clip(r[yi - 2:yi + 3, xi - 2:xi + 3], 0, None) + 1e-9
        yy.append(yi + (w * g[0]).sum() / w.sum())
        xx.append(xi + (w * g[1]).sum() / w.sum())
    return np.array(xx), np.array(yy), f, s


def fwhm(a, x, y, n=25):
    """FWHM mediana (pixel) dai momenti secondi delle stelle non sature più luminose."""
    v = []
    for xi, yi in zip(x[:n * 2], y[:n * 2]):
        xi, yi = int(round(xi)), int(round(yi))
        if xi < 6 or yi < 6 or xi > a.shape[1] - 7 or yi > a.shape[0] - 7:
            continue
        c = a[yi - 5:yi + 6, xi - 5:xi + 6]
        c = c - np.median(a[max(0, yi - 8):yi + 9, max(0, xi - 8):xi + 9])
        if c.max() > 3500:
            continue
        w = np.clip(c, 0, None)
        if w.sum() <= 0:
            continue
        g = np.mgrid[-5:6, -5:6]
        my, mx = (w * g[0]).sum() / w.sum(), (w * g[1]).sum() / w.sum()
        s2 = ((w * ((g[0] - my) ** 2 + (g[1] - mx) ** 2)).sum() / w.sum()) / 2
        if s2 > 0:
            v.append(2.3548 * math.sqrt(s2))
        if len(v) >= n:
            break
    return float(np.median(v)) if v else float("nan")


def _spostamento(p, q, raggio=150, n=80):
    """Spostamento (dx, dy) più votato fra le stelle p e q: a voti, robusto anche con poco segnale."""
    dx = (q[0][None, :n] - p[0][:n, None]).ravel()
    dy = (q[1][None, :n] - p[1][:n, None]).ravel()
    k = (np.abs(dx) < raggio) & (np.abs(dy) < raggio)
    H, ex, ey = np.histogram2d(dx[k], dy[k], bins=raggio, range=[[-raggio, raggio], [-raggio, raggio]])
    H = H + np.roll(H, 1, 0) + np.roll(H, 1, 1) + np.roll(np.roll(H, 1, 0), 1, 1)
    i, j = np.unravel_index(H.argmax(), H.shape)
    return ex[i], ey[j], int(H.max())


def allinea(rif, mov):
    """Trasformazione affine M (3×2) che porta i pixel dell'immagine di riferimento in quelli dell'immagine mossa:
    [x_mov, y_mov] = [x, y, 1] @ M. Restituisce (M, stelle in comune, scarto mediano in pixel) o None."""
    if len(rif[0]) < 5 or len(mov[0]) < 5:
        return None
    dx, dy, voti = _spostamento(rif, mov)
    if voti < 5:
        return None
    t = cKDTree(np.c_[mov[0], mov[1]])
    A = np.c_[rif[0], rif[1], np.ones(len(rif[0]))]
    M = np.array([[1.0, 0.0], [0.0, 1.0], [dx + 0.5, dy + 0.5]])
    k = None
    for tol in (4.0, 2.5, 1.5, 1.2):
        d, ii = t.query(A @ M)
        k = d < tol
        if k.sum() < 5:
            return None
        M, *_ = np.linalg.lstsq(A[k], np.c_[mov[0][ii[k]], mov[1][ii[k]]], rcond=None)
    d, ii = t.query(A @ M)
    k = d < 1.2
    return M, int(k.sum()), float(np.median(d[k])) if k.any() else 99.0


def ricampiona(a, M, forma):
    yy, xx = np.mgrid[0:forma[0], 0:forma[1]].astype(float)
    mx = M[0, 0] * xx + M[1, 0] * yy + M[2, 0]
    my = M[0, 1] * xx + M[1, 1] * yy + M[2, 1]
    return ndimage.map_coordinates(a, [my, mx], order=1, cval=np.nan)


# =========================================================================== astrometria con Gaia
def tangente(ra, dec, ra0, dec0):
    r, d, r0, d0 = map(np.radians, (ra, dec, ra0, dec0))
    c = np.sin(d) * np.sin(d0) + np.cos(d) * np.cos(d0) * np.cos(r - r0)
    xi = np.cos(d) * np.sin(r - r0) / c
    eta = (np.sin(d) * np.cos(d0) - np.cos(d) * np.sin(d0) * np.cos(r - r0)) / c
    return np.degrees(xi), np.degrees(eta)


def da_tangente(xi, eta, ra0, dec0):
    xi, eta = np.radians(xi), np.radians(eta)
    r0, d0 = np.radians(ra0), np.radians(dec0)
    den = np.cos(d0) - eta * np.sin(d0)
    ra = r0 + np.arctan2(xi, den)
    dec = np.arctan2(np.sin(d0) + eta * np.cos(d0), np.hypot(xi, den))
    return np.degrees(ra) % 360, np.degrees(dec)


def _triangoli(P, k=5):
    import itertools
    t = cKDTree(P)
    _, nn = t.query(P, k=min(k, len(P)))
    insieme = set()
    for riga in nn:
        for c in itertools.combinations(riga, 3):
            insieme.add(tuple(sorted(c)))
    L, I = [], []
    for a, b, c in sorted(insieme):
        p = P[[a, b, c]]
        s = np.array([np.linalg.norm(p[1] - p[2]), np.linalg.norm(p[0] - p[2]), np.linalg.norm(p[0] - p[1])])
        if s.min() < 3:
            continue
        o = np.argsort(s)
        s = s[o]
        L.append((s[2] / s[1], s[1] / s[0], s[2]))
        I.append(np.array([a, b, c])[o])
    return np.array(L).reshape(-1, 3), np.array(I).reshape(-1, 3)


def _affine(A, B):
    M, *_ = np.linalg.lstsq(np.c_[A, np.ones(len(A))], B, rcond=None)
    return M


def risolvi_campo(xy, catalogo, ra0, dec0, scala_arcsec, forma, avvisa=print):
    """Soluzione astrometrica a triangoli (simile a astroalign): xy = stelle rilevate (le più luminose prima),
    catalogo = array (ra, dec, G) ordinato per G. Restituisce il WCS (dict) o None."""
    if catalogo is None or len(catalogo) < 6 or len(xy) < 6:
        return None
    sc = scala_arcsec / 3600.0
    xi, eta = tangente(catalogo[:, 0], catalogo[:, 1], ra0, dec0)
    uv_tutti = np.c_[xi, eta] / sc
    Ld, Id = _triangoli(xy[:30])
    if len(Ld) == 0:
        return None
    albero_xy = cKDTree(xy[:80])
    migliore = (0, None)
    limiti = sorted(set([10.5, 11.5, 12.5, 13.5, float(catalogo[:, 2].max())]))
    for gmax in limiti:
        sel = np.nonzero(catalogo[:, 2] <= gmax)[0][:400]
        if len(sel) < 6:
            continue
        uv = uv_tutti[sel]
        Lc, Ic = _triangoli(uv, k=6)
        if len(Lc) == 0:
            continue
        t = cKDTree(Lc[:, :2])
        candidati = t.query_ball_point(Ld[:, :2], r=0.02)
        for i, js in enumerate(candidati):
            for j in js:
                rapporto = Ld[i, 2] / Lc[j, 2]
                if not 0.85 < rapporto < 1.18:          # la scala è nota (±15 %)
                    continue
                M = _affine(uv[Ic[j]], xy[Id[i]])
                P = np.c_[uv, np.ones(len(uv))] @ M
                d, _ = albero_xy.query(P)
                n = int((d < 2.5).sum())
                if n > migliore[0]:
                    migliore = (n, M, sel)
        if migliore[0] >= 10:
            break
    n, M, sel = migliore[0], migliore[1], migliore[2] if migliore[1] is not None else None
    if M is None or n < 6:
        avvisa(f"astrometria: nessuna soluzione (al massimo {n} stelle in comune)")
        return None
    # rifinitura con tutte le stelle del catalogo e tutte le rilevate
    albero = cKDTree(xy)
    uv = uv_tutti
    for tol in (3.0, 2.0, 1.5):
        P = np.c_[uv, np.ones(len(uv))] @ M
        d, ii = albero.query(P)
        k = d < tol
        if k.sum() < 6:
            break
        M = _affine(uv[k], xy[ii[k]])
    P = np.c_[uv, np.ones(len(uv))] @ M
    d, ii = albero.query(P)
    k = d < 1.5
    if k.sum() < 6:
        avvisa("astrometria: soluzione non confermata")
        return None
    cat_ra, cat_dec = catalogo[k, 0], catalogo[k, 1]
    px = xy[ii[k]]
    # WCS TAN con il punto di tangenza al centro dell'immagine (due giri)
    cx, cy = (forma[1] - 1) / 2.0, (forma[0] - 1) / 2.0
    L = M[:2].T
    centro = np.linalg.solve(L, np.array([cx, cy]) - M[2]) * sc
    ra_c, dec_c = da_tangente(centro[0], centro[1], ra0, dec0)
    for _ in range(3):
        xi, eta = tangente(cat_ra, cat_dec, ra_c, dec_c)
        A = np.c_[px[:, 0] - cx, px[:, 1] - cy]
        CD, *_ = np.linalg.lstsq(A, np.c_[xi, eta], rcond=None)    # [xi, eta] = [dx, dy] @ CD
        res = np.c_[xi, eta] - A @ CD
        off = np.median(res, axis=0)
        ra_c, dec_c = da_tangente(off[0], off[1], ra_c, dec_c)
    xi, eta = tangente(cat_ra, cat_dec, ra_c, dec_c)
    A = np.c_[px[:, 0] - cx, px[:, 1] - cy]
    CD, *_ = np.linalg.lstsq(A, np.c_[xi, eta], rcond=None)
    scarto = np.hypot(*(np.c_[xi, eta] - A @ CD).T) * 3600
    cd = CD.T                       # cd @ [dx, dy] = [xi, eta]
    scala = math.sqrt(abs(np.linalg.det(cd))) * 3600
    rot = math.degrees(math.atan2(cd[0, 1], cd[1, 1]))
    distanza = math.degrees(math.acos(max(-1, min(1, math.sin(math.radians(dec0)) * math.sin(math.radians(dec_c))
                                                   + math.cos(math.radians(dec0)) * math.cos(math.radians(dec_c))
                                                   * math.cos(math.radians(ra_c - ra0)))))) * 60
    w = dict(crval=(float(ra_c), float(dec_c)), crpix=(cx + 1, cy + 1), cd=cd.tolist(), stelle=int(k.sum()),
             scarto_arcsec=float(np.median(scarto)), scala=float(scala), rotazione=float(rot),
             specchiata=bool(np.linalg.det(cd) > 0), distanza_dal_bersaglio_arcmin=float(distanza))
    avvisa(f"astrometria: {w['stelle']} stelle Gaia, scarto {w['scarto_arcsec']:.2f}″, scala {scala:.2f}″/pixel, "
           f"centro a {distanza:.0f}′ dalle coordinate dell'intestazione")
    return w


def wcs_intestazione(w):
    if not w:
        return []
    cd = w["cd"]
    return [("WCSAXES", 2), ("CTYPE1", "RA---TAN"), ("CTYPE2", "DEC--TAN"), ("CUNIT1", "deg"), ("CUNIT2", "deg"),
            ("RADESYS", "ICRS"), ("EQUINOX", 2000.0),
            ("CRVAL1", w["crval"][0], "RA at reference pixel"), ("CRVAL2", w["crval"][1], "Dec at reference pixel"),
            ("CRPIX1", w["crpix"][0]), ("CRPIX2", w["crpix"][1]),
            ("CD1_1", cd[0][0]), ("CD1_2", cd[0][1]), ("CD2_1", cd[1][0]), ("CD2_2", cd[1][1]),
            ("ASTRSTAR", w["stelle"], "Gaia DR3 stars used for the solution"),
            ("ASTRRMS", round(w["scarto_arcsec"], 3), "median residual (arcsec)")]


def pixel_a_cielo(w, x, y):
    """x, y con 0 = centro del primo pixel."""
    cd = np.array(w["cd"])
    dx = np.asarray(x, float) - (w["crpix"][0] - 1)
    dy = np.asarray(y, float) - (w["crpix"][1] - 1)
    xi = cd[0, 0] * dx + cd[0, 1] * dy
    eta = cd[1, 0] * dx + cd[1, 1] * dy
    return da_tangente(xi, eta, *w["crval"])


# --------------------------------------------------------------------------- catalogo Gaia (rete, con cache)
class _SoloIPv4:
    """Lezione di Raggi X: da casa di Edoardo l'IPv6 verso alcuni server fa aspettare 40–90 s."""

    def __enter__(self):
        self._vecchio = socket.getaddrinfo

        def solo4(host, *a, **k):
            r = self._vecchio(host, *a, **k)
            r4 = [x for x in r if x[0] == socket.AF_INET]
            return r4 or r
        socket.getaddrinfo = solo4
        return self

    def __exit__(self, *a):
        socket.getaddrinfo = self._vecchio


def _scarica(url, dati=None, timeout=90):
    """Scarica con un tempo massimo TOTALE (il timeout di urllib vale per ogni singola lettura: un server che
    manda i dati a gocce, o niente dopo l'intestazione come VizieR Harvard il 6/12, non finiva mai)."""
    rich = urllib.request.Request(url, data=dati, headers={"User-Agent": UA})
    fine = time.time() + timeout
    pezzi = []
    with _SoloIPv4():
        with urllib.request.urlopen(rich, timeout=min(timeout, 30), context=ssl.create_default_context()) as r:
            while True:
                if time.time() > fine:
                    raise TimeoutError(f"più di {timeout} s")
                b = r.read(65536)
                if not b:
                    break
                pezzi.append(b)
    return b"".join(pezzi).decode("utf-8", "replace")


def _leggi_vizier_tsv(testo):
    righe = [r for r in testo.splitlines() if r and not r.startswith("#")]
    for n, r in enumerate(righe):
        nomi = [x.strip() for x in r.split("\t")]
        if "RA_ICRS" in nomi and "Gmag" in nomi:
            dati = []
            for x in righe[n + 3:]:
                v = x.split("\t")
                try:
                    dati.append((float(v[nomi.index("RA_ICRS")]), float(v[nomi.index("DE_ICRS")]),
                                 float(v[nomi.index("Gmag")])))
                except (ValueError, IndexError):
                    continue
            return np.array(dati).reshape(-1, 3)
    raise ValueError("risposta di VizieR senza tabella")


def _leggi_csv_gaia(testo):
    dati = []
    for r in testo.splitlines()[1:]:
        v = r.split(",")
        try:
            dati.append((float(v[0]), float(v[1]), float(v[2])))
        except (ValueError, IndexError):
            continue
    return np.array(dati).reshape(-1, 3)


RAGGIO_GAIA = 1.1        # gradi: mezza diagonale del campo (0,6°) + errore di puntamento (0,45° nella prova vera)
GMAX_GAIA = 12.5
TEMPO_GAIA = {"VizieR (Harvard)": 60, "Gaia ESA": 150}


def servizi_gaia(ra, dec, raggio=RAGGIO_GAIA, gmax=GMAX_GAIA):
    """[(nome, funzione senza argomenti che restituisce l'array (ra, dec, G))]: prima VizieR Harvard, poi l'ESA."""
    return [
        ("VizieR (Harvard)", lambda: _leggi_vizier_tsv(_scarica(
            "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv?" + urllib.parse.urlencode(
                {"-source": "I/355/gaiadr3", "-c": f"{ra:.5f} {dec:+.5f}", "-c.rd": f"{raggio:.2f}",
                 "-out": "RA_ICRS,DE_ICRS,Gmag", "Gmag": f"<{gmax}", "-out.max": "20000"}),
            timeout=TEMPO_GAIA["VizieR (Harvard)"]))),
        ("Gaia ESA", lambda: _leggi_csv_gaia(_scarica(
            "https://gea.esac.esa.int/tap-server/tap/sync", urllib.parse.urlencode(
                {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv",
                 "QUERY": f"SELECT ra,dec,phot_g_mean_mag FROM gaiadr3.gaia_source WHERE "
                          f"1=CONTAINS(POINT(ra,dec),CIRCLE({ra:.5f},{dec:.5f},{raggio:.2f})) AND "
                          f"phot_g_mean_mag<{gmax}"}).encode(), timeout=TEMPO_GAIA["Gaia ESA"]))),
    ]


def catalogo_gaia(ra, dec, raggio=RAGGIO_GAIA, gmax=GMAX_GAIA, avvisa=print, rete=True, cache=None):
    """Stelle Gaia DR3 (ra, dec, G) attorno a (ra, dec), ordinate per G. Cache su disco; rete: prima lo specchio
    VizieR di Harvard (da casa di Edoardo Strasburgo non risponde), poi l'archivio Gaia dell'ESA."""
    cache = Path(cache or CACHE)
    nome = nome_cache_gaia(ra, dec, raggio, gmax, cache)
    if nome.exists():
        return np.load(nome)
    # una cache vicina (stesso bersaglio, altra notte) va bene lo stesso
    for p in cache.glob("gaia_*.npy") if cache.exists() else []:
        try:
            _, r2, d2, rg, gm = p.stem.split("_")
            if float(rg) >= raggio and float(gm) >= gmax and \
                    math.hypot((float(r2) - ra) * math.cos(math.radians(dec)), float(d2) - dec) < float(rg) - raggio + 0.05:
                return np.load(p)
        except ValueError:
            continue
    if not rete:
        return None
    errori = []
    tentativi = servizi_gaia(ra, dec, raggio, gmax)
    for nome_servizio, funzione in tentativi:
        try:
            t0 = time.time()
            avvisa(f"chiedo le stelle Gaia a {nome_servizio}…")
            c = funzione()
            if len(c) < 5:
                raise ValueError(f"solo {len(c)} stelle")
            c = c[np.argsort(c[:, 2])]
            cache.mkdir(parents=True, exist_ok=True)
            np.save(nome, c)
            avvisa(f"{len(c)} stelle Gaia da {nome_servizio} in {time.time() - t0:.0f} s")
            return c
        except Exception as e:
            errori.append(f"{nome_servizio}: {type(e).__name__}: {e}")
            avvisa(f"{nome_servizio} non risponde ({type(e).__name__})")
    avvisa("stelle Gaia non disponibili: " + " | ".join(errori))
    return None


def nome_cache_gaia(ra, dec, raggio=RAGGIO_GAIA, gmax=GMAX_GAIA, cache=None):
    return Path(cache or CACHE) / f"gaia_{ra:07.3f}_{dec:+07.3f}_{raggio:.1f}_{gmax:.1f}.npy"


def salva_cache_gaia(ra, dec, catalogo, raggio=RAGGIO_GAIA, gmax=GMAX_GAIA, cache=None):
    p = nome_cache_gaia(ra, dec, raggio, gmax, cache)
    p.parent.mkdir(parents=True, exist_ok=True)
    np.save(p, np.asarray(catalogo))
    return p


# =========================================================================== elaborazione di una serie
def sistema_solare(i):
    b = bersaglio(nome_oggetto(i))
    return bool(b and b[3] == "sistema solare")


def elabora_serie(g, archivio=ARCHIVIO, avvisa=print, rete=True, usa_dark=True, astrometria=True, fermo=None,
                  catalogo=None, contrasto="normale"):
    """Elabora una serie (lista di info). Scrive in <oggetto>/<data>/elaborate/ e restituisce il riassunto."""
    archivio = Path(archivio)
    uscita = cartella_serie(g, archivio)
    uscita.mkdir(parents=True, exist_ok=True)
    darks = [i for i in pose_archivio(archivio) if i["dark"]] if usa_dark else []
    nome = nome_oggetto(g[0])
    avvisa(f"elaboro {nome}: {len(g)} pose del {g[0]['ut']:%d/%m/%Y} ({g[0]['telescopio']})")
    pose = []
    for i in g:
        if fermo is not None and fermo.is_set():
            raise RuntimeError("fermato")
        d = scegli_dark(i, darks) if usa_dark else None
        h, a, note = calibra(i, d, avvisa)
        x, y, fl, s = stelle(a)
        pose.append(dict(info=i, h=h, a=a, stelle=(x, y, fl), rumore=s, note=note, fwhm=fwhm(a, x, y),
                         dark=d["nome"] if d else ""))
        pose[-1]["vuota"] = stelle_sicure((x, y, fl, s)) < MIN_STELLE and not sistema_solare(i)
        avvisa(f"  {i['nome']}: {i['filtro']}, {len(x)} stelle, FWHM {pose[-1]['fwhm']:.1f} px, " + ", ".join(note)
               + (" – POSA VUOTA (nuvole?): esclusa" if pose[-1]["vuota"] else ""))
    piene = [p for p in pose if not p["vuota"]]
    if not piene:
        # 1.3: serie tutta vuota → niente immagini, solo il riassunto che lo dice
        for p in pose:
            p["M"] = None
        for vecchio in list(uscita.glob("*.fits")) + list(uscita.glob("*.png")):
            vecchio.unlink()
        riassunto = dict(versione=VERSIONE, oggetto=nome, data=g[0]["ut"].strftime("%Y-%m-%d"),
                         telescopio=g[0]["telescopio"], vuota=True, filtri=[], wcs=None, file=[],
                         pose=[_riga_posa(p) for p in pose], quando=dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
        (uscita / "riassunto.json").write_text(json.dumps(riassunto, ensure_ascii=False, indent=1), encoding="utf-8")
        avvisa(f"serie VUOTA: nessuna posa con almeno {MIN_STELLE} stelle (cielo coperto?). Si può cancellare.")
        return riassunto
    # riferimento: la posa senza filtro (più segnale), altrimenti quella con più stelle
    chiara = [p for p in piene if p["info"]["filtro"].lower() == "clear"]
    rif = chiara[0] if chiara else max(piene, key=lambda p: len(p["stelle"][0]))
    forma = rif["a"].shape
    for p in pose:
        if p["vuota"]:
            p["M"] = None
            continue
        if p is rif:
            p["M"], p["comuni"], p["scarto"] = np.array([[1.0, 0], [0, 1.0], [0, 0]]), len(p["stelle"][0]), 0.0
        else:
            r = allinea(rif["stelle"], p["stelle"])
            if r is None:
                p["M"] = None
                avvisa(f"  {p['info']['nome']}: allineamento NON riuscito (troppe poche stelle): posa esclusa")
                continue
            p["M"], p["comuni"], p["scarto"] = r
        p["allineata"] = ricampiona(p["a"], p["M"], forma) if p is not rif else p["a"].copy()
        sx, sy = p["M"][2]
        p["spostamento"] = (float(sx), float(sy))
        avvisa(f"  {p['info']['nome']}: spostamento {sx:+.1f}, {sy:+.1f} px, {p['comuni']} stelle in comune, "
               f"scarto {p['scarto']:.2f} px")
    buone = [p for p in pose if p.get("M") is not None]
    # somma per filtro (media; con 3 o più pose, mediana per togliere satelliti e raggi cosmici)
    per_filtro = {}
    for p in buone:
        per_filtro.setdefault(p["info"]["filtro"].strip().lower(), []).append(p)
    somme = {}
    for f, lista in per_filtro.items():
        pila = np.array([p["allineata"] for p in lista])
        if len(lista) == 1:
            somme[f] = pila[0]
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)       # bordi senza dati (NaN in tutte le pose)
                somme[f] = np.nanmedian(pila, axis=0) if len(lista) >= 3 else np.nanmean(pila, axis=0)
    # astrometria sulla posa di riferimento
    w = None
    if astrometria:
        i0 = rif["info"]
        if i0["ra"] is not None and i0["dec"] is not None:
            cat = catalogo if catalogo is not None else catalogo_gaia(i0["ra"], i0["dec"], avvisa=avvisa, rete=rete)
            if cat is not None:
                x, y, fl = rif["stelle"]
                w = risolvi_campo(np.c_[x, y], cat, i0["ra"], i0["dec"], i0["scala"], forma, avvisa)
        else:
            avvisa("astrometria: l'intestazione non ha RA/DEC")
    # file FITS calibrati e allineati
    data = g[0]["ut"].strftime("%Y-%m-%d")
    base = f"{nome_cartella(nome)}_{data}_{g[0]['telescopio']}"
    scritti = []
    for f, im in somme.items():
        lista = per_filtro[f]
        h0 = lista[0]["h"]
        voci = [(k, h0[k]) for k in ("OBJECT", "TELESCOP", "INSTRUME", "FILTER", "OBSERVAT", "LATITUDE", "LONGITUD",
                                      "HEIGHT", "IM_SCALE", "XBINNING", "YBINNING", "FOCALLEN", "ORIGIN", "REFERENC",
                                      "DATE-OBS", "UT-OBS", "MJD-OBS") if k in h0]
        voci += [("EXPTIME", sum(p["info"]["posa"] for p in lista) / len(lista), "seconds (mean of combined frames)"),
                 ("NCOMBINE", len(lista), "frames combined"), ("BUNIT", "counts"),
                 ("CREATOR", f"Le mie foto {VERSIONE}"), ("AUTHOR", FIRMA), ("CREDIT", "MicroObservatory, CfA")]
        voci += wcs_intestazione(w)
        storia = [f"Dark-subtracted, hot pixels fixed, aligned on stars ({len(lista)} frame(s)): "
                  + "; ".join(f"{p['info']['nome']} {p['dark'] or 'no dark'}" for p in lista)]
        p = scrivi_fits(uscita / f"{base}_{f}.fits", np.nan_to_num(im, nan=0.0).astype(np.float32), voci, storia)
        scritti.append(str(p))
    # immagine a colori o in bianco e nero
    # 1.3: le immagini vecchie di questa serie (filtri che ora non ci sono più) si tolgono
    for vecchio in uscita.glob(f"{base}_*"):
        if str(vecchio) not in scritti and vecchio.suffix in (".fits", ".png"):
            vecchio.unlink()
    immagini = crea_immagini(somme, w, nome, g, uscita, base, avvisa, contrasto=contrasto)
    scritti += immagini
    vuote = sum(1 for p in pose if p["vuota"])
    riassunto = dict(
        versione=VERSIONE, oggetto=nome, data=data, telescopio=g[0]["telescopio"], vuote=vuote,
        pose=[_riga_posa(p) for p in pose],
        filtri=sorted(somme), wcs=w, file=[os.path.relpath(s, archivio) for s in scritti],
        quando=dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
    (uscita / "riassunto.json").write_text(json.dumps(riassunto, ensure_ascii=False, indent=1), encoding="utf-8")
    avvisa(f"fatto: {len(scritti)} file in {uscita}")
    return riassunto


# =========================================================================== cancellazione (1.3)
def file_della_serie(g, archivio=ARCHIVIO):
    """Quello che «Cancella la serie» toglie: le pose originali della serie (non i dark, che servono ad altre
    serie) e la sua cartella elaborate/<ora>UT_<telescopio>/. Le somme di più notti restano."""
    archivio = Path(archivio)
    originali = [Path(i["file"]) for i in g]
    # anche i doppioni dello stesso contenuto (es. «…(1).FITS»)
    chiavi = {chiave_posa(i) for i in g}
    cartelle = {Path(i["file"]).parent for i in g}
    for c in cartelle:
        for f in trova_fits(c):
            if f not in originali:
                try:
                    if chiave_posa(info_posa(f)) in chiavi:
                        originali.append(f)
                except Exception:
                    pass
    elaborate = cartella_serie(g, archivio)
    return originali, (elaborate if elaborate.exists() else None)


def _al_cestino(p):
    """Sposta nel cestino di Ubuntu (gio trash); True se riuscito."""
    try:
        import subprocess
        env = dict(os.environ)
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
        r = subprocess.run(["gio", "trash", str(p)], capture_output=True, text=True, timeout=60, env=env)
        return r.returncode == 0 and not Path(p).exists()
    except Exception:
        return False


def cancella_serie(g, archivio=ARCHIVIO, avvisa=print, cestino=True):
    """Toglie la serie dall'archivio (nel cestino, se si può). Restituisce il numero di file e cartelle tolti."""
    archivio = Path(archivio)
    originali, elaborate = file_della_serie(g, archivio)
    tolti = 0
    nel_cestino = cestino
    for p in originali + ([elaborate] if elaborate else []):
        if not p.exists():
            continue
        if not (cestino and _al_cestino(p)):
            nel_cestino = False
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        tolti += 1
    # cartelle rimaste vuote (originali/, elaborate/, la data, l'oggetto)
    for c in sorted({p.parent for p in originali} | ({elaborate.parent} if elaborate else set()), key=lambda x: -len(x.parts)):
        for d in (c, c.parent, c.parent.parent):
            try:
                if d != archivio and archivio in d.parents and d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
            except OSError:
                pass
    aggiorna_catalogo(archivio)
    avvisa(f"serie {nome_oggetto(g[0])} del {g[0]['ut']:%d/%m/%Y} tolta: {tolti} elementi "
           + ("nel cestino" if nel_cestino else "cancellati"))
    return tolti


# =========================================================================== somma di più notti (1.2)
def serie_dello_stesso_oggetto(gruppi, nome):
    return [g for g in gruppi if nome_oggetto(g[0]) == nome]


def leggi_riassunto(g, archivio=ARCHIVIO):
    p = cartella_serie(g, archivio) / "riassunto.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _filtro_da_file(nome):
    return nome.rsplit("_", 1)[-1].replace(".fits", "")


def somma_notti(gruppi, archivio=ARCHIVIO, avvisa=print, rete=True, usa_dark=True, astrometria=True, fermo=None,
                contrasto="normale"):
    """Somma le serie (già elaborate o no) dello stesso oggetto prese in notti diverse.
    Allineamento sulle stelle della posa di riferimento di ogni notte (Clear se c'è), luminosità riportata a quella
    della notte di riferimento con le stelle in comune, media pesata (mediana da 3 notti in su)."""
    archivio = Path(archivio)
    gruppi = sorted(gruppi, key=lambda g: g[0]["ut"])
    if len(gruppi) < 2:
        raise ValueError("servono almeno due notti dello stesso oggetto")
    nome = nome_oggetto(gruppi[0][0])
    riassunti = []
    for g in gruppi:
        if fermo is not None and fermo.is_set():
            raise RuntimeError("fermato")
        r = leggi_riassunto(g, archivio)
        try:
            vecchia = r is not None and tuple(int(x) for x in str(r.get("versione", "0")).split(".")) < (1, 3)
        except ValueError:
            vecchia = True
        if vecchia:
            # 1.3: le serie elaborate prima non sapevano riconoscere le pose vuote: si rifanno
            avvisa(f"la serie del {g[0]['ut']:%d/%m} è stata elaborata con la {r.get('versione')}: la rifaccio")
            r = None
        if r is None:
            if not vecchia:
                avvisa(f"la serie del {g[0]['ut']:%d/%m} non è ancora elaborata: la elaboro prima")
            r = elabora_serie(g, archivio, avvisa, rete=rete, usa_dark=usa_dark, astrometria=astrometria, fermo=fermo,
                              contrasto=contrasto)
        if r.get("vuota") or not r.get("file"):
            avvisa(f"  notte del {g[0]['ut']:%d/%m}: serie vuota (cielo coperto?) – esclusa")
            continue
        riassunti.append((g, r))
    notti = []
    for g, r in riassunti:
        immagini = {}
        for f in r["file"]:
            if f.endswith(".fits"):
                _, a = leggi_fits(archivio / f)
                a = np.where(a == 0, np.nan, a)          # 0 = bordo senza dati (scritto così da elabora_serie)
                immagini[_filtro_da_file(f)] = a
        if not immagini:
            continue
        chiave = "clear" if "clear" in immagini else sorted(immagini)[0]
        st = stelle(np.nan_to_num(immagini[chiave]), 300)
        if stelle_sicure(st) < MIN_STELLE:
            avvisa(f"  notte del {g[0]['ut']:%d/%m}: solo {stelle_sicure(st)} stelle sicure – esclusa")
            continue
        notti.append(dict(g=g, r=r, immagini=immagini, chiave=chiave, stelle=st[:3]))
    if len(notti) < 2:
        raise ValueError("meno di due notti con immagini elaborate")
    # riferimento: la notte con astrometria e più stelle
    rif = max(notti, key=lambda n: (bool(n["r"].get("wcs")), len(n["stelle"][0])))
    forma = rif["immagini"][rif["chiave"]].shape
    usate = []
    for n in notti:
        if n is rif:
            n["M"], n["scala"], n["comuni"], n["scarto"] = np.array([[1.0, 0], [0, 1.0], [0, 0]]), 1.0, len(n["stelle"][0]), 0.0
        else:
            a = allinea(rif["stelle"], n["stelle"])
            if a is None:
                avvisa(f"  notte del {n['g'][0]['ut']:%d/%m}: allineamento NON riuscito (campo diverso?): esclusa")
                continue
            n["M"], n["comuni"], n["scarto"] = a
            # luminosità: rapporto dei flussi delle stelle in comune (trasparenza diversa da una notte all'altra)
            P = np.c_[rif["stelle"][0], rif["stelle"][1], np.ones(len(rif["stelle"][0]))] @ n["M"]
            d, ii = cKDTree(np.c_[n["stelle"][0], n["stelle"][1]]).query(P)
            k = d < 1.5
            rapporti = rif["stelle"][2][k] / np.maximum(n["stelle"][2][ii[k]], 1e-6)
            n["scala"] = float(np.median(rapporti)) if k.sum() >= 5 else 1.0
        usate.append(n)
        avvisa(f"  notte del {n['g'][0]['ut']:%d/%m} ({n['g'][0]['telescopio']}): spostamento "
               f"{n['M'][2, 0]:+.1f}, {n['M'][2, 1]:+.1f} px, {n['comuni']} stelle in comune, luminosità ×{n['scala']:.2f}")
    if len(usate) < 2:
        raise ValueError("si allinea una notte sola: niente da sommare")
    # 1.3: ogni filtro con TUTTE le notti buone che lo hanno (prima: solo i filtri comuni a tutte le notti,
    # comprese quelle vuote → la somma della Rosetta 1–6/12 usciva solo «clear»)
    filtri = sorted(set().union(*[set(n["immagini"]) for n in usate]), key=lambda f: ORDINE_FILTRI.get(f, 9))
    somme, rumori = {}, {}
    for f in filtri:
        pila, pesi = [], []
        for n in usate:
            if f not in n["immagini"]:
                continue
            a = n["immagini"][f]
            a = a - np.nanmedian(a)
            b = a.copy() if n is rif else ricampiona(np.nan_to_num(a, nan=np.nan), n["M"], forma)
            b = b * n["scala"]
            s = rumore(b[np.isfinite(b)]) if np.isfinite(b).any() else 1.0
            pila.append(b)
            pesi.append(1.0 / max(s, 1e-3) ** 2)
        pila = np.array(pila)
        pesi = np.array(pesi)[:, None, None]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            if len(pila) >= 3:
                somme[f] = np.nanmedian(pila, axis=0)
            else:
                ok = np.isfinite(pila)
                somme[f] = np.where(ok.any(axis=0), np.nansum(np.where(ok, pila, 0) * pesi, axis=0)
                                    / np.maximum((ok * pesi).sum(axis=0), 1e-12), np.nan)
            valido = np.isfinite(pila).sum(axis=0) >= max(1, (len(pila) + 1) // 2)
        somme[f] = np.where(valido, somme[f], np.nan)
        rumori[f] = rumore(somme[f][np.isfinite(somme[f])])
    w = rif["r"].get("wcs")
    d1, d2 = usate[0]["g"][0]["ut"], usate[-1]["g"][0]["ut"]
    uscita = archivio / nome_cartella(nome) / "somme" / f"{d1:%Y-%m-%d}_{d2:%Y-%m-%d}_{len(usate)}notti"
    uscita.mkdir(parents=True, exist_ok=True)
    base = f"{nome_cartella(nome)}_{d1:%Y%m%d}-{d2:%Y%m%d}_{len(usate)}notti"
    telescopi = sorted({n["g"][0]["telescopio"] for n in usate})
    scritti = []
    for f, im in somme.items():
        voci = [("OBJECT", nome), ("TELESCOP", "+".join(telescopi)), ("FILTER", f.capitalize()),
                ("NNIGHTS", len(usate), "nights combined"), ("DATE-BEG", d1.strftime("%Y-%m-%dT%H:%M:%S")),
                ("DATE-END", d2.strftime("%Y-%m-%dT%H:%M:%S")), ("BUNIT", "counts (reference night)"),
                ("CREATOR", f"Le mie foto {VERSIONE}"), ("AUTHOR", FIRMA), ("CREDIT", "MicroObservatory, CfA")]
        voci += wcs_intestazione(w)
        storia = ["Sum of nights: " + "; ".join(f"{n['g'][0]['ut']:%Y-%m-%d} {n['g'][0]['telescopio']} x{n['scala']:.3f}"
                                               for n in usate)]
        p = scrivi_fits(uscita / f"{base}_{f}.fits", np.nan_to_num(im, nan=0.0).astype(np.float32), voci, storia)
        scritti.append(str(p))
    titolo = (f"{nome} – MicroObservatory {'+'.join(telescopi)}, {len(usate)} nights "
              f"({d1:%Y-%m-%d} – {d2:%Y-%m-%d}), {{filtri}}")
    for vecchio in uscita.glob(f"{base}_*"):
        if str(vecchio) not in scritti and vecchio.suffix in (".fits", ".png"):
            vecchio.unlink()
    scritti += crea_immagini(somme, w, nome, usate[0]["g"], uscita, base, avvisa, titolo=titolo, contrasto=contrasto)
    # rumore di una notte sola (riferimento) per confronto
    singolo = {f: rumore((rif["immagini"][f] - np.nanmedian(rif["immagini"][f]))[np.isfinite(rif["immagini"][f])])
               for f in somme if f in rif["immagini"]}
    riassunto = dict(
        versione=VERSIONE, oggetto=nome, data=f"{d1:%Y-%m-%d} – {d2:%Y-%m-%d}", telescopio="+".join(telescopi),
        somma=True, notti=len(usate), filtri=list(somme), wcs=w,
        notti_per_filtro={f: sum(1 for n in usate if f in n["immagini"]) for f in somme},
        rumore=rumori, rumore_una_notte=singolo,
        pose=[dict(file=f"notte del {n['g'][0]['ut']:%d/%m/%Y}", filtro=" ".join(sorted(n["immagini"])),
                   ut=n["g"][0]["ut"].strftime("%H:%M:%S"), posa=sum(i["posa"] for i in n["g"]),
                   dark="", stelle=len(n["stelle"][0]), fwhm=float("nan"),
                   spostamento=(float(n["M"][2, 0]), float(n["M"][2, 1])), comuni=n["comuni"],
                   scarto=n["scarto"], usata=True, meteo=None) for n in usate],
        file=[os.path.relpath(s, archivio) for s in scritti], quando=dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
    (uscita / "riassunto.json").write_text(json.dumps(riassunto, ensure_ascii=False, indent=1), encoding="utf-8")
    meglio = ", ".join(f"{f} {singolo[f] / max(rumori[f], 1e-9):.2f}×" for f in rumori if f in singolo)
    avvisa(f"somma di {len(usate)} notti: rumore più basso di {meglio} rispetto a una notte – {len(scritti)} file in "
           f"{uscita.relative_to(archivio)}")
    return riassunto


def _riga_posa(p):
    return dict(file=p["info"]["nome"], filtro=p["info"]["filtro"], ut=p["info"]["ut"].strftime("%H:%M:%S"),
                posa=p["info"]["posa"], dark=p["dark"], stelle=len(p["stelle"][0]),
                fwhm=round(p["fwhm"], 2) if p["fwhm"] == p["fwhm"] else None,
                spostamento=p.get("spostamento"), comuni=p.get("comuni"), scarto=p.get("scarto"),
                usata=p.get("M") is not None, vuota=bool(p.get("vuota")), meteo=p["info"]["meteo"])


# =========================================================================== immagini
def _carattere_pil(dimensione):
    from PIL import ImageFont
    try:
        import matplotlib.font_manager as fm
        return ImageFont.truetype(fm.findfont("DejaVu Sans"), dimensione)
    except Exception:
        try:
            return ImageFont.truetype("DejaVuSans.ttf", dimensione)
        except Exception:
            return ImageFont.load_default()


def orienta(a, w):
    """Ruota/ribalta l'array (riga 0 = basso del FITS) per avere nord in alto ed est a sinistra.
    Restituisce (array con riga 0 = alto dello schermo, descrizione)."""
    b = a[::-1]                                  # riga 0 in alto (come lo mostra un visore FITS)
    if not w:
        return b, "orientamento originale (senza astrometria)"
    cd = np.array(w["cd"])
    # direzioni (in pixel dello schermo: x a destra, y in basso) del nord e dell'est
    inv = np.linalg.inv(cd)
    nord = inv @ np.array([0.0, 1.0])
    est = inv @ np.array([1.0, 0.0])
    nord = np.array([nord[0], -nord[1]])         # y dello schermo verso il basso
    est = np.array([est[0], -est[1]])
    migliore = None
    for k in range(4):
        for spec in (False, True):
            def t(v):
                x, y = v
                for _ in range(k):               # rot90 antiorario dello schermo: (x, y) → (y, -x)
                    x, y = y, -x
                if spec:
                    x = -x
                return np.array([x, y])
            n, e = t(nord), t(est)
            punti = -n[1] / (np.linalg.norm(n) + 1e-12) - e[0] / (np.linalg.norm(e) + 1e-12)
            if migliore is None or punti > migliore[0]:
                migliore = (punti, k, spec)
    _, k, spec = migliore
    c = np.rot90(b, k) if k else b
    if spec:
        c = c[:, ::-1]
    return c, "nord in alto, est a sinistra"


def _stira(c, valido, nero=None, bianco=None, forza=12.0):
    v = c[valido]
    if nero is None:
        nero = np.percentile(v, 25) - 0.5 * rumore(v)
    if bianco is None:
        bianco = np.percentile(v, 99.85)
    n = np.clip((c - nero) / max(bianco - nero, 1e-6), 0, 1)
    return np.arcsinh(n * forza) / np.arcsinh(forza)


def togli_gradiente(c, valido):
    """Toglie un piano inclinato (luce della Luna o del crepuscolo da un lato) stimato sui pixel di cielo:
    solo un piano, così la nebulosa – che è estesa ma non lineare – resta."""
    yy, xx = np.nonzero(valido)
    v = c[yy, xx]
    passo = max(1, len(v) // 40000)
    yy, xx, v = yy[::passo], xx[::passo], v[::passo]
    k = np.ones(len(v), bool)
    for _ in range(3):
        A = np.c_[xx[k], yy[k], np.ones(k.sum())]
        coeff, *_ = np.linalg.lstsq(A, v[k], rcond=None)
        res = v - np.c_[xx, yy, np.ones(len(v))] @ coeff
        s = rumore(res)
        k = np.abs(res) < 2.5 * s                       # niente stelle né nebulosa nella stima
    Y, X = np.mgrid[0:c.shape[0], 0:c.shape[1]]
    return c - (coeff[0] * X + coeff[1] * Y + coeff[2])


def crea_immagini(somme, w, nome, g, uscita, base, avvisa=print, titolo=None, contrasto="normale"):
    from PIL import Image, ImageDraw
    par = CONTRASTI.get(contrasto, CONTRASTI["normale"])
    FORZA = par["forza"]                                 # noqa: N806 (sostituisce quella del modulo)
    scritti = []
    rgb_ok = all(f in somme for f in ("red", "green", "blue"))
    forma = next(iter(somme.values())).shape
    valido = np.all([np.isfinite(v) for v in somme.values()], axis=0)
    # bordo comune (le pose sono spostate): si taglia via la parte senza dati
    righe = np.nonzero(valido.any(axis=1))[0]
    colonne = np.nonzero(valido.any(axis=0))[0]
    taglio = (slice(righe[0], righe[-1] + 1), slice(colonne[0], colonne[-1] + 1)) if len(righe) else (slice(None),) * 2
    if rgb_ok:
        canali = []
        for f in ("red", "green", "blue"):
            c = np.where(valido, somme[f], np.nan)
            c = togli_gradiente(np.nan_to_num(c - np.nanmedian(c)), valido)
            c = ndimage.gaussian_filter(c, par["liscia"])
            canali.append(c)
        # bilanciamento del bianco sulle stelle (mediana delle stelle brillanti = grigio)
        luce = somme.get("clear", sum(canali))
        luce = togli_gradiente(np.nan_to_num(luce - np.nanmedian(luce)), valido)
        st = (luce > np.percentile(luce[valido], 99.6)) & valido & (luce < np.percentile(luce[valido], 99.97))
        livelli = [max(np.median(c[st]), 1e-3) for c in canali]
        canali = [c * (livelli[1] / l) for c, l in zip(canali, livelli)]
        alto = np.percentile(np.array(canali)[:, valido], 99.85)
        rumori = [rumore(c[valido]) for c in canali]
        rgb = np.dstack([_stira(c, valido, nero=-par["nero"] * r, bianco=alto, forza=FORZA) for c, r in zip(canali, rumori)])
        if "clear" in somme:
            # LRGB: la luminanza (più segnale) dalla posa senza filtro, il colore dalle tre filtrate
            Ls = ndimage.gaussian_filter(luce, par["liscia"] * 0.85)
            L = _stira(Ls, valido, nero=-par["nero"] * rumore(Ls[valido]), bianco=np.percentile(Ls[valido], 99.9), forza=FORZA)
            somma = rgb.sum(axis=2, keepdims=True) / 3 + 1e-6
            rgb = np.clip(rgb / somma * L[..., None], 0, 1)
        rgb[~valido] = 0
        img = (rgb[taglio[0], taglio[1]] * 255).astype(np.uint8)
        piatta = None
        titolo_filtri = "R G B" + (" + L" if "clear" in somme else "")
        nome_file = f"{base}_colori.png"
    else:
        f = "clear" if "clear" in somme else sorted(somme)[0]
        c = togli_gradiente(np.nan_to_num(somme[f] - np.nanmedian(somme[f])), valido)
        c = ndimage.gaussian_filter(c, par["liscia"] * 0.85)
        piatta = (_stira(c, valido, nero=-par["nero"] * rumore(c[valido]), bianco=np.percentile(c[valido], 99.9), forza=FORZA) * 255).astype(np.uint8)[taglio[0], taglio[1]]
        img = None
        titolo_filtri = f.capitalize()
        nome_file = f"{base}_{f}.png"
    # orientamento (sull'array con la riga 0 in basso → riga 0 in alto)
    dati = img if img is not None else piatta
    orientata, descr = orienta(dati, _wcs_tagliato(w, taglio))
    pil = Image.fromarray(np.ascontiguousarray(orientata))
    if pil.mode != "RGB":
        pil = pil.convert("RGB")
    # ingrandita 2× per leggere bene le scritte (i pixel restano quelli veri, interpolati)
    pil = pil.resize((pil.width * 2, pil.height * 2), Image.LANCZOS)
    d = ImageDraw.Draw(pil)
    car = _carattere_pil(max(14, pil.height // 42))
    piccolo = _carattere_pil(max(11, pil.height // 60))
    t = g[0]["ut"]
    riga1 = titolo.replace("{filtri}", titolo_filtri) if titolo else \
        f"{nome} – MicroObservatory {g[0]['telescopio']}, {t:%Y-%m-%d} UT, {titolo_filtri}"
    d.text((10, 8), riga1, font=car, fill=(235, 235, 235))
    d.text((10, pil.height - 2 * piccolo.size - 12), CREDITI, font=piccolo, fill=(200, 200, 200))
    d.text((10, pil.height - piccolo.size - 8), FIRMA, font=piccolo, fill=(200, 200, 200))
    if w:
        _frecce(d, pil, piccolo)
    p = uscita / nome_file
    pil.save(p)
    scritti.append(str(p))
    avvisa(f"immagine: {p.name} ({descr})")
    return scritti


def _wcs_tagliato(w, taglio):
    if not w:
        return w
    return w        # il taglio sposta solo il punto di riferimento: per l'orientamento conta solo CD


def _frecce(d, pil, car):
    """Frecce N ed E in basso a destra (l'immagine è già con nord in alto ed est a sinistra)."""
    L = max(30, pil.height // 12)
    x0, y0 = pil.width - L - 25, pil.height - 25
    d.line((x0, y0, x0, y0 - L), fill=(255, 220, 120), width=3)
    d.line((x0, y0, x0 - L, y0), fill=(255, 220, 120), width=3)
    d.text((x0 - car.size // 3, y0 - L - car.size - 4), "N", font=car, fill=(255, 220, 120))
    d.text((x0 - L - car.size - 4, y0 - car.size // 2 - 2), "E", font=car, fill=(255, 220, 120))


# =========================================================================== disegni per la finestra
def disegna_foto(fig, riassunto, archivio=ARCHIVIO):
    ax = fig.add_subplot(111)
    ax.set_axis_off()
    if not riassunto:
        ax.text(0.5, 0.5, "Nessuna serie elaborata.\nImporta i FITS e premi «Elabora la serie».", ha="center",
                va="center", transform=ax.transAxes)
        return
    png = [f for f in riassunto["file"] if f.endswith(".png")]
    if not png:
        ax.text(0.5, 0.5, "Immagine non trovata", ha="center", va="center", transform=ax.transAxes)
        return
    from PIL import Image
    im = np.asarray(Image.open(Path(archivio) / png[0]))
    ax.imshow(im, interpolation="lanczos")
    w = riassunto.get("wcs")
    sotto = f"{riassunto['oggetto']} · {riassunto['data']} · {riassunto['telescopio']}"
    if w:
        sotto += (f" · centro RA {w['crval'][0]:.3f}°, Dec {w['crval'][1]:+.3f}° · {w['stelle']} stelle Gaia, "
                  f"scarto {w['scarto_arcsec']:.1f}″")
    ax.set_title(sotto, fontsize="small")


def disegna_filtri(fig, riassunto, archivio=ARCHIVIO):
    if not riassunto:
        return
    fits = [f for f in riassunto["file"] if f.endswith(".fits")]
    n = len(fits)
    if n == 0:
        return
    col = 2 if n > 1 else 1
    righe = (n + 1) // 2
    for k, f in enumerate(sorted(fits, key=lambda s: ORDINE_FILTRI.get(s.rsplit("_", 1)[-1][:-5], 9))):
        ax = fig.add_subplot(righe, col, k + 1)
        h, a = leggi_fits(Path(archivio) / f)
        v = a[a != 0]
        lo, hi = (np.percentile(v, [5, 99.7]) if v.size else (0, 1))
        ax.imshow(a, origin="lower", cmap="gray", vmin=lo, vmax=hi)
        ax.set_axis_off()
        filtro = str(h.get("FILTER", "")).strip()
        ax.set_title(f"{filtro} · {h.get('NCOMBINE', 1)} pos{'a' if h.get('NCOMBINE', 1) == 1 else 'e'} · rumore {rumore(v):.1f}" if v.size else filtro,
                     fontsize="small")


def disegna_piano(fig, righe, notte):
    """Altezza nel cielo dei bersagli migliori nella notte scelta."""
    ax = fig.add_subplot(111)
    if not righe:
        ax.text(0.5, 0.5, "Nessun bersaglio", ha="center", va="center", transform=ax.transAxes)
        return
    t = righe[0]["tempi"]
    ore = np.array([(x - t[0]).total_seconds() / 3600 for x in t])
    for r in righe[:8]:
        ax.plot(ore, r["altezze"], lw=1.6, label=r["nome_it"][:32])
    buio = righe[0]["buio"]
    ax.fill_between(ore, 0, 90, where=~buio, color="#9ca3af", alpha=0.35, lw=0, label="giorno / crepuscolo")
    ax.axhline(ALTEZZA_MINIMA, color="#b45309", ls="--", lw=1)
    ax.set_ylim(0, 90)
    ax.set_xlim(ore[0], ore[-1])
    passo = 2
    tick = np.arange(0, ore[-1] + 0.01, passo)
    ax.set_xticks(tick)
    ax.set_xticklabels([ora_italiana(t[0] + dt.timedelta(hours=float(h))).strftime("%H:%M") for h in tick])
    ax.set_xlabel("ora italiana")
    ax.set_ylabel("altezza in Arizona (°)")
    ax.set_title(f"Notte del {notte:%d/%m/%Y} all'osservatorio Whipple (Arizona)", fontsize="small")
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize="x-small")


# =========================================================================== pianificatore
def _jd(t):
    return t.timestamp() / 86400.0 + 2440587.5


def sole(t):
    n = _jd(t) - 2451545.0
    L = math.radians((280.460 + 0.9856474 * n) % 360)
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = L + math.radians(1.915) * math.sin(g) + math.radians(0.020) * math.sin(2 * g)
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))) % 360
    dec = math.degrees(math.asin(math.sin(eps) * math.sin(lam)))
    return ra, dec


def luna(t):
    """Posizione della Luna a bassa precisione (~0,5°) e frazione illuminata."""
    n = _jd(t) - 2451545.0
    L0 = 218.316 + 13.176396 * n
    M = math.radians(134.963 + 13.064993 * n)
    F = math.radians(93.272 + 13.229350 * n)
    D = math.radians(297.850 + 12.190749 * n)
    lam = math.radians(L0 + 6.289 * math.sin(M) + 1.274 * math.sin(2 * D - M) + 0.658 * math.sin(2 * D))
    beta = math.radians(5.128 * math.sin(F))
    eps = math.radians(23.439)
    ra = math.degrees(math.atan2(math.sin(lam) * math.cos(eps) - math.tan(beta) * math.sin(eps), math.cos(lam))) % 360
    dec = math.degrees(math.asin(math.sin(beta) * math.cos(eps) + math.cos(beta) * math.sin(eps) * math.sin(lam)))
    rs, ds = sole(t)
    el = separazione(ra, dec, rs, ds)
    return ra, dec, (1 - math.cos(math.radians(el))) / 2


def separazione(r1, d1, r2, d2):
    r1, d1, r2, d2 = map(math.radians, (r1, d1, r2, d2))
    c = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(r1 - r2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def tempo_siderale(t, lon=LON):
    return (280.46061837 + 360.98564736629 * (_jd(t) - 2451545.0) + lon) % 360


def altezza(ra, dec, t, lat=LAT, lon=LON):
    H = math.radians(tempo_siderale(t, lon) - ra)
    la, de = math.radians(lat), math.radians(dec)
    return math.degrees(math.asin(math.sin(la) * math.sin(de) + math.cos(la) * math.cos(de) * math.cos(H)))


def ora_italiana(t):
    try:
        from zoneinfo import ZoneInfo
        return t.astimezone(ZoneInfo("Europe/Rome"))
    except Exception:
        return t + dt.timedelta(hours=1)


def tempi_notte(notte, passo_min=10):
    """Istanti UTC dalle 12 locali (Arizona, UTC−7, niente ora legale) della data alle 12 del giorno dopo."""
    inizio = dt.datetime(notte.year, notte.month, notte.day, 19, 0, tzinfo=dt.timezone.utc)
    return [inizio + dt.timedelta(minutes=passo_min * k) for k in range(int(24 * 60 / passo_min))]


def piano_notte(notte, bersagli=BERSAGLI):
    """Per ogni bersaglio: ore utili (buio e più alto di 30°), altezza massima e ora migliore, Luna."""
    tempi = tempi_notte(notte)
    sole_alt = np.array([altezza(*sole(t), t) for t in tempi])
    buio = sole_alt < SOLE_BUIO
    mezzanotte = tempi[len(tempi) // 2]
    lra, ldec, lfraz = luna(mezzanotte)
    luna_alt = np.array([altezza(lra, ldec, t) for t in tempi])
    righe = []
    for (i, nome, nome_it, tipo, ra, dec) in bersagli:
        r = dict(id=i, nome=nome, nome_it=nome_it, tipo=tipo, consiglio=CONSIGLI.get(tipo, ""), tempi=tempi, buio=buio)
        if ra is None:
            r.update(ore=None, alt_max=None, ora=None, luna=None, altezze=None)
            righe.append(r)
            continue
        alt = np.array([altezza(ra, dec, t) for t in tempi])
        utili = buio & (alt > ALTEZZA_MINIMA)
        r["altezze"] = alt
        r["ore"] = float(utili.sum() * (tempi[1] - tempi[0]).total_seconds() / 3600)
        if utili.any():
            k = int(np.argmax(np.where(utili, alt, -99)))
            r["alt_max"], r["ora"] = float(alt[k]), tempi[k]
        else:
            r["alt_max"], r["ora"] = float(alt[buio].max()) if buio.any() else None, None
        r["luna"] = separazione(ra, dec, lra, ldec)
        righe.append(r)
    righe.sort(key=lambda r: (r["ore"] is None, -(r["ore"] or 0), -(r["alt_max"] or 0)))
    info = dict(luna_frazione=lfraz, luna_ra=lra, luna_dec=ldec, buio_ore=float(buio.sum() * (tempi[1] - tempi[0]).total_seconds() / 3600),
                luna_alta_ore=float((buio & (luna_alt > 0)).sum() * (tempi[1] - tempi[0]).total_seconds() / 3600))
    return righe, info


# --------------------------------------------------------------------------- registro delle richieste
def file_richieste(archivio=ARCHIVIO):
    return Path(archivio) / "richieste.json"


def leggi_richieste(archivio=ARCHIVIO):
    try:
        return json.loads(file_richieste(archivio).read_text(encoding="utf-8"))
    except Exception:
        return []


def aggiungi_richiesta(voce, archivio=ARCHIVIO):
    r = leggi_richieste(archivio)
    voce = dict(voce)
    voce.setdefault("inviata", dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
    r.append(voce)
    p = file_richieste(archivio)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return r


def stato_richieste(archivio=ARCHIVIO, pose=None):
    """Segna come «arrivata» una richiesta se nell'archivio c'è una posa dello stesso oggetto entro 3 giorni."""
    pose = pose if pose is not None else pose_archivio(archivio)
    uscita = []
    for r in leggi_richieste(archivio):
        try:
            quando = dt.datetime.strptime(r["inviata"], "%Y-%m-%d %H:%M")
        except (KeyError, ValueError):
            quando = None
        arrivate = [i for i in pose if not i["dark"] and nome_oggetto(i) == r.get("nome") and quando and
                    -0.5 < (i["ut"].replace(tzinfo=None) - quando).total_seconds() / 86400 < 3.5]
        uscita.append(dict(r, arrivata=len(arrivate)))
    return uscita


# =========================================================================== prove del motore (senza rete)
def campo_finto(seme=1, n=260, spostamento=(0.0, 0.0), forma=(500, 650), fondo=270.0, livello=1.0):
    """Immagine finta da 12 bit con stelle gaussiane: serve alle prove senza dati veri."""
    rng = np.random.default_rng(seme)
    rs = np.random.default_rng(42)          # stesse stelle in tutte le pose
    x = rs.uniform(-80, forma[1] + 80, n)
    y = rs.uniform(-80, forma[0] + 80, n)
    f = 10 ** rs.uniform(2.2, 4.3, n) * livello
    a = np.full(forma, fondo) + rng.normal(0, 3.0, forma)
    yy, xx = np.mgrid[0:forma[0], 0:forma[1]]
    for xi, yi, fi in zip(x + spostamento[0], y + spostamento[1], f):
        if -10 < xi < forma[1] + 10 and -10 < yi < forma[0] + 10:
            x0, x1 = int(max(0, xi - 8)), int(min(forma[1], xi + 9))
            y0, y1 = int(max(0, yi - 8)), int(min(forma[0], yi + 9))
            a[y0:y1, x0:x1] += fi / (2 * math.pi * 1.3 ** 2) * np.exp(
                -((xx[y0:y1, x0:x1] - xi) ** 2 + (yy[y0:y1, x0:x1] - yi) ** 2) / (2 * 1.3 ** 2))
    return np.clip(np.round(a), 0, 4095), (x, y, f)


def crea_serie_finta(cartella, oggetto="Crab Nebula", ra=83.633, dec=22.015, quando=None, telescopio="Cecilia",
                     puntamento=(0.0, 0.0), seme=10, vuota=False):
    """Scrive 4 pose RGB+L e un dark come quelli di MicroObservatory (per l'autotest della finestra) e salva
    il catalogo «Gaia» finto delle stesse stelle nella cache. Restituisce la lista dei file."""
    cartella = Path(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    quando = quando or dt.datetime(2026, 12, 5, 7, 40, tzinfo=dt.timezone.utc)
    file = []
    spost = {"Red": (-2.5, 36.4), "Green": (-1.2, -5.3), "Blue": (-1.1, 2.2), "Clear": (0.0, 0.0)}
    livello = {"Red": 0.5, "Green": 0.4, "Blue": 0.25, "Clear": 1.0}
    for k, (f, s) in enumerate(spost.items()):
        a, (x, y, fl) = campo_finto(seme + k, spostamento=(s[0] + puntamento[0], s[1] + puntamento[1]),
                                    livello=0.0 if vuota else livello[f])
        t = quando + dt.timedelta(minutes=3 * k)
        nome = f"{oggetto.replace(' ', '')[:12]}{t:%y%m%d%H%M%S}.FITS"
        voci = [("OBJECT", oggetto[:12]), ("FILTER", f), ("TELESCOP", telescopio), ("EXPTIME", 60.0),
                ("UT-OBS", t.strftime("%Y-%m-%dT%H:%M:%S.000-0000")), ("RA", ra), ("DEC", dec), ("IM_SCALE", 5.0),
                ("INSTRUME", "Main"), ("OBSERVER", "moguest"), ("ORIGIN", "Center for Astrophysics | Harvard-Smithsonian"),
                ("REFERENC", "https://www.microobservatory.org"), ("WEATHER", 67)]
        file.append(scrivi_fits(cartella / nome, a, voci))
    d = np.full((500, 650), 264.0) + np.random.default_rng(5).normal(0, 1.5, (500, 650))
    t = quando - dt.timedelta(hours=1)
    file.append(scrivi_fits(cartella / f"Dark-{telescopio[0]}-{t:%y%m%d%H%M%S}.FITS", np.round(d),
                            [("OBJECT", f"Dark-{telescopio[0]}-"), ("FILTER", "Opaque"), ("TELESCOP", telescopio),
                             ("EXPTIME", 60.0), ("UT-OBS", t.strftime("%Y-%m-%dT%H:%M:%S.000-0000")), ("RA", 15.0),
                             ("DEC", 30.0), ("REFERENC", "https://www.microobservatory.org")]))
    # catalogo finto: stesse stelle della posa «Clear», scala 5,19″, nord verso le righe basse come nei FITS veri
    _, (x, y, fl) = campo_finto(13)
    sc = 5.19 / 3600
    xi, eta = -sc * (x - 324.5), -sc * (y - 249.5)
    rc, dc = da_tangente(np.array([-0.2]), np.array([0.1]), ra, dec)
    r, d2 = da_tangente(xi, eta, rc[0], dc[0])
    G = 16 - 2.5 * np.log10(fl)
    salva_cache_gaia(ra, dec, np.c_[r, d2, G][np.argsort(G)])
    return file


def autotest_motore(stampa=print):
    """Prove dei calcoli senza rete e senza dati: (riuscite, totali)."""
    import tempfile
    prove = []

    def prova(nome, ok, nota=""):
        prove.append(bool(ok))
        stampa(f"  {'OK  ' if ok else 'NO  '} {nome}" + (f" – {nota}" if nota else ""))

    # 1. FITS: scrittura e rilettura
    with tempfile.TemporaryDirectory() as tmp:
        a = np.arange(12, dtype=float).reshape(3, 4)
        p = scrivi_fits(Path(tmp) / "x.fits", a, [("OBJECT", "Prova 'uno'"), ("EXPTIME", 60.0), ("NCOMBINE", 3)],
                        ["riga di storia"])
        h, b = leggi_fits(p)
        prova("FITS scritto e riletto", np.allclose(a, b) and h["OBJECT"] == "Prova 'uno'" and h["NCOMBINE"] == 3
              and p.stat().st_size % 2880 == 0, f"{p.stat().st_size} byte")
    # 2. date dell'intestazione
    t = _data("2026-12-06T01:53:33.841-0700")
    prova("ora locale con fuso → UT", t == dt.datetime(2026, 12, 6, 8, 53, 33, 841000, tzinfo=dt.timezone.utc), str(t))
    prova("minuti «60» sommati", _data("2026-01-01T09:60:00") == dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.timezone.utc))
    # 3. allineamento su campi finti spostati
    a1, _ = campo_finto(1)
    a2, _ = campo_finto(2, spostamento=(-2.5, 36.4), livello=0.3)
    s1, s2 = stelle(a1 - 270), stelle(a2 - 270)
    r = allinea(s1, s2)
    ok = r is not None and abs(r[0][2, 0] + 2.5) < 0.15 and abs(r[0][2, 1] - 36.4) < 0.15
    prova("allineamento (spostamento −2,5 / +36,4 px, segnale al 30 %)", ok,
          f"trovato {r[0][2, 0]:+.2f}, {r[0][2, 1]:+.2f} con {r[1]} stelle" if r else "nessuno")
    # 4. pixel caldi
    b = a1.copy()
    b[100, 100] += 1500
    c, n = togli_pixel_caldi(b - 270)
    prova("pixel caldo corretto, stelle intatte", abs(c[100, 100] - (a1[100, 100] - 270)) < 30 and
          np.percentile(c, 99.99) > 300, f"{n} corretti")
    # 5. astrometria su un catalogo finto (ruotato e specchiato come le immagini vere)
    ra0, dec0, sc = 97.92, 5.03, 5.19
    _, (x, y, f) = campo_finto(1)
    cd = np.array([[-sc, 0.0], [0.0, -sc]]) / 3600
    cx, cy = 324.5, 249.5
    xi = cd[0, 0] * (x - cx) + cd[0, 1] * (y - cy)
    eta = cd[1, 0] * (x - cx) + cd[1, 1] * (y - cy)
    ra_c, dec_c = da_tangente(np.array([-0.437]), np.array([0.042]), ra0, dec0)
    ra, dec = da_tangente(xi, eta, ra_c[0], dec_c[0])
    G = 16 - 2.5 * np.log10(f)
    cat = np.c_[ra, dec, G][np.argsort(G)]
    w = risolvi_campo(np.c_[s1[0], s1[1]], cat, ra0, dec0, 5.0, a1.shape, stampa)
    ok = w is not None and abs(w["scala"] - sc) < 0.02 and separazione(w["crval"][0], w["crval"][1], ra_c[0], dec_c[0]) < 1 / 3600
    prova("astrometria (centro a 26′ dall'intestazione, scala 5,19″)", ok,
          f"scala {w['scala']:.3f}″, {w['stelle']} stelle" if w else "nessuna soluzione")
    # 6. orientamento: con CD = [[-s,0],[0,-s]] nord è verso le righe basse del FITS
    if w:
        img = np.zeros((500, 650))
        img[480:, :] = 1                        # in alto nel FITS (righe alte) = sud
        o, _ = orienta(img, w)
        prova("nord in alto nell'immagine", o[-10:].mean() > 0.9 and o[:10].mean() < 0.1)
    # 7. pianificatore: altezza della Rosetta all'ora della posa vera (TELALT = 63,35° nell'intestazione)
    t = dt.datetime(2026, 12, 6, 8, 53, 34, tzinfo=dt.timezone.utc)
    h = altezza(97.920711, 5.031046, t)
    prova("altezza calcolata come TELALT del FITS vero", abs(h - 63.349) < 0.3, f"{h:.2f}° (FITS 63,35°)")
    righe, info = piano_notte(dt.date(2026, 12, 6))
    rosetta = next(r for r in righe if r["id"] == "MW33")
    prova("Rosetta visibile in dicembre", (rosetta["ore"] or 0) > 5, f"{rosetta['ore']:.1f} ore utili")
    m42 = next(r for r in righe if r["id"] == "GA2")
    prova("piano: buio fra 9 e 13 ore", 9 < info["buio_ore"] < 13.5, f"{info['buio_ore']:.1f} ore di buio")
    _, _, fr = luna(dt.datetime(2026, 12, 24, 12, tzinfo=dt.timezone.utc))
    prova("Luna piena il 24/12/2026", fr > 0.95, f"illuminata al {100 * fr:.0f} %")
    del m42
    # 8. etichette delle serie ≤ 34 caratteri
    finta = [dict(oggetto="Veil Nebula West", filtro=f, telescopio="Cecilia", ut=t, dark=False) for f in
             ("Red", "Green", "Blue", "Clear")]
    e = etichetta_serie(finta)
    prova("etichetta della serie corta", len(e) <= 34, f"«{e}» ({len(e)})")
    # 9. nomi dell'elenco pubblico → nome italiano (1.4)
    casi = {"Crab Nebula M1": "Nebulosa del Granchio (M 1)", "Spiral Galaxy M33": "Galassia del Triangolo (M 33)",
            "Whirlpool Galaxy M-51": "Galassia Vortice (M 51)", "Pleiades": "Pleiadi (M 45)",
            "Rosette Nebul": "Nebulosa Rosetta", "HATP-32": "HATP-32", "SS Cyg": "SS Cygni",
            "Edge-on Galaxy NGC 891": "NGC 891 (di taglio)", "Cygnus X-1": "Cygnus X-1 (buco nero)",
            "NGC 5457 M101": "Galassia Girandola (M 101)"}
    sbagliati = [f"{k} → {nome_italiano(k)}" for k, v in casi.items() if nome_italiano(k) != v]
    prova("nomi italiani degli oggetti dell'elenco", not sbagliati, "; ".join(sbagliati))
    riuscite = sum(prove)
    stampa(f"  calcoli: {riuscite}/{len(prove)}")
    return riuscite, len(prove)


if __name__ == "__main__":
    autotest_motore()
