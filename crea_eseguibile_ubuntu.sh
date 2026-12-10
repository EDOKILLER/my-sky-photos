#!/usr/bin/env bash
# =============================================================================
# Le mie foto del cielo 1.3 – crea l'eseguibile per Ubuntu, lo prova e lo installa (menu + Scrivania)
# © 2026 Edoardo Battistel
#
# Uso:  cd ~/Claude/Astropy/programma_mie_foto/versione_1.3
#       bash crea_eseguibile_ubuntu.sh 2>&1 | tee ~/Claude/Astropy/mie_foto_compila.txt
# Usa il venv ~/Claude/Astropy/venv_compila (PyInstaller), che vede numpy, scipy,
# matplotlib e Pillow di sistema. Astropy non serve (i FITS si leggono e scrivono da soli).
# =============================================================================
set -e
export PYTHONUNBUFFERED=1          # scritte subito visibili anche con «| tee»
cd "$(dirname "$(readlink -f "$0")")"
PY="$HOME/Claude/Astropy/venv_compila/bin/python"

for f in mie_foto.py motore_foto.py finestra_comune.py mie_foto.png; do
    [ -f "$f" ] || { echo "ERRORE: manca $f in questa cartella ($(pwd))."; exit 1; }
done
[ -x "$PY" ] || { echo "ERRORE: non trovo $PY"; exit 1; }
grep -q 'VERSIONE_FINESTRA = "1.1"' finestra_comune.py || { echo "ERRORE: finestra_comune.py non è la 1.1"; exit 1; }

echo "=== 1/4  Autotest dallo script (apre la finestra; circa un minuto) ==="
if ! "$PY" mie_foto.py --autotest; then
    echo "L'autotest dello script è FALLITO: mandami il testo qui sopra."
    exit 1
fi

META=""
for m in numpy scipy pillow matplotlib packaging; do
    if "$PY" -c "import importlib.metadata as im, sys; im.version(sys.argv[1])" "$m" 2>/dev/null; then
        META="$META --copy-metadata $m"
    fi
done

echo "=== 2/4  Creazione dell'eseguibile (qualche minuto) ==="
"$PY" -m PyInstaller --noconfirm --clean --onefile --windowed \
    --name MieFoto \
    --add-data "mie_foto.png:." \
    $META \
    --hidden-import motore_foto \
    --hidden-import finestra_comune \
    --hidden-import matplotlib.backends.backend_tkagg \
    --hidden-import matplotlib.backends.backend_agg \
    --hidden-import PIL._tkinter_finder \
    --hidden-import scipy.ndimage \
    --hidden-import scipy.spatial \
    --hidden-import zoneinfo \
    --exclude-module astropy --exclude-module sklearn --exclude-module IPython --exclude-module pandas \
    --exclude-module healpy --exclude-module h5py --exclude-module lal \
    mie_foto.py

echo "=== 3/4  Verifica dell'eseguibile (autotest) ==="
if ! ./dist/MieFoto --autotest > autotest.txt 2>&1; then
    cat autotest.txt
    echo
    echo "L'autotest dell'eseguibile è FALLITO: i dettagli sono in $(pwd)/autotest.txt"
    echo "L'eseguibile non è stato installato."
    rm -rf build MieFoto.spec
    exit 1
fi
cat autotest.txt

echo "=== 4/4  Installazione nella home e icona nel menu ==="
DEST="$HOME/.local/bin"
ICONE="$HOME/.local/share/icons/hicolor/512x512/apps"
mkdir -p "$DEST" "$HOME/.local/share/applications" "$ICONE"
cp mie_foto.png "$ICONE/mie_foto.png"
gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
cp dist/MieFoto "$DEST/MieFoto"
chmod +x "$DEST/MieFoto"

# tk.Tk(className="MieFoto") -> classe della finestra "Miefoto" (solo l'iniziale maiuscola)
SCRIVANIA="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Scrivania")"
cat > "$HOME/.local/share/applications/mie_foto.desktop" <<FINE
[Desktop Entry]
Type=Application
Name=Le mie foto del cielo
Comment=Le immagini chieste ai telescopi MicroObservatory: piano, archivio, calibrazione, colore e coordinate – © 2026 Edoardo Battistel
Exec=$DEST/MieFoto
Icon=$ICONE/mie_foto.png
StartupWMClass=Miefoto
Terminal=false
Categories=Science;Astronomy;Education;
FINE
chmod +x "$HOME/.local/share/applications/mie_foto.desktop"
update-desktop-database -q "$HOME/.local/share/applications" 2>/dev/null || true
if [ -d "$SCRIVANIA" ]; then
    cp "$HOME/.local/share/applications/mie_foto.desktop" "$SCRIVANIA/"
    chmod +x "$SCRIVANIA/mie_foto.desktop"
    gio set "$SCRIVANIA/mie_foto.desktop" metadata::trusted true 2>/dev/null || true
fi

rm -rf build MieFoto.spec
echo
echo "FATTO."
echo "  Eseguibile:  $DEST/MieFoto   (copia anche in $(pwd)/dist/)"
echo "  Avvio:       'Le mie foto del cielo' nel menu o doppio clic sull'icona sulla Scrivania"
echo "               (la prima volta: tasto destro -> 'Consenti avvio')."
echo "  Controllo dell'icona nella barra: xwininfo -root -tree | grep -i miefoto"
