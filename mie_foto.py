#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Le mie foto del cielo 1.4 – le immagini fatte apposta per me dai telescopi MicroObservatory
© 2026 Edoardo Battistel · licenza BSD-3

Finestra costruita con la libreria comune finestra_comune.py 1.1.
Uso:
    python3 mie_foto.py                       finestra
    python3 mie_foto.py --autotest            prove dei calcoli + elaborazione + finestra (controlla_finestra)
    python3 mie_foto.py --scala 200           dimensione del testo all'avvio
    python3 mie_foto.py --importa [CARTELLA]  importa i FITS (predefinita ~/Scaricati), senza finestra
    python3 mie_foto.py --elabora             elabora le serie nuove dell'archivio, senza finestra
    python3 mie_foto.py --piano [GIORNI]      bersagli migliori delle prossime notti, senza finestra
    python3 mie_foto.py --prova-rete          prova i due servizi delle stelle Gaia (VizieR Harvard, ESA)
Il programma non invia e non scarica niente da MicroObservatory (il sito non lo permette):
apre solo la pagina del modulo nel browser.
"""
import argparse
import datetime as dt
import json
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

import motore_foto as mf

VERSIONE = mf.VERSIONE
NOME = "Le mie foto del cielo"
BASE = dict(archivio=str(mf.ARCHIVIO), sorgente=str(mf.SCARICATI), dark=True, astrometria=True, contrasto="normale")
PROVE_VERE = Path.home() / "Claude" / "Astropy" / "prove_mie_foto"
TUTTI = "Tutti gli oggetti"


def notti(oggi=None, n=7):
    """(etichetta corta, data) delle prossime notti. La data è quella italiana: una richiesta fatta oggi
    viene eseguita la notte dell'Arizona che comincia stasera (ora italiana)."""
    oggi = oggi or dt.date.today()
    uscita = []
    for k in range(n):
        d = oggi + dt.timedelta(days=k)
        e = f"{d:%d/%m}" + (" stanotte" if k == 0 else " domani" if k == 1 else "")
        uscita.append((e, d))
    return uscita


class Programma:
    def __init__(self, autotest=False, scala=None, rete=True, archivio=None):
        import finestra_comune as fc
        from tkinter import ttk
        import tkinter as tk
        self.fc, self.tk, self.ttk = fc, tk, ttk
        self.autotest = autotest
        self.rete = rete
        f = self.f = fc.Finestra("MieFoto", f"{NOME} {VERSIONE} – MicroObservatory",
                                 programma="mie_foto", icona="mie_foto.png", versione=VERSIONE,
                                 impostazioni_base=BASE, autotest=autotest, scala=scala)
        self.imp = f.impostazioni
        f.stato = lambda testo, _orig=fc.Finestra.stato: _orig(f, self.breve(testo))
        self.archivio = Path(archivio or self.imp.get("archivio") or mf.ARCHIVIO)
        self.pose = []
        self.gruppi = []
        self.etichette = {}           # etichetta della tendina → indice in self.gruppi
        self.oggetti = {}             # 1.4: etichetta della tendina «Oggetto» → nome dell'oggetto (None = tutti)
        self.filtro_oggetto = None
        self.scelta = None            # serie scelta (lista di info)
        self.riassunto = None
        self.righe_piano = []
        self.info_piano = {}
        self.lavoro_carica = None
        self.lavoro_importa = None
        self.lavoro_elabora = None
        self.lavoro_piano = None
        self.aperti = []              # indirizzi aperti nel browser (l'autotest li controlla)
        self.errori = []
        self._costruisci()
        f.radice.after(200, self.carica)
        f.radice.after(400, self.piano)

    # ------------------------------------------------------------------ finestra
    def _costruisci(self):
        fc, ttk, tk, f = self.fc, self.ttk, self.tk, self.f
        pannello = fc.PannelloDiviso(f.corpo)
        pannello.pack(fill="both", expand=True)
        col = self.colonna = fc.ColonnaScorrevole(pannello)
        destra = ttk.Frame(pannello)
        pannello.metti(col, destra)
        i = col.interno
        intro = fc.Etichetta(i, "Le immagini che chiedi ai telescopi MicroObservatory (Arizona): scaricale dall'email, "
                                "importale e il programma le calibra, le allinea e fa il colore.", style="Piccolo.TLabel")
        col.aggiungi(intro)
        f.nascondi_da_scala(intro)
        self.l_archivio = col.aggiungi(fc.Etichetta(i, ""))
        r1 = fc.RigaPulsanti(i)
        self.b_importa = r1.pulsante("Importa da Scaricati", self.importa_scaricati, grande=True)
        col.aggiungi(r1)
        r2 = fc.RigaPulsanti(i)
        self.b_importa_da = r2.pulsante("Importa da…", self.importa_da)
        self.b_archivio = r2.pulsante("Archivio…", self.scegli_archivio)
        col.aggiungi(r2)
        # 1.4: prima si sceglie l'oggetto, poi la serie (con tanti oggetti l'elenco unico era scomodo)
        self.t_oggetto = col.aggiungi(fc.RigaTendina(i, "Oggetto", [TUTTI], larga=True, comando=self._scelta_oggetto))
        self.t_serie = col.aggiungi(fc.RigaTendina(i, "Serie (data, telescopio, filtri)", ["(nessuna serie)"],
                                                   larga=True, comando=self._scelta_serie))
        self.info_serie = col.aggiungi(fc.Etichetta(i, ""))
        self.s_dark = col.aggiungi(fc.Spunta(i, "Togli il dark (posa al buio dello stesso telescopio)",
                                             tk.BooleanVar(f.radice, value=bool(self.imp.get("dark", True))),
                                             comando=lambda: self.imp.imposta("dark", self.s_dark.get())))
        self.s_astro = col.aggiungi(fc.Spunta(i, "Coordinate vere con le stelle Gaia (serve la rete la prima volta)",
                                              tk.BooleanVar(f.radice, value=bool(self.imp.get("astrometria", True))),
                                              comando=lambda: self.imp.imposta("astrometria", self.s_astro.get())))
        contrasti = list(mf.CONTRASTI)
        c0 = self.imp.get("contrasto", "normale")
        self.t_contrasto = col.aggiungi(fc.RigaTendina(i, "Contrasto dell'immagine", contrasti,
                                                       tk.StringVar(f.radice, value=c0 if c0 in contrasti else contrasti[0]),
                                                       larga=True,
                                                       comando=lambda v: self.imp.imposta("contrasto", v)))
        r3 = fc.RigaPulsanti(i)
        self.b_elabora = r3.pulsante("Elabora la serie", self.elabora, grande=True)
        col.aggiungi(r3)
        r4 = fc.RigaPulsanti(i)
        self.b_nuove = r4.pulsante("Elabora le nuove", self.elabora_nuove)
        self.b_ferma = r4.pulsante("Ferma", self.ferma)
        col.aggiungi(r4)
        r5 = fc.RigaPulsanti(i)
        self.b_somma = r5.pulsante("Somma le notti", self.somma)
        col.aggiungi(r5)
        r6 = fc.RigaPulsanti(i)               # riga a sé: al 200 % due pulsanti lunghi allargherebbero la colonna
        self.b_cancella = r6.pulsante("Cancella la serie…", self.cancella)
        col.aggiungi(r6)
        self.suggerimento = col.aggiungi(fc.Suggerimento(i))
        # collegamenti cliccabili: dove scaricare i FITS (una riga ciascuno: niente Etichetta affiancate)
        self.collegamenti = []
        for testo, url in (("Scarica i FITS: elenco pubblico delle immagini (4 settimane, dark compresi)",
                            mf.ELENCO_PUBBLICO),
                           ("Scarica i dark di Ben e Cecilia (ultimi 30 giorni)", mf.ELENCO_DARK),
                           ("Chiedi una foto: modulo di MicroObservatory", mf.MODULO)):
            c = col.aggiungi(self._collegamento(i, testo, url))
            self.collegamenti.append(c)
        col.aggiungi(f.tendina_scala(i))
        # schede (nomi corti, regola 19)
        sc = self.schede = fc.Schede(destra)
        sc.pack(fill="both", expand=True)
        self.g_foto = fc.Grafico(sc.aggiungi("Foto"), nome_file="foto")
        self.g_foto.pack(fill="both", expand=True)
        self.g_filtri = fc.Grafico(sc.aggiungi("Filtri"), nome_file="filtri")
        self.g_filtri.pack(fill="both", expand=True)
        pose = sc.aggiungi("Pose", padding=8)
        pose.columnconfigure(0, weight=1)
        pose.rowconfigure(1, weight=1)
        self.testo_pose = fc.Etichetta(pose, "")
        self.testo_pose.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.tab_pose = fc.Tabella(pose, [("f", "File", "RosetteNebul261206085333.FITS"), ("filtro", "Filtro", "Green"),
                                          ("ut", "Ora UT", "08:53:33"), ("posa", "Posa", "60 s"),
                                          ("dark", "Dark", "Dark-B-261206070058"), ("st", "Stelle", "300"),
                                          ("fwhm", "FWHM", "2,6 px"), ("sp", "Spostamento", "−2,5 / +36,4 px")], altezza=5)
        self.tab_pose.grid(row=1, column=0, sticky="nsew")
        self._non_allargare(self.tab_pose)
        # piano delle richieste
        piano = sc.aggiungi("Piano", padding=8)
        piano.columnconfigure(0, weight=1)
        piano.rowconfigure(3, weight=1)
        # 1.0 (6/12), tre giri di autotest sul PC:
        #  1) RigaTendina + Etichetta sulla stessa riga → al 200 % ciclo infinito di disposizione (finestra bloccata);
        #  2) pulsante lungo «Apri il modulo per l'oggetto scelto» → fuori dal bordo al 200 %;
        #  3) «Notte», tendina e pulsanti nella STESSA RigaACapo → le colonne della griglia sono comuni a tutte le
        #     file, la colonna 0 diventava larga quanto il pulsante sotto e la tendina finiva fuori dal bordo.
        # Ora: riga fissa «Notte» + tendina (pack); sotto, una RigaACapo con SOLO i due pulsanti; poi testo e tabella.
        riga_notte = ttk.Frame(piano)
        riga_notte.grid(row=0, column=0, sticky="w")
        valori = [e for e, _ in notti()]
        ttk.Label(riga_notte, text="Notte").pack(side="left", padx=(0, 8))
        self.var_notte = tk.StringVar(f.radice, value=valori[0])
        self.tendina_notte = ttk.Combobox(riga_notte, textvariable=self.var_notte, values=valori, state="readonly",
                                          font="TkDefaultFont", width=max(len(v) for v in valori) + 2)
        self.tendina_notte.pack(side="left")
        self.tendina_notte.bind("<<ComboboxSelected>>", lambda e: self.piano(), add="+")
        self.riga_piano = fc.RigaACapo(piano)
        self.riga_piano.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.b_modulo = self.riga_piano.pulsante("Apri il modulo", self.apri_modulo, grande=True)
        self.b_inviata = self.riga_piano.pulsante("Richiesta inviata", self.richiesta_inviata)
        self.testo_piano = fc.Etichetta(piano, "")
        self.testo_piano.grid(row=2, column=0, sticky="ew", pady=(2, 6))
        self.tab_piano = fc.Tabella(piano, [("o", "Oggetto", "Galassia di Andromeda (M 31)"), ("t", "Tipo", "nebulosa planetaria"),
                                            ("ore", "Ore utili", "10,5 h"), ("alt", "Alt. max", "88°"),
                                            ("ora", "Ora migliore", "23:40"), ("luna", "Luna", "120°"),
                                            ("c", "Consiglio", "Multiple Filters (RGB), 60 s, Normal 1°")], altezza=8)
        self.tab_piano.grid(row=3, column=0, sticky="nsew")
        self._non_allargare(self.tab_piano)
        self.tab_piano.albero.bind("<<TreeviewSelect>>", lambda e: self._aggiorna_suggerimento(), add="+")
        self.g_altezze = fc.Grafico(sc.aggiungi("Altezze"), nome_file="altezze")
        self.g_altezze.pack(fill="both", expand=True)
        ric = sc.aggiungi("Richieste", padding=8)
        ric.columnconfigure(0, weight=1)
        ric.rowconfigure(1, weight=1)
        self.testo_ric = fc.Etichetta(ric, "Le richieste che segni con «Richiesta inviata». «Arrivate» = pose dello "
                                           "stesso oggetto importate nei 3 giorni dopo.")
        self.testo_ric.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.tab_ric = fc.Tabella(ric, [("q", "Inviata", "2026-12-06 11:40"), ("o", "Oggetto", "Galassia di Andromeda (M 31)"),
                                        ("n", "Notte", "06/12"), ("a", "Arrivate", "4 pose"),
                                        ("c", "Impostazioni", "Multiple Filters (RGB), 60 s, Normal 1°")], altezza=6)
        self.tab_ric.grid(row=1, column=0, sticky="nsew")
        self._non_allargare(self.tab_ric)
        note = fc.ColonnaScorrevole(sc.aggiungi("Note"), caratteri=0)
        note.pack(fill="both", expand=True)
        for titolo, testo in mf.NOTE_IT:
            note.aggiungi(fc.Etichetta(note.interno, titolo, style="Titolo.TLabel"), pady=(8, 2))
            note.aggiungi(fc.Etichetta(note.interno, testo), pady=(0, 6))
        note.aggiungi(fc.Etichetta(note.interno, "Collegamenti", style="Titolo.TLabel"), pady=(8, 2))
        for testo, url in (("Elenco pubblico delle immagini recenti (dove scaricare i FITS e i dark)", mf.ELENCO_PUBBLICO),
                           ("Solo i dark (Dark-B = Ben, Dark-C = Cecilia), ultimi 30 giorni", mf.ELENCO_DARK),
                           ("Modulo per chiedere una foto", mf.MODULO),
                           ("Programma Observing With NASA (MicroObservatory)", "https://mo-www.cfa.harvard.edu/OWN/")):
            note.aggiungi(self._collegamento(note.interno, testo, url), pady=(0, 4))
        self.registro = fc.Registro(sc.aggiungi("Registro"))
        self.registro.pack(fill="both", expand=True)
        # barra in basso
        b = f.barra
        b.pulsante("Cartella delle foto", self.apri_cartella)
        b.pulsante("Modulo", lambda: self.apri_indirizzo(mf.MODULO))
        b.pulsante("Elenco dark", lambda: self.apri_indirizzo(mf.ELENCO_DARK))
        b.pulsante("Esci", f.chiudi)
        self._mostra_archivio()

    def _collegamento(self, padre, testo, url):
        """Etichetta blu sottolineata che apre l'indirizzo nel browser (va a capo come le altre)."""
        e = self.fc.Etichetta(padre, testo, foreground="#1d4ed8", cursor="hand2")
        try:
            import tkinter.font as tkfont
            base = tkfont.nametofont("TkDefaultFont", root=self.f.radice)
            if not hasattr(self, "_car_link"):
                self._car_link = tkfont.Font(root=self.f.radice, **{**base.actual(), "underline": 1})
                self.f.al_cambio_scala(lambda s: self._car_link.configure(size=base.actual("size")))
            e.configure(font=self._car_link)
        except Exception:
            pass
        e.bind("<Button-1>", lambda ev: self.apri_indirizzo(url), add="+")
        e.url = url
        return e

    @staticmethod
    def _non_allargare(tabella):
        """Lezione di Curve di rotazione 1.1: una tabella con molte colonne non deve allargare la finestra."""
        tabella.configure(width=200, height=120)
        tabella.grid_propagate(False)

    # ------------------------------------------------------------------ messaggi
    def avvisa(self, testo):
        self.registro.scrivi(f"{time.strftime('%H:%M:%S')}  {testo}")
        self.f.stato(self.breve(testo))
        if self.autotest:
            print("   ·", testo, flush=True)

    @staticmethod
    def breve(testo, massimo=90):
        """Riga di stato corta (lezione del 25/11): una riga, percorsi ridotti al nome del file."""
        riga = str(testo).splitlines()[0] if str(testo).strip() else ""
        riga = " ".join(Path(p).name if "/" in p and len(p) > 25 else p for p in riga.split(" "))
        return riga if len(riga) <= massimo else riga[:massimo - 1] + "…"

    def _errore(self, titolo, testo):
        self.errori.append(f"{titolo}: {testo[-500:]}")
        self.registro.scrivi(testo)
        self.f.errore(titolo, testo[-3000:])

    def _mostra_archivio(self):
        p = str(self.archivio).replace(str(Path.home()), "~")
        self.l_archivio.configure(text=f"Archivio: {p}")

    def occupato(self):
        return any(x is not None and x.attivo for x in (self.lavoro_carica, self.lavoro_importa, self.lavoro_elabora))

    # ------------------------------------------------------------------ archivio e serie
    def carica(self, scegli=None):
        archivio = self.archivio

        def lavoro(avvisa, fermo):
            pose = mf.pose_archivio(archivio)
            return pose, mf.serie(pose)
        self.lavoro_carica = self.fc.Lavoro(self.f, lavoro, al_termine=lambda v: self._caricato(v, scegli),
                                            al_errore=lambda t: self._errore("Archivio non letto", t),
                                            al_messaggio=self.avvisa)

    def _caricato(self, valore, scegli=None):
        self.pose, self.gruppi = valore
        # tendina degli oggetti: «Tutti gli oggetti (n)» + un oggetto per riga, col nome italiano e quante serie
        conta = {}
        for g in self.gruppi:
            conta[mf.nome_oggetto(g[0])] = conta.get(mf.nome_oggetto(g[0]), 0) + 1
        self.oggetti = {f"{TUTTI} ({len(self.gruppi)})": None}
        for nome in sorted(conta, key=lambda n: mf.nome_italiano(n).lower()):
            coda = f" · {conta[nome]}"
            testa = mf.nome_italiano(nome)
            if len(testa) + len(coda) > 34:
                testa = testa[:34 - len(coda) - 1] + "…"
            self.oggetti[testa + coda] = nome
        self.t_oggetto.imposta_valori(list(self.oggetti))
        if scegli is not None:
            self.filtro_oggetto = mf.nome_oggetto(scegli[0]) if self.filtro_oggetto is not None else None
        if self.filtro_oggetto is not None and self.filtro_oggetto not in conta:
            self.filtro_oggetto = None
        self.t_oggetto.set(next(e for e, n in self.oggetti.items() if n == self.filtro_oggetto))
        self._riempi_serie()
        n_dark = sum(1 for i in self.pose if i["dark"])
        self.avvisa(f"archivio: {len(self.pose) - n_dark} pose in {len(self.gruppi)} serie di {len(conta)} oggetti, "
                    f"{n_dark} dark")
        visibili = list(self.etichette.values())
        if visibili:
            k = visibili[0]
            if scegli is not None:
                k = next((j for j, g in enumerate(self.gruppi) if g[0]["file"] == scegli[0]["file"]), k)
            self.seleziona(k)
        else:
            self.scelta = None
            self.t_serie.set("(nessuna serie)")
            self.info_serie.configure(text="Nessuna posa nell'archivio: scarica i FITS dall'email di MicroObservatory "
                                           "e premi «Importa da Scaricati».")
            self._mostra_riassunto(None)
        self._richieste()
        self._aggiorna_suggerimento()

    def _riempi_serie(self):
        """La tendina «Serie» con le sole serie dell'oggetto scelto (tutte se «Tutti gli oggetti»)."""
        self.etichette = {}
        for k, g in enumerate(self.gruppi):
            if self.filtro_oggetto is not None and mf.nome_oggetto(g[0]) != self.filtro_oggetto:
                continue
            if self.filtro_oggetto is None:
                e = mf.etichetta_serie(g)
            else:                                   # l'oggetto è già scritto sopra: data, telescopio, filtri, pose
                sigle = {"red": "R", "green": "G", "blue": "B", "clear": "L"}
                filtri = "".join(sorted({sigle.get(i["filtro"].lower(), "?") for i in g}, key=lambda c: "RGBL?".find(c)))
                e = f"{g[0]['ut']:%d/%m/%Y %H:%M} {g[0]['telescopio']} {filtri}"[:34]
            if e in self.etichette:                 # stessa etichetta (raro): si aggiunge l'ora
                e = f"{e[:28]} {g[0]['ut']:%H%M}"
            self.etichette[e] = k
        self.t_serie.imposta_valori(list(self.etichette) or ["(nessuna serie)"])

    def _scelta_oggetto(self, valore):
        self.filtro_oggetto = self.oggetti.get(valore)
        self._riempi_serie()
        visibili = list(self.etichette.values())
        if visibili:
            self.seleziona(visibili[0])

    def _scelta_serie(self, valore):
        k = self.etichette.get(valore)
        if k is not None:
            self.seleziona(k)

    def seleziona(self, k):
        if not 0 <= k < len(self.gruppi):
            return
        if k not in self.etichette.values():        # serie di un altro oggetto: si cambia anche la tendina «Oggetto»
            self.filtro_oggetto = mf.nome_oggetto(self.gruppi[k][0])
            self.t_oggetto.set(next((e for e, n in self.oggetti.items() if n == self.filtro_oggetto), self.t_oggetto.get()))
            self._riempi_serie()
        g = self.scelta = self.gruppi[k]
        etichetta = next((e for e, j in self.etichette.items() if j == k), "")
        self.t_serie.set(etichetta)
        filtri = ", ".join(sorted({i["filtro"] for i in g}, key=lambda x: mf.ORDINE_FILTRI.get(x.lower(), 9)))
        darks = [i for i in self.pose if i["dark"]]
        d = mf.scegli_dark(g[0], darks)
        testo = (f"{mf.nome_oggetto(g[0])}: {len(g)} pose ({filtri}) del {g[0]['ut']:%d/%m/%Y}, "
                 f"{g[0]['ut']:%H:%M}–{g[-1]['ut']:%H:%M} UT, telescopio {g[0]['telescopio']}. "
                 + (f"Dark: {d['nome']}." if d else "Nessun dark della stessa notte nell'archivio."))
        self.info_serie.configure(text=testo)
        p = mf.cartella_serie(g, self.archivio) / "riassunto.json"
        riassunto = None
        if p.exists():
            try:
                riassunto = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                riassunto = None
        self._mostra_riassunto(riassunto, g)
        self._aggiorna_suggerimento()

    def _mostra_riassunto(self, riassunto, g=None):
        self.riassunto = riassunto
        archivio = self.archivio
        self.g_foto.disegna(lambda fig: mf.disegna_foto(fig, riassunto, archivio))
        self.g_filtri.disegna(lambda fig: mf.disegna_filtri(fig, riassunto, archivio))
        self.tab_pose.svuota()
        if riassunto:
            for p in riassunto["pose"]:
                sp = p.get("spostamento")
                spt = f"{sp[0]:+.1f} / {sp[1]:+.1f} px".replace(".", ",") if sp else (
                    "vuota" if p.get("vuota") else "esclusa")
                fw = p.get("fwhm")
                self.tab_pose.inserisci([p["file"], p["filtro"], p["ut"], f"{p['posa']:.0f} s",
                                         (p.get("dark") or "–").replace(".FITS", ""), p.get("stelle", "–"),
                                         f"{fw:.1f} px".replace(".", ",") if fw == fw and fw is not None else "–", spt])
            w = riassunto.get("wcs")
            testo = f"Elaborata il {riassunto.get('quando', '')}. "
            if riassunto.get("vuota"):
                testo = (f"SERIE VUOTA: nessuna posa ha almeno {mf.MIN_STELLE} stelle sicure (cielo coperto o cupola chiusa). "
                         "Non serve a niente: puoi toglierla con «Cancella la serie…». ")
            elif riassunto.get("vuote"):
                testo += f"{riassunto['vuote']} pose vuote escluse. "
            if riassunto.get("somma"):
                r1, rn = riassunto.get("rumore_una_notte", {}), riassunto.get("rumore", {})
                meglio = ", ".join(f"{f} {r1[f] / max(rn[f], 1e-9):.2f}×".replace(".", ",") for f in rn if f in r1)
                testo = (f"Somma di {riassunto['notti']} notti ({riassunto['data']}), elaborata il "
                         f"{riassunto.get('quando', '')}. Rumore più basso rispetto a una notte: {meglio}. ")
            testo += (f"Coordinate: {w['stelle']} stelle Gaia, scarto {w['scarto_arcsec']:.1f}″, scala {w['scala']:.2f}″/pixel; "
                      f"il centro vero è a {w['distanza_dal_bersaglio_arcmin']:.0f}′ dalle coordinate del bersaglio."
                      if w else "Senza coordinate (astrometria non fatta o non riuscita).")
            self.testo_pose.configure(text=testo)
        elif g:
            for i in g:
                self.tab_pose.inserisci([i["nome"], i["filtro"], f"{i['ut']:%H:%M:%S}", f"{i['posa']:.0f} s", "–", "–", "–",
                                         "da elaborare"])
            self.testo_pose.configure(text="Serie non ancora elaborata: premi «Elabora la serie».")
        else:
            self.testo_pose.configure(text="")

    # ------------------------------------------------------------------ importa
    def importa_scaricati(self):
        self.importa([self.imp.get("sorgente") or str(mf.SCARICATI)])

    def importa_da(self):
        p = self.f.scegli_file("Scegli i FITS di MicroObservatory", self.imp.get("sorgente") or str(Path.home()),
                               [("Immagini FITS", "*.FITS *.fits *.fit *.FIT *.fts")], multipli=True)
        if p:
            self.imp.imposta("sorgente", str(Path(p[0]).parent))
            self.importa(p)

    def importa(self, sorgenti, al_termine=None):
        if self.occupato():
            return
        archivio = self.archivio
        self.avvisa("cerco i FITS di MicroObservatory in " + ", ".join(Path(s).name or str(s) for s in sorgenti) + "…")

        def fine(esito):
            n, gia, scartati = len(esito["nuovi"]), len(esito["gia"]), esito["scartati"]
            testo = f"Importati {n} file nuovi" + (f", {gia} c'erano già" if gia else "") + "."
            if scartati:
                testo += f"\n\n{len(scartati)} file saltati:\n" + "\n".join(f"{a}: {b}" for a, b in scartati[:12])
            if n == 0 and not gia and not scartati:
                testo = ("Non ho trovato FITS. Scarica le immagini dai collegamenti dell'email di MicroObservatory "
                         "(icona del file FITS) e riprova.")
            self.avvisa(testo.splitlines()[0])
            if not self.autotest:
                self.f.messaggio("Importazione", testo)
            self.carica()
            if al_termine:
                al_termine(esito)
        self.lavoro_importa = self.fc.Lavoro(self.f, lambda avvisa, fermo: mf.importa(sorgenti, archivio, avvisa),
                                             al_termine=fine, al_errore=lambda t: self._errore("Importazione non riuscita", t),
                                             al_messaggio=self.avvisa,
                                             pulsanti=[self.b_importa, self.b_importa_da, self.b_elabora, self.b_nuove])

    def scegli_archivio(self):
        p = self.f.scegli_cartella("Cartella dell'archivio delle foto", self.archivio)
        if p:
            self.archivio = Path(p)
            self.imp.imposta("archivio", str(self.archivio))
            self._mostra_archivio()
            self.carica()

    # ------------------------------------------------------------------ elabora
    def elabora(self, al_termine=None):
        if self.scelta is None:
            self.f.messaggio("Elabora", "Non c'è nessuna serie: importa prima i FITS.")
            return
        self._elabora([self.scelta], al_termine)

    def elabora_nuove(self, al_termine=None):
        nuove = [g for g in self.gruppi if not mf.serie_elaborata(g, self.archivio)]
        if not nuove:
            self.f.messaggio("Elabora le nuove", "Tutte le serie dell'archivio sono già elaborate.")
            return
        self._elabora(nuove, al_termine)

    def _elabora(self, gruppi, al_termine=None):
        if self.occupato():
            return
        archivio, rete = self.archivio, self.rete
        dark, astro = self.s_dark.get(), self.s_astro.get()
        contrasto = self.t_contrasto.get()

        def lavoro(avvisa, fermo):
            fatti = []
            for g in gruppi:
                if fermo.is_set():
                    break
                fatti.append(mf.elabora_serie(g, archivio, avvisa, rete=rete, usa_dark=dark, astrometria=astro,
                                              fermo=fermo, contrasto=contrasto))
            return fatti

        def fine(fatti):
            if fatti:
                self.avvisa(f"elaborate {len(fatti)} serie")
                self.carica(scegli=gruppi[-1] if len(gruppi) == 1 else None)
            if al_termine:
                al_termine(fatti)
        self.lavoro_elabora = self.fc.Lavoro(self.f, lavoro, al_termine=fine,
                                             al_errore=lambda t: self._errore("Elaborazione non riuscita", t),
                                             al_messaggio=self.avvisa,
                                             pulsanti=[self.b_elabora, self.b_nuove, self.b_importa, self.b_importa_da,
                                                       self.b_somma, self.b_cancella])
        self.schede.select(self.schede.tabs()[-1])           # si vede il registro mentre lavora

    # ------------------------------------------------------------------ cancellazione (1.3)
    def cancella(self, conferma=None, al_termine=None):
        """Toglie dall'archivio la serie scelta (pose originali + immagini elaborate), dopo una domanda.
        I dark restano (servono ad altre serie); le somme di più notti restano. Va nel cestino se si può."""
        if self.scelta is None:
            self.f.messaggio("Cancella la serie", "Non c'è nessuna serie da cancellare.")
            return
        if self.occupato():
            return
        g = self.scelta
        originali, elaborate = mf.file_della_serie(g, self.archivio)
        nome = mf.nome_oggetto(g[0])
        testo = (f"Tolgo dall'archivio la serie {nome} del {g[0]['ut']:%d/%m/%Y} ({g[0]['telescopio']}):\n\n"
                 f"  • {len(originali)} pose originali (" + ", ".join(p.name for p in originali[:6])
                 + (", …" if len(originali) > 6 else "") + ")\n"
                 + (f"  • la cartella delle immagini elaborate ({elaborate.name})\n" if elaborate else "")
                 + "\nI dark e le somme di più notti restano. I file vanno nel Cestino di Ubuntu (se non si può, "
                   "vengono cancellati). Continuo?")
        ok = conferma if conferma is not None else self.f.domanda("Cancella la serie", testo, si="Cancella",
                                                                   no="Annulla", predefinito_si=False)
        if not ok:
            self.avvisa("cancellazione annullata")
            return
        archivio, cestino = self.archivio, not self.autotest

        def fine(n):
            self.carica()
            if al_termine:
                al_termine(n)
        self.lavoro_elabora = self.fc.Lavoro(
            self.f, lambda avvisa, fermo: mf.cancella_serie(g, archivio, avvisa, cestino=cestino), al_termine=fine,
            al_errore=lambda t: self._errore("Cancellazione non riuscita", t), al_messaggio=self.avvisa,
            pulsanti=[self.b_elabora, self.b_nuove, self.b_importa, self.b_importa_da, self.b_somma, self.b_cancella])

    # ------------------------------------------------------------------ somma di più notti (1.2)
    def somma(self, al_termine=None):
        if self.scelta is None:
            self.f.messaggio("Somma le notti", "Non c'è nessuna serie: importa prima i FITS.")
            return
        if self.occupato():
            return
        nome = mf.nome_oggetto(self.scelta[0])
        gruppi = mf.serie_dello_stesso_oggetto(self.gruppi, nome)
        if len(gruppi) < 2:
            self.f.messaggio("Somma le notti", f"Nell'archivio c'è una sola serie di {nome}. Scarica dall'elenco pubblico "
                                               "le pose di altre notti (con i loro dark) e importale.")
            return
        archivio, rete = self.archivio, self.rete
        dark, astro = self.s_dark.get(), self.s_astro.get()
        contrasto = self.t_contrasto.get()
        self.avvisa(f"sommo {len(gruppi)} notti di {nome}…")

        def fine(r):
            self._mostra_riassunto(r)
            self.schede.select(self.schede.tabs()[0])
            self.avvisa(f"somma di {r['notti']} notti di {r['oggetto']} pronta")
            if al_termine:
                al_termine(r)
        self.lavoro_elabora = self.fc.Lavoro(
            self.f, lambda avvisa, fermo: mf.somma_notti(gruppi, archivio, avvisa, rete=rete, usa_dark=dark,
                                                         astrometria=astro, fermo=fermo, contrasto=contrasto),
            al_termine=fine, al_errore=lambda t: self._errore("Somma non riuscita", t), al_messaggio=self.avvisa,
            pulsanti=[self.b_elabora, self.b_nuove, self.b_importa, self.b_importa_da, self.b_somma,
                     self.b_cancella])
        self.schede.select(self.schede.tabs()[-1])

    def ferma(self):
        if self.lavoro_elabora is not None and self.lavoro_elabora.attivo:
            self.lavoro_elabora.ferma()
            self.avvisa("mi fermo alla fine della posa in corso…")

    # ------------------------------------------------------------------ piano
    def notte_scelta(self):
        v = self.var_notte.get()
        for e, d in notti():
            if e == v:
                return d
        return dt.date.today()

    def piano(self):
        notte = self.notte_scelta()
        if self.lavoro_piano is not None and self.lavoro_piano.attivo:
            self.f.radice.after(300, self.piano)
            return
        self.lavoro_piano = self.fc.Lavoro(self.f, lambda avvisa, fermo: (notte, mf.piano_notte(notte)),
                                           al_termine=self._piano_pronto,
                                           al_errore=lambda t: self._errore("Piano non calcolato", t),
                                           al_messaggio=self.avvisa)

    def _piano_pronto(self, valore):
        notte, (righe, info) = valore
        self.righe_piano, self.info_piano = righe, info
        alb = self.tab_piano.albero
        alb.delete(*alb.get_children())
        for r in righe:
            if r["ore"] is None:
                valori = [r["nome_it"], r["tipo"], "–", "–", "–", "–", r["consiglio"]]
            else:
                valori = [r["nome_it"], r["tipo"], f"{r['ore']:.1f} h".replace(".", ","),
                          f"{r['alt_max']:.0f}°" if r["alt_max"] is not None else "–",
                          mf.ora_italiana(r["ora"]).strftime("%H:%M") if r["ora"] else "mai",
                          f"{r['luna']:.0f}°", r["consiglio"] if r["ore"] > 0 else "non visibile al buio"]
            alb.insert("", "end", iid=r["id"], values=valori)
        luna = f"Luna al {100 * info['luna_frazione']:.0f} %"
        if info["luna_frazione"] > 0.6:
            luna += " (scegli bersagli con «Luna» > 60°)"
        self.testo_piano.configure(text=f"{info['buio_ore']:.1f} ore di buio in Arizona, {luna}. Orari italiani."
                                   .replace(".", ",", 1))
        visibili = [r for r in righe if r["ore"]]
        self.g_altezze.disegna(lambda fig: mf.disegna_piano(fig, visibili, notte))
        self._aggiorna_suggerimento()

    def oggetto_scelto(self):
        sel = self.tab_piano.albero.selection()
        if not sel:
            return None
        return next((r for r in self.righe_piano if r["id"] == sel[0]), None)

    def apri_modulo(self):
        r = self.oggetto_scelto()
        if r is None:
            self.f.messaggio("Modulo", "Scegli prima un oggetto nella tabella.")
            return
        self.apri_indirizzo(mf.IMPOSTAZIONI_OGGETTO.format(id=r["id"]))
        self.avvisa(f"aperto il modulo per {r['nome_it']}: consiglio {r['consiglio']}")

    def richiesta_inviata(self):
        r = self.oggetto_scelto()
        if r is None:
            self.f.messaggio("Richiesta", "Scegli prima l'oggetto nella tabella.")
            return
        voce = dict(id=r["id"], nome=r["nome"], nome_it=r["nome_it"], consiglio=r["consiglio"],
                    notte=self.notte_scelta().strftime("%d/%m"))
        mf.aggiungi_richiesta(voce, self.archivio)
        self.avvisa(f"segnata la richiesta per {r['nome_it']}")
        self._richieste()

    def _richieste(self):
        self.tab_ric.svuota()
        try:
            lista = mf.stato_richieste(self.archivio, self.pose)
        except Exception:
            lista = []
        for r in reversed(lista):
            self.tab_ric.inserisci([r.get("inviata", ""), r.get("nome_it", r.get("nome", "")), r.get("notte", ""),
                                    f"{r['arrivata']} pose" if r.get("arrivata") else "non ancora",
                                    r.get("consiglio", "")])

    def _aggiorna_suggerimento(self):
        testo = ""
        if not self.gruppi:
            testo = "Archivio vuoto: nella scheda «Piano» scegli un oggetto, apri il modulo e invia la richiesta."
        elif self.riassunto and self.riassunto.get("vuota"):
            testo = "Serie vuota (cielo coperto?): «Cancella la serie…» la toglie dall'archivio."
        elif self.scelta is not None and not mf.serie_elaborata(self.scelta, self.archivio):
            testo = "Questa serie non è ancora elaborata: premi «Elabora la serie»."
        elif self.scelta is not None and not any(i["dark"] for i in self.pose):
            testo = ("Nell'archivio non c'è nessun dark: scaricane uno della stessa notte dall'elenco pubblico "
                     "(Dark-B per Ben, Dark-C per Cecilia).")
        self.suggerimento.mostra(testo)

    # ------------------------------------------------------------------ cartelle e browser
    def apri_indirizzo(self, url):
        self.aperti.append(url)
        if self.autotest:
            return
        if not self.fc.apri_con_sistema(url):
            self.f.messaggio("Indirizzo", url)

    def apri_cartella(self):
        p = self.archivio
        if self.scelta is not None:
            c = mf.cartella_serie(self.scelta, p)
            p = c if c.exists() else c.parent.parent
        p.mkdir(parents=True, exist_ok=True)
        if self.autotest:
            return
        if not self.fc.apri_con_sistema(p):
            self.f.messaggio("Cartella delle foto", str(p))

    def avvia(self):
        self.f.avvia()


# =========================================================================== senza finestra
def senza_finestra(args):
    archivio = Path(args.archivio) if args.archivio else mf.ARCHIVIO
    if args.importa is not None:
        sorgente = args.importa or str(mf.SCARICATI)
        e = mf.importa([sorgente], archivio, print)
        print(f"importati {len(e['nuovi'])}, già presenti {len(e['gia'])}, saltati {len(e['scartati'])}")
        for a, b in e["scartati"]:
            print(f"  saltato {a}: {b}")
    if args.elabora:
        for g in mf.serie(mf.pose_archivio(archivio)):
            if not mf.serie_elaborata(g, archivio):
                mf.elabora_serie(g, archivio, print)
    if args.piano is not None:
        for e, d in notti(n=max(1, args.piano)):
            righe, info = mf.piano_notte(d)
            print(f"\n=== Notte {e} ({d:%d/%m/%Y}) – {info['buio_ore']:.1f} h di buio, Luna al "
                  f"{100 * info['luna_frazione']:.0f} %")
            for r in [r for r in righe if r["ore"]][:12]:
                print(f"  {r['nome_it']:<34} {r['ore']:4.1f} h  max {r['alt_max']:3.0f}°  ore "
                      f"{mf.ora_italiana(r['ora']):%H:%M}  Luna {r['luna']:3.0f}°  {r['consiglio']}")
    return 0


def prova_rete():
    """Prova i due servizi delle stelle Gaia (attorno alla Rosetta), ciascuno con un tempo massimo,
    e salva nella cache il primo che risponde."""
    print(f"=== PROVA DI RETE {NOME} {VERSIONE} – {time.strftime('%d/%m/%Y %H:%M:%S')}")
    ra, dec = 97.920711, 5.031046
    salvato = False
    for nome, funzione in mf.servizi_gaia(ra, dec):
        t0 = time.time()
        print(f"  {nome}: chiedo le stelle (massimo {mf.TEMPO_GAIA[nome]} s)…")
        try:
            c = funzione()
            print(f"  {nome}: {len(c)} stelle in {time.time() - t0:.1f} s"
                  + (f" (la più brillante G = {c[:, 2].min():.2f})" if len(c) else ""))
            if len(c) >= 5 and not salvato:
                print("  cache salvata:", mf.salva_cache_gaia(ra, dec, c[c[:, 2].argsort()]))
                salvato = True
        except Exception as e:
            print(f"  {nome}: NON risponde dopo {time.time() - t0:.1f} s – {type(e).__name__}: {e}")
    print("FINE PROVA DI RETE" + ("" if salvato else " – nessun servizio ha risposto (il programma funziona lo stesso, "
                                                     "senza coordinate)"))
    return 0


# =========================================================================== autotest
def autotest(scala=None):
    import faulthandler
    # se la finestra si blocca (6/12: ciclo di disposizione al 200 %), dopo 15 minuti si scrive dove era ferma e si esce
    faulthandler.dump_traceback_later(900, exit=True)
    print(f"=== AUTOTEST {NOME} {VERSIONE} – {time.strftime('%d/%m/%Y %H:%M:%S')}")
    import numpy as np
    import scipy
    import matplotlib
    import PIL
    print(f"Python {sys.version.split()[0]}, numpy {np.__version__}, scipy {scipy.__version__}, "
          f"matplotlib {matplotlib.__version__}, Pillow {PIL.__version__}")
    esiti = []
    print("--- 1. Calcoli (senza rete e senza dati)")
    ok, n = mf.autotest_motore()
    esiti.append(("calcoli", ok == n, f"{ok}/{n}"))
    # archivio, «Scaricati» e cache in una cartella temporanea: l'autotest non tocca i file di Edoardo
    temp = Path(tempfile.mkdtemp(prefix="mie_foto_autotest_"))
    archivio, scaricati = temp / "Mie_foto", temp / "Scaricati"
    mf.CACHE = temp / "cache"
    mf.crea_serie_finta(scaricati)
    mf.crea_serie_finta(scaricati, quando=dt.datetime(2026, 12, 6, 7, 30, tzinfo=dt.timezone.utc),
                        puntamento=(14.0, -9.0), seme=30)                 # seconda notte (1.2: somma delle notti)
    mf.crea_serie_finta(scaricati, quando=dt.datetime(2026, 12, 7, 7, 30, tzinfo=dt.timezone.utc),
                        seme=40, vuota=True)                              # terza notte: cielo coperto (1.3)
    doppione = sorted(scaricati.glob("CrabNebula2612050743*.FITS"))[0]
    shutil.copy2(doppione, doppione.with_name(doppione.stem + "(1).FITS"))  # scaricato due volte (1.3)
    veri = sorted(PROVE_VERE.glob("*.FITS")) if PROVE_VERE.is_dir() else []
    for p in veri:
        shutil.copy2(p, scaricati / p.name)
    vera_cache = Path.home() / ".cache" / "mie_foto"
    if vera_cache.is_dir():                     # stelle Gaia già scaricate (nessuna rete nell'autotest)
        for p in vera_cache.glob("gaia_*.npy"):
            shutil.copy2(p, mf.CACHE / p.name)
    print(f"--- 2. Finestra, importazione ed elaborazione (serie finta" + (f" + {len(veri)} FITS veri" if veri else "") + ")")
    p = Programma(autotest=True, scala=scala, rete=False, archivio=archivio)
    import finestra_comune as fc
    r = p.f.radice
    r.deiconify()

    def attendi(condizione, secondi, nome):
        fine = time.time() + secondi
        while time.time() < fine:
            r.update()
            if condizione():
                return True
            time.sleep(0.03)
        print(f"  NO   tempo scaduto: {nome}")
        return False
    attendi(lambda: p.lavoro_carica is not None and not p.lavoro_carica.attivo, 30, "archivio vuoto")
    esiti.append(("archivio vuoto letto", not p.gruppi, ""))
    fatto = {}
    p.importa([str(scaricati)], al_termine=lambda e: fatto.setdefault("i", e))
    attendi(lambda: "i" in fatto and not p.lavoro_carica.attivo, 60, "importazione")
    e = fatto.get("i", {"nuovi": [], "gia": [], "scartati": []})
    attesi = 15 + len(veri)
    esiti.append(("doppione «(1)» riconosciuto", len(e["gia"]) == 1, f"{len(e['gia'])} già presenti"))
    esiti.append(("importazione", len(e["nuovi"]) == attesi and not e["scartati"],
                  f"{len(e['nuovi'])}/{attesi} file, {len(p.gruppi)} serie"))
    p.importa([str(scaricati)], al_termine=lambda e: fatto.setdefault("i2", e))
    attendi(lambda: "i2" in fatto and not p.lavoro_carica.attivo, 60, "seconda importazione")
    esiti.append(("seconda importazione: niente doppioni", len(fatto.get("i2", {}).get("nuovi", [1])) == 0, ""))
    p.elabora_nuove(al_termine=lambda f: fatto.setdefault("e", f))
    attendi(lambda: "e" in fatto and not p.lavoro_carica.attivo, 300, "elaborazione")
    elaborate = [x for x in (fatto.get("e") or []) if not x.get("vuota")]
    vuote = [x for x in (fatto.get("e") or []) if x.get("vuota")]
    esiti.append(("serie vuota riconosciuta (cielo coperto)", len(vuote) == 1 and not vuote[0]["file"],
                  f"{len(vuote)} vuote"))
    esiti.append(("elaborazione di tutte le serie", len(elaborate) + len(vuote) == len(p.gruppi) and len(elaborate) >= 1,
                  f"{len(elaborate)} serie"))
    for ri in elaborate:
        png = [x for x in ri["file"] if x.endswith(".png")]
        fits = [x for x in ri["file"] if x.endswith(".fits")]
        buono = bool(png) and len(fits) == 4 and all((archivio / x).exists() for x in ri["file"])
        w = ri.get("wcs")
        esiti.append((f"serie {ri['oggetto']} {ri['data']}", buono and ri["filtri"] == sorted(ri["filtri"]),
                      f"{len(fits)} FITS + colori" + (f", WCS {w['stelle']} stelle, scarto {w['scarto_arcsec']:.1f}″"
                                                      if w else ", senza WCS (nessuna cache Gaia)")))
        if ri["oggetto"] == "Crab Nebula":
            esiti.append(("WCS della serie finta", bool(w) and abs(w["scala"] - 5.19) < 0.03, ""))
            h, _ = mf.leggi_fits(archivio / fits[0])
            esiti.append(("WCS scritto nel FITS", h.get("CTYPE1") == "RA---TAN" and "CD1_1" in h, ""))
    # mostra ogni serie e ogni scheda
    for k in range(len(p.gruppi)):
        p.seleziona(k)
        fc.aspetta(r, 0.3)
    # 1.4: tendina «Oggetto»
    voce_crab = next(e for e, n in p.oggetti.items() if n == "Crab Nebula")
    p.t_oggetto.set(voce_crab)
    p._scelta_oggetto(voce_crab)
    fc.aspetta(r, 0.3)
    serie_crab = [p.gruppi[k] for k in p.etichette.values()]
    esiti.append(("tendina «Oggetto»: solo le serie della Crab", len(serie_crab) >= 2 and
                  all(mf.nome_oggetto(g[0]) == "Crab Nebula" for g in serie_crab) and
                  mf.nome_oggetto(p.scelta[0]) == "Crab Nebula", f"{len(p.oggetti) - 1} oggetti, {len(serie_crab)} serie: "
                  + ", ".join(p.etichette)))
    k_crab = next(k for k, g in enumerate(p.gruppi) if mf.nome_oggetto(g[0]) == "Crab Nebula")
    p.seleziona(k_crab)
    p.somma(al_termine=lambda r: fatto.setdefault("s", r))
    attendi(lambda: "s" in fatto or p.errori, 300, "somma delle notti")
    rs = fatto.get("s")
    if rs:
        guadagno = min(rs["rumore_una_notte"][f] / max(rs["rumore"][f], 1e-9) for f in rs["rumore"])
        esiti.append(("somma di 2 notti (la vuota esclusa)", rs["notti"] == 2 and len([x for x in rs["file"] if x.endswith(".fits")]) == 4
                      and any(x.endswith(".png") for x in rs["file"]) and guadagno > 1.15,
                      f"rumore più basso di {guadagno:.2f}× (atteso ~1,4×)"))
    else:
        esiti.append(("somma di 2 notti", False, "nessun risultato"))
    fc.aspetta(r, 0.6)
    # 1.3: cancellazione della serie vuota
    k_vuota = next((k for k, g in enumerate(p.gruppi) if g[0]["ut"].day == 7), None)
    if k_vuota is not None:
        p.seleziona(k_vuota)
        prima = len(p.gruppi)
        file_vuota = [Path(i["file"]) for i in p.gruppi[k_vuota]]
        p.cancella(conferma=True, al_termine=lambda n: fatto.setdefault("c", n))
        attendi(lambda: "c" in fatto and not p.lavoro_carica.attivo, 60, "cancellazione")
        esiti.append(("cancella la serie", len(p.gruppi) == prima - 1 and not any(f.exists() for f in file_vuota)
                      and (archivio / "_dark").exists(), f"{fatto.get('c')} elementi tolti, {len(p.gruppi)} serie rimaste"))
    else:
        esiti.append(("cancella la serie", False, "serie vuota non trovata"))
    fc.aspetta(r, 0.8)
    esiti.append(("foto disegnata", p.g_foto.disegnato_a is not None or not p.g_foto.visibile(), ""))
    # piano: tutte le notti, scelta di un oggetto, modulo e richiesta
    for e_notte, _ in notti():
        p.var_notte.set(e_notte)
        p.piano()
        attendi(lambda: p.lavoro_piano is not None and not p.lavoro_piano.attivo, 30, "piano")
    esiti.append(("piano delle 7 notti", len(p.righe_piano) == len(mf.BERSAGLI), f"{len(p.righe_piano)} bersagli"))
    primo = p.tab_piano.albero.get_children()[0]
    p.tab_piano.albero.selection_set(primo)
    fc.aspetta(r, 0.2)
    p.apri_modulo()
    p.richiesta_inviata()
    esiti.append(("modulo aperto per l'oggetto scelto", bool(p.aperti) and p.aperti[-1].endswith(f"id={primo}"),
                  p.aperti[-1] if p.aperti else ""))
    p.collegamenti[0].event_generate("<Button-1>") if not hasattr(p.collegamenti[0], "opz") else p.apri_indirizzo(p.collegamenti[0].url)
    fc.aspetta(r, 0.2)
    esiti.append(("collegamento all'elenco pubblico", bool(p.aperti) and p.aperti[-1] == mf.ELENCO_PUBBLICO, ""))
    p.collegamenti[1].event_generate("<Button-1>") if not hasattr(p.collegamenti[1], "opz") else p.apri_indirizzo(p.collegamenti[1].url)
    fc.aspetta(r, 0.2)
    esiti.append(("collegamento ai dark", bool(p.aperti) and p.aperti[-1] == mf.ELENCO_DARK, p.aperti[-1] if p.aperti else ""))
    esiti.append(("richiesta segnata", len(mf.leggi_richieste(archivio)) == 1 and len(p.tab_ric.righe()) == 1, ""))
    print("--- 3. Controllo della finestra (libreria comune)")
    p.schede.select(p.schede.tabs()[0])
    fc.aspetta(r, 0.5)
    controlli, problemi = fc.controlla_finestra(p.f)
    esiti.append(("finestra", not problemi, f"{controlli} controlli, {len(problemi)} problemi"))
    esiti.append(("nessun errore nella finestra", not p.errori, "; ".join(p.errori)[:300]))
    print("--- RIASSUNTO")
    for nome, ok, nota in esiti:
        print(f"  {'OK  ' if ok else 'NO  '} {nome}" + (f"  – {nota}" if nota else ""))
    tutti_ok = all(e[1] for e in esiti)
    print(f"{sum(e[1] for e in esiti)}/{len(esiti)} – " + ("AUTOTEST SUPERATO" if tutti_ok else "AUTOTEST NON SUPERATO"))
    try:
        p.f.chiudi()
    except Exception:
        pass
    shutil.rmtree(temp, ignore_errors=True)
    return 0 if tutti_ok else 1


def main():
    try:
        sys.stdout.reconfigure(line_buffering=True)      # con «| tee» le scritte compaiono subito
        sys.stderr.reconfigure(line_buffering=True)
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=f"{NOME} {VERSIONE} – © 2026 Edoardo Battistel")
    ap.add_argument("--autotest", action="store_true")
    ap.add_argument("--scala", type=int, choices=(100, 125, 150, 175, 200))
    ap.add_argument("--importa", nargs="?", const="", default=None, metavar="CARTELLA")
    ap.add_argument("--elabora", action="store_true")
    ap.add_argument("--piano", nargs="?", const=3, type=int, default=None, metavar="GIORNI")
    ap.add_argument("--archivio")
    ap.add_argument("--prova-rete", action="store_true")
    args = ap.parse_args()
    scala = args.scala / 100 if args.scala else None
    if args.autotest:
        try:
            return autotest(scala)
        except Exception:
            traceback.print_exc()
            print("AUTOTEST NON SUPERATO (eccezione)")
            return 1
    if args.prova_rete:
        return prova_rete()
    if args.importa is not None or args.elabora or args.piano is not None:
        import matplotlib
        matplotlib.use("Agg")
        return senza_finestra(args)
    Programma(scala=scala).avvia()
    return 0


if __name__ == "__main__":
    sys.exit(main())
