# My Sky Photos (Le mie foto del cielo)

**Your own images from real robotic telescopes, from the request to the colour picture.**

From home I can see only a few degrees of sky. The [MicroObservatory](https://mo-www.cfa.harvard.edu/OWN/) robotic telescopes of the Center for Astrophysics | Harvard & Smithsonian (programme *Observing With NASA*) take pictures for anyone who asks, for free. This program helps to plan the requests, keeps the images in order and turns the raw FITS files into calibrated, aligned, plate-solved images and colour pictures.

The window is in Italian (adjustable text size 100–200 %), the images and FITS headers are in English.

<img src="mie_foto.png" alt="My Sky Photos icon" width="160">

## What it does

- **Plan** – for each of the next 7 nights, which MicroObservatory targets are high in the dark sky of Arizona (Whipple Observatory, Amado), for how many hours, how far from the Moon, and which settings to use (field, exposure, filters). The button *Apri il modulo* opens the request page of the chosen target in the browser.
- **Import** – copies the MicroObservatory FITS files downloaded from the e-mail or from the public directory into an archive ordered by object and date; dark frames go to their own folder; files downloaded twice are recognised by their content.
- **Process a series** – dark subtraction (the dark of the same telescope closest in time), hot pixels, **alignment on the stars** (voting on star-pair offsets, then an affine fit: the frames of an RGB series are shifted by up to ~40 px), median/mean per filter, **plate solution with Gaia DR3** (triangle matching), calibrated float32 FITS files with a TAN WCS, LRGB colour picture with north up and east left, credits and signature.
- **Empty frames** – frames with fewer than 20 stars above 10 σ (clouds, closed dome) are recognised and left out.
- **Sum of nights** – series of the same object taken on different nights are aligned, brought to the same brightness with the stars in common and summed filter by filter (noise down by ~√N).
- **Contrast** – "normal" or "strong (faint nebulae)", with removal of a linear sky gradient.
- **Delete a series** – original frames and processed images of a series go to the Ubuntu Trash (darks and sums stay).
- **Object menu** – the archive is browsed object by object; the names used in the public directory ("Crab Nebula M1", "Spiral Galaxy M33", "Whirlpool Galaxy M-51"…) are matched to the targets of the request form.

## What we learned from the first real images (Rosette Nebula, telescope "Ben", December 2026)

- 650 × 500 pixels of **5.19″** (the header says 5.0″): a field of about 56′ × 43′; 12-bit data.
- The `RA`/`DEC` keywords are the coordinates of the *requested target*: the real centre of the image was **26′ away**, so a plate solution is needed (195 Gaia stars, 0.56″ median residual).
- North is towards the bottom of the FITS image and east to the left: the colour picture is rotated automatically.
- The sky is only 10–40 counts above the dark level in 60 s: faint, large nebulae need many nights and the strong contrast. Bright targets (M 42, M 1, M 57, the Pleiades, the core of M 31) and variable stars work best.
- The `WEATHER` keyword was always 67: it cannot tell a clear night from a cloudy one – the star count can.

## Terms of use of MicroObservatory

MicroObservatory is a free educational service. Its web site does not allow automated access (`robots.txt`: `Disallow: /`), so **this program never sends requests and never downloads anything from MicroObservatory**: requests are made by hand in the browser and the FITS files are downloaded by the user. Images published with this program must carry the credit **"MicroObservatory, Center for Astrophysics | Harvard & Smithsonian"** (written automatically on the colour pictures). No MicroObservatory images are included in this repository.

Gaia DR3 stars come from the VizieR mirror at Harvard (`I/355/gaiadr3`) or from the ESA Gaia archive, with a total time limit and a cache on disk.

## Files

| File | Content |
|---|---|
| `mie_foto.py` | the window and the commands without window |
| `motore_foto.py` | everything else: FITS reading/writing (no astropy needed), archive, calibration, alignment, plate solving, colour, sums, planner |
| `finestra_comune.py` | common Tk window library (version 1.1) shared by my programs |
| `crea_icona.py`, `mie_foto.png`, `mie_foto.ico` | icon |
| `crea_eseguibile_ubuntu.sh` | self-test, PyInstaller executable and desktop/menu entry for Ubuntu |
| `LEGGIMI.txt` | instructions in Italian |

## Use

```bash
pip install -r requirements.txt        # numpy, scipy, matplotlib, Pillow (+ tkinter)
python3 mie_foto.py                    # window
python3 mie_foto.py --autotest         # self-test (temporary archive, no network)
python3 mie_foto.py --prova-rete       # test the Gaia services and fill the cache
python3 mie_foto.py --importa [DIR]    # import FITS files (default ~/Scaricati)
python3 mie_foto.py --elabora          # process the new series
python3 mie_foto.py --piano 3          # best targets of the next 3 nights
```

The archive is `~/Scrivania/Astronomia/Mie_foto/` (can be changed in the window).

## Version

**1.4 (2026-12-06)** – object menu and Italian names. 1.3: empty frames, corrected sum of nights, strong contrast, delete a series, duplicates. 1.2: sum of nights, link to the dark frames. 1.1: clickable links. 1.0: first version.

**Status:** working on Ubuntu (self-test 25/25, 2419 window checks, 0 problems).

## Credits and licence

Images: MicroObservatory, Center for Astrophysics | Harvard & Smithsonian. Stars: ESA Gaia DR3 (via VizieR / ESA Gaia Archive).

© 2026 Edoardo Battistel – [BSD 3-Clause licence](LICENSE).
