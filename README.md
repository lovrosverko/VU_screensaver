# VU Screensaver

Audio-reaktivni matematički screensaver za Linux (X11) pisan u Pythonu (`ModernGL` + `Pygame` + `soundcard` + `numpy`), s GTK3 postavkama, prikazom trenutne pjesme putem MPRIS2 i blagdanskim načinom rada.

## Značajke
- **Sluša zvuk računala (Loopback / Monitor):** Automatski se spaja na izlazni audio uređaj (PulseAudio / PipeWire) bez potrebe za mikrofonom, uz automatsku regulaciju pojačanja (AGC) i detekciju ritma (*beat*). Ako je zvuk utišan dulje od 2,5 s, prelazi u nježni *idle* način rada.
- **10 standardnih načina vizualizacije:**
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
- **Blagdanski način rada (`--holiday` / `holiday_mode`):** 5 posebnih božićno-novogodišnjih preseta:
  1. **Fractal Snowflake** — fraktalne snježne pahulje
  2. **3D Spiral Tree** — rotirajuće 3D spiralno drvce s ukrasima i pozadinskim snijegom
  3. **New Year Fireworks** — novogodišnji vatromet
  4. **Winter Snowfall** — zimski snijeg
  5. **Shooting Stars** — zvjezdano nebo sa zvijezdama padalicama
- **Palete boja:**
  - Standardne (5): *Neon Abyss*, *Aurora*, *Solar Ember*, *Bioluminescent*, *Prism*
  - Blagdanske (3): *Winter Ice*, *Pine & Gold*, *Midnight Champagne* (te posebna paleta *Snow* za snježne efekte)
- **Prikaz trenutne pjesme (`now_playing.py`):** Preko D-Bus MPRIS2 sučelja automatski prepoznaje aktivne media reproduktore (Spotify, radio streamove i dr.) i prikazuje izvođača i naziv pjesme (uključujući parsiranje formata `Izvođač - Naslov` za radio streamove).
- **Tamna pozadina, *glow* i kontrolirana svjetlina:**
  - Pozadina je uvijek tamna, s mekim *trail* efektom (afterimage), blagim *glow* efektom i vinjetom.
  - Ugrađeni *Reinhard tone-mapping* i dinamičko ograničenje svjetline (`--max-brightness`, zadano `0.55`, raspon `0.15`–`2.00`) s pulsiranjem na bas, glasnoću i *beat* (`pulse_strength`).
- **Pametno pauziranje videa (`idle_watcher.py`):** Kada je uključena opcija `inhibit_on_video`, screensaver se ne pokreće dok gledate film ili video (provjerava GNOME SessionManager D-Bus *idle inhibitor* i je li aktivni X11 prozor u *fullscreen* načinu putem `xprop`).
- **GTK3 prozor s postavkama (`settings_ui.py`):** Dvostupačno tamno sučelje s trenutnim automatskim spremanjem promjena u `config.json`, automatskim pokretanjem `idle_watcher.py` i gumbima za brzo testiranje u prozoru ili *fullscreen* načinu.

## Preduvjeti i instalacija
Python paketi (`requirements.txt`):
```bash
pip install -r requirements.txt
```
Popis ovisnosti:
- `numpy`
- `pygame`
- `moderngl`
- `soundcard`

Sistemski paketi (Linux / X11):
- **PulseAudio** ili **PipeWire** (za loopback snimanje zvuka)
- **GTK 3 / PyGObject** (`gi` — za `settings_ui.py`, MPRIS2 D-Bus i GNOME inhibitor provjeru)
- **`libX11` i `libXss`** (za praćenje neaktivnosti u `idle_watcher.py`)
- **`xprop`** (za detekciju *fullscreen* prozora pri gledanju videa)

*(Napomena: ako u mapi projekta postoji lokalni `.pkgs/` direktorij, `main.py` i `settings_ui.py` automatski ga dodaju u `sys.path`.)*

## Pokretanje

```bash
# Testiranje u prozoru (1280x720)
python3 main.py --windowed

# Fullscreen interaktivni način
python3 main.py

# Pravi screensaver način (gasi se na bilo koju tipku, klik ili pomak miša > 12 px)
python3 main.py --screensaver

# Demo način sa sintetičkim zvukom (bez loopbacka)
python3 main.py --windowed --demo

# Blagdanski način rada
python3 main.py --holiday

# Pokretanje grafičkih postavki (GTK3)
python3 settings_ui.py
```

### Argumenti naredbenog retka (`main.py`)
| Argument | Opis |
|---|---|
| `--windowed` | Pokreće u promjenjivom prozoru `1280x720` umjesto *fullscreena*. |
| `--screensaver` | Strogi screensaver način: izlaz na bilo koju tipku, klik ili pomak miša (> 12 px). |
| `--mode <1-10>` | Početni preset vizualizacije (nadjačava `config.json`). |
| `--cycle-seconds <sek>` | Interval automatske promjene preseta u sekundama (nadjačava `config.json`). |
| `--max-brightness <0.15-2.00>` | Gornja granica svjetline (nadjačava `config.json`). |
| `--demo` | Koristi sintetički audio signal umjesto sistemskog loopbacka. |
| `--holiday` | Aktivira božićno-novogodišnje presete i palete. |
| `--window-id <ID>` | Opcionalni X11 Window ID (npr. za integraciju s `xscreensaver`; čita i `XSCREENSAVER_WINDOW`). |

## Tipke u interaktivnom načinu
- `SPACE` ili `1`–`9`, `0` (za 10. preset): promjena preseta vizualizacije
- `C`: promjena palete boja
- `STRELICA GORE / DOLJE`: podešavanje maksimalne svjetline (korak `0.04`)
- `A`: uključi/isključi automatsku izmjenu preseta
- `N`: uključi/isključi prikaz izvođača i naziva pjesme (MPRIS2)
- `ESC` ili `Q`: izlaz

## Konfiguracija (`config.json`)
Sve postavke se automatski spremaju u `config.json`, a `idle_watcher.py` ih dinamički učitava bez potrebe za ponovnim pokretanjem.

| Ključ | Zadana vrijednost (`config.py`) | Opis |
|---|---|---|
| `enabled` | `true` | Omogućuje/onemogućuje automatsko pokretanje putem `idle_watcher.py`. |
| `idle_seconds` | `120` | Vrijeme neaktivnosti (u sekundama) prije pokretanja screensavera. |
| `cycle_seconds` | `120` | Vrijeme između promjena preseta (u sekundama). |
| `auto_cycle` | `true` | Automatska izmjena preseta. |
| `random_cycle` | `true` | Nasumičan (umjesto sekvencijalnog) redoslijed preseta. |
| `default_mode` | `0` | Početni preset (`0` = nasumično, `1..N` = određeni preset). |
| `default_palette` | `0` | Početna paleta boja (`0` = nasumično, `1..N` = određena paleta). |
| `max_brightness` | `0.55` | Maksimalna svjetlina (`0.15`–`2.00`). |
| `pulse_strength` | `1.0` | Jačina pulsiranja svjetline na bas, glasnoću i *beat* (`0.0`–`2.0`). |
| `binary_speed` | `1.0` | Brzina čestica u *Binary Ring* / *Binary Horizon* presetima (`0.2`–`2.5`). |
| `show_track_info` | `true` | Prikazuje izvođača i naziv pjesme (MPRIS2). |
| `holiday_mode` | `false` | Aktivira blagdanski način rada (božićno-novogodišnji preseti i palete). |
| `inhibit_on_video` | `true` | Pauzira pokretanje screensavera dok je aktivan video / *fullscreen* prozor. |

## Automatsko pokretanje u sustavu (X11)
Pokrenite instalacijsku skriptu iz mape projekta:
```bash
./install_autostart.sh
```
Skripta će:
1. Dodati autostart zapis u `~/.config/autostart/vu-screensaver.desktop`.
2. Instalirati prečac za postavke u izborniku aplikacija (`~/.local/share/applications/vu-screensaver-settings.desktop` — *VU Screensaver Postavke*).
3. Zaustaviti eventualnu staru instancu i pokrenuti novi `idle_watcher.py` u pozadini (log: `/tmp/vu-screensaver.log`).

*(Preporuka za GNOME ako ne želite da sustav sam ugasi ekran preko screensavera: u Postavkama → Napajanje postavite "Screen Blank" na "Never", ili pokrenite `gsettings set org.gnome.desktop.session idle-delay 0`.)*

## Struktura projekta
- `main.py` — ulazna točka, CLI argumenti, Pygame/OpenGL petlja i upravljanje tipkama
- `visualizer.py` — ModernGL shaderi, *tone-mapping*, svi standardni i blagdanski preseti te *now playing* overlay
- `audio.py` — PulseAudio/PipeWire loopback snimanje, FFT analiza (64 pojasa), AGC, detekcija *beata* i demo način
- `now_playing.py` — pozadinski MPRIS2 D-Bus monitor aktivnih media reproduktora
- `idle_watcher.py` — X11 nadzor neaktivnosti (`libXss`) i detekcija videa/*fullscreena*
- `settings_ui.py` — GTK3 grafičko sučelje za postavke
- `config.py` / `config.json` — model i pohrana postavki
- `install_autostart.sh` — instalacija autostarta i prečaca u izborniku aplikacija
- `requirements.txt` — popis potrebnih Python biblioteka
