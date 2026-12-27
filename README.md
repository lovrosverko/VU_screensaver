# VU Screensaver

Audio-reaktivni matematički screensaver za Linux (X11) pisan u Pythonu (`ModernGL` + `Pygame` + `soundcard` + `numpy`).

## Značajke
- **Sluša zvuk računala (Loopback / Monitor):** Automatski se spaja na izlazni audio uređaj (PulseAudio / PipeWire) bez potrebe za mikrofonom. Ako ništa ne svira, prelazi u nježni *idle* način rada.
- **10 matematičkih načina vizualizacije:**
  1. **Lissajous Harmonics** — višeslojne harmoničke krivulje
  2. **Epitrochoid Spirograph** — rotirajuće matematičke ruže
  3. **Polar Audio Mandala** — simetrična polarna krivulja vođena 64-pojasnim FFT spektrom
  4. **Clifford Strange Attractor** — kaotični atraktor u prostoru
  5. **Binary Ring** — organske svijetleće niti čestica koje se šire s kružnog prstena (po uzoru na XScreenSaver `binaryring`)
  6. **Binary Horizon** — čestice koje crtaju valovite niti prema gore i dolje s linije horizonta (po uzoru na XScreenSaver `binaryhorizon`)
  7. **Flurry** — vrtložni potoci čestica koji kruže oko središta (po uzoru na XScreenSaver `flurry`)
  8. **Drift** — kozmički IFS / flame fraktalni oblaci (po uzoru na XScreenSaver `drift`)
  9. **Cubic Grid** — rotirajuća 3D kubična rešetka s audio valovima (po uzoru na XScreenSaver `cubicgrid`)
  10. **CWaves** — preklapajući harmonički valovi interferencije (po uzoru na XScreenSaver `cwaves`)
- **Uvijek tamna pozadina & kontrolirana svjetlina:**
  - Pozadina je uvijek tamna, s mekim *trail* efektom (afterimage).
  - Ugrađeni *Reinhard tone-mapping* + globalno ograničenje svjetline (`--max-brightness`, zadano `0.48`) jamče da ekran nikad ne postane presvijetao ni pri preklapanju mnogo boja.

## Pokretanje

```bash
# Testiranje u prozoru
python3 main.py --windowed

# Fullscreen interaktivni način
python3 main.py

# Pravi screensaver način (gasi se na bilo koju tipku ili pomak miša)
python3 main.py --screensaver
```

## Tipke u interaktivnom načinu
- `SPACE` ili `1`-`9`, `0` (za 10. preset): promjena matematičke krivulje
- `C`: promjena palete boja
- `STRELICA GORE / DOLJE`: podešavanje maksimalne svjetline
- `A`: uključi/isključi automatsku izmjenu krivulja svake 2 minute
- `ESC` ili `Q`: izlaz

## Automatsko pokretanje u sustavu (X11, nakon 2 minute neaktivnosti)
Pokrenite instalacijsku skriptu koja dodaje autostart zapis u `~/.config/autostart/vu-screensaver.desktop` i odmah pokreće `idle_watcher.py`:
```bash
/home/lovronix/Documents/VU_screensaver/install_autostart.sh
```
*(Preporuka za GNOME ako ne želite da sustav sam ugasi ekran preko screensavera: u Postavkama → Napajanje postavite "Screen Blank" na "Never", ili pokrenite `gsettings set org.gnome.desktop.session idle-delay 0`.)*
