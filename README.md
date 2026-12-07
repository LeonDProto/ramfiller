# ramfiller

Kleines Terminal-Tool, das Arbeitsspeicher gezielt belegt und wieder freigibt - praktisch, um Software unter RAM-Druck zu testen. Es zeigt live den Systemspeicher an und lässt sich per Buttons (Maus) oder Tasten bedienen.

```
 ╭─ RAMFILLER · RAM Test Tool ────────────────────────────────────────╮
 │                                                                    │
 │  Gesamt 16,000 MB   Belegt 11,848 MB   Frei 4,152 MB               │
 │  ███████▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░   74%  │
 │  █ von uns   ▓ andere Prozesse   ░ frei                            │
 │                                                                    │
 │  Von uns belegt 2,048 MB                                           │
 │  Auto-Modus ● AN   Ziel: 1,024 MB frei                             │
 │                                                                    │
 │  Belegen    [1] +1 MB   [2] +10 MB   [3] +100 MB   [4] +1 GB       │
 │                                                                    │
 │  Freigeben  [q] -1 MB   [w] -10 MB   [e] -100 MB   [r] -1 GB       │
 │                                                                    │
 │  Steuerung  [0] Alles leeren   [a] Auto: 1 GB frei   [x] Beenden   │
 │                                                                    │
 │  › Auto: Ziel erreicht (1,024 MB frei).                            │
 ╰─ Klick oder Taste in [ ] ──────────────────────────────────────────╯
```

## Features

- Live-Anzeige von Gesamt-, belegtem und freiem RAM mit farbigem Balken (grün / gelb / rot je nach Auslastung)
- Speicher belegen in Schritten von **+1 MB, +10 MB, +100 MB, +1 GB** und wieder freigeben mit **-1 MB bis -1 GB**
- **Auto-Modus:** hält dynamisch ca. 1 GB RAM frei (siehe unten)
- Läuft unter **Linux, Windows und macOS**, nur mit der Python-Standardbibliothek
- Der belegte Speicher wird wirklich beschrieben und bei Freigabe sofort ans Betriebssystem zurückgegeben

## Starten

```bash
python3 ramfiller.py      # Linux / macOS
python ramfiller.py       # Windows
```

Voraussetzung: Python 3.8 oder neuer. Ein Terminal mit mindestens 72 Spalten und 19 Zeilen ist empfehlenswert.

| System | Oberfläche |
|---|---|
| Linux, macOS | curses mit Maus- und Tastaturbedienung |
| Windows | Tastaturbedienung ohne Zusatzpakete (Windows Terminal oder VS-Code-Terminal empfohlen). Mit installiertem `windows-curses` stattdessen curses mit Maus. |

## Bedienung

| Taste | Aktion |
|---|---|
| `1` `2` `3` `4` | +1 MB / +10 MB / +100 MB / +1 GB belegen |
| `q` `w` `e` `r` | -1 MB / -10 MB / -100 MB / -1 GB freigeben |
| `0` | alles freigeben |
| `a` | Auto-Modus an/aus |
| `x` oder `Strg+C` | beenden |

In der curses-Oberfläche kannst du die Buttons auch anklicken.

## Auto-Modus

Mit `a` regelt das Tool etwa alle 0,5 Sekunden nach, sodass ungefähr **1 GB RAM frei** bleibt:

- Ist mehr als 1 GB frei, belegt das Tool die Differenz (maximal 512 MB pro Durchlauf).
- Braucht ein anderes Programm RAM und der freie Speicher sinkt unter 1 GB, gibt das Tool entsprechend viel wieder her.
- Greifst du manuell ein (`+10 MB`, `-1 GB`, `0` ...), schaltet sich der Auto-Modus aus, damit er nicht dagegen regelt.

Die Werte stehen oben in `ramfiller.py` und lassen sich anpassen:

```python
RESERVE_MB = 1024    # so viel RAM soll frei bleiben
TOLERANCE_MB = 64    # erst ab dieser Abweichung wird nachgeregelt
MAX_STEP_MB = 512    # max. Belegung pro Durchlauf
```

## Abhängigkeiten

Keine. Die `requirements.txt` enthält nur Hinweise auf optionale Pakete:

- `psutil` wird für die Speicherabfrage benutzt, falls es installiert ist. Sonst liest das Tool den Speicher selbst aus (`/proc/meminfo` unter Linux, Windows-API unter Windows, `vm_stat` unter macOS).
- `windows-curses` ersetzt unter Windows die Tastatur-Oberfläche durch die Maus-Oberfläche. Für sehr neue Python-Versionen gibt es es teilweise noch nicht, deshalb ist es nicht nötig.

## So funktioniert es

Das Tool belegt Speicher in 1-MB-Blöcken über anonyme `mmap`-Bereiche und beschreibt jeden Block, damit das Betriebssystem den RAM wirklich zuweist (sonst würde er nur reserviert). Beim Freigeben wird der Block geschlossen und der Speicher geht sofort zurück ans System. Angezeigt wird der *verfügbare* Speicher, also inklusive Cache, den das System bei Bedarf freigibt.

## Hinweise

- **Vorsicht bei hoher Auslastung:** Wenn du den freien RAM fast komplett ausreizt, kann das System anfangen zu swappen oder zu ruckeln, unter Linux kann der OOM-Killer Prozesse beenden. Teste mit kleinen Schritten oder einer größeren Reserve.
- Unter macOS ist der Wert für den verfügbaren Speicher eine Näherung (freie + inaktive Seiten aus `vm_stat`).
- Ist die Konsole nicht UTF-8-fähig, benutzt das Tool automatisch ASCII-Zeichen für Rahmen und Balken.

## Fehlerbehebung

- **Anzeige unter Windows kaputt oder mit Steuerzeichen:** Im Windows Terminal oder im Terminal von VS Code starten. Sehr alte Konsolen unterstützen die benötigten ANSI-Codes nicht.
- **`curses fehlt in dieser Python-Installation`:** Unter Linux/macOS ist curses normalerweise dabei. Bei manchen minimalen Python-Builds fehlt das Modul.
- **Systemspeicher konnte nicht gelesen werden:** `pip install psutil` als Ausweichlösung.