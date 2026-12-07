#!/usr/bin/env python3

import locale
import mmap
import os
import re
import shutil
import subprocess
import sys
import time

try:
    import curses
except ImportError:  # z.B. Windows ohne windows-curses
    curses = None

MB = 1024 * 1024

# Auto-Modus: hält den freien RAM dynamisch bei ca. RESERVE_MB
RESERVE_MB = 1024    # so viel RAM soll frei bleiben
TOLERANCE_MB = 64    # erst ab dieser Abweichung wird nachgeregelt
MAX_STEP_MB = 512    # max. Belegung pro Durchlauf (hält die UI flüssig)

# (Zeilenname, [(Button-Label, Delta in MB bzw. Aktion, Taste), ...])
ROWS = [
    ("Belegen", [("+1 MB", 1, "1"), ("+10 MB", 10, "2"), ("+100 MB", 100, "3"), ("+1 GB", 1024, "4")]),
    ("Freigeben", [("-1 MB", -1, "q"), ("-10 MB", -10, "w"), ("-100 MB", -100, "e"), ("-1 GB", -1024, "r")]),
    ("Steuerung", [("Alles leeren", "free", "0"),
                   (f"Auto: {RESERVE_MB / 1024:g} GB frei", "auto", "a"),
                   ("Beenden", "quit", "x")]),
]

chunks = []  # je 1 MB, anonymes mmap -> wird beim close() sofort ans OS zurückgegeben
auto = {"on": False}


# ------------------------------------------------------------ Speicher

def parse_vm_stat(text):
    """macOS: verfügbarer Speicher in Bytes aus der Ausgabe von `vm_stat`."""
    page = int(re.search(r"page size of (\d+)", text).group(1))
    pages = {}
    for line in text.splitlines():
        key, sep, val = line.partition(":")
        val = val.strip().rstrip(".")
        if sep and val.isdigit():
            pages[key.strip()] = int(val)
    return (pages["Pages free"] + pages["Pages inactive"]) * page


def system_memory():
    """Gibt (total, used) in Bytes zurück; used = total - verfügbar."""
    try:
        import psutil  # optional, wird benutzt falls vorhanden
        m = psutil.virtual_memory()
        return m.total, m.total - m.available
    except ImportError:
        pass

    if sys.platform.startswith("win"):
        import ctypes

        class MEMSTATUS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        s = MEMSTATUS()
        s.dwLength = ctypes.sizeof(MEMSTATUS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
        return s.ullTotalPhys, s.ullTotalPhys - s.ullAvailPhys

    try:
        if sys.platform == "darwin":
            total = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]))
            avail = parse_vm_stat(subprocess.check_output(["vm_stat"], text=True))
            return total, total - avail
        info = {}  # Linux
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":")
                info[k] = int(v.split()[0]) * 1024
        return info["MemTotal"], info["MemTotal"] - info["MemAvailable"]
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, AttributeError):
        sys.exit("Systemspeicher konnte nicht gelesen werden (optional: pip install psutil).")


def change(mb):
    """Belegt (mb > 0) oder gibt frei (mb < 0). Gibt Statustext zurück."""
    if mb > 0:
        done = 0
        try:
            for _ in range(mb):
                m = mmap.mmap(-1, MB)
                m.write(b"\x01" * MB)  # beschreiben, damit der RAM wirklich belegt wird
                chunks.append(m)
                done += 1
        except (OSError, MemoryError, ValueError):
            return f"Speicher voll! Nur +{done} MB belegt."
        return f"+{done} MB belegt."
    n = min(-mb, len(chunks))
    for _ in range(n):
        chunks.pop().close()
    return f"-{n} MB freigegeben."


def handle(action):
    """Führt eine Aktion aus. Gibt (beenden?, Statustext) zurück."""
    if action == "quit":
        return True, ""
    if action == "auto":
        auto["on"] = not auto["on"]
        return False, "Auto-Modus an." if auto["on"] else "Auto-Modus aus."
    # manuelle Eingriffe schalten den Auto-Modus aus, damit er nicht dagegen regelt
    note = " (Auto aus)" if auto["on"] else ""
    auto["on"] = False
    if action == "free":
        return False, (change(-len(chunks)) if chunks else "Nichts zu leeren.") + note
    return False, change(action) + note


def auto_step():
    """Regelt die Belegung so nach, dass ca. RESERVE_MB frei bleiben."""
    total, used = system_memory()
    free_mb = (total - used) // MB
    diff = free_mb - RESERVE_MB  # >0: zu viel frei -> belegen, <0: zu wenig -> freigeben
    if diff > TOLERANCE_MB:
        return "Auto: " + change(min(diff, MAX_STEP_MB))
    if diff < -TOLERANCE_MB:
        return "Auto: " + (change(diff) if chunks else "zu wenig frei, aber nichts von uns belegt.")
    return f"Auto: Ziel erreicht ({free_mb:,} MB frei)."


def key_action(ch):
    for _, row in ROWS:
        for _, act, key in row:
            if ch.lower() == key:
                return act
    return None


def snapshot():
    total, used = system_memory()
    return {"total": total // MB, "used": used // MB, "free": (total - used) // MB,
            "mine": len(chunks), "pct": used / total}


# ------------------------------------------- Darstellung (für beide UIs)

# Stil: (Vordergrund, Hintergrund, Flags)   Flags: b = fett, d = gedimmt
COLORS = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]
STYLES = {
    "border": ("cyan", None, ""),
    "title": ("cyan", None, "b"),
    "dim": (None, None, "d"),
    "bold": (None, None, "b"),
    "ok": ("green", None, ""),
    "warn": ("yellow", None, ""),
    "bad": ("red", None, ""),
    "ours": ("cyan", None, "b"),
    "status": (None, None, "b"),
    "btn_add": ("black", "green", ""),
    "btn_sub": ("black", "red", ""),
    "btn_auto": ("white", "blue", ""),
    "btn_auto_on": ("black", "cyan", "b"),
    "btn_misc": ("black", "white", ""),
}

UNICODE = dict(tl="╭", tr="╮", bl="╰", br="╯", h="─", v="│", full="█", mid="▓", low="░",
               on="●", off="○", arrow="›", dot="·")
ASCII = dict(tl="+", tr="+", bl="+", br="+", h="-", v="|", full="#", mid="=", low=".",
             on="*", off="o", arrow=">", dot="-")


def pick_glyphs(encoding):
    """Unicode-Rahmen/Balken, wenn das Terminal sie ausgeben kann, sonst ASCII."""
    try:
        for ch in UNICODE.values():
            ch.encode(encoding or "ascii")
        return UNICODE
    except (UnicodeEncodeError, LookupError):
        return ASCII


GLYPHS = ASCII


def build_screen(width, status, mouse=True):
    """Baut den Bildschirm. Gibt (Zeilen, Button-Rechtecke) zurück.

    Zeile = Liste von (Text, Stil); Rechteck = (y, x_start, x_ende, Aktion).
    """
    g = GLYPHS
    W = 70 if width >= 72 else max(40, width - 2)  # Breite des Rahmens
    inner = W - 6                                    # nutzbare Breite im Rahmen
    s = snapshot()
    lvl = "ok" if s["pct"] < 0.7 else "warn" if s["pct"] < 0.9 else "bad"
    lines, rects = [], []

    def length(segs):
        return sum(len(t) for t, _ in segs)

    def border(left, right, segs):
        segs = [(" ", ""), (left + g["h"], "border")] + segs
        fill = max(0, W - length(segs))
        return segs + [(g["h"] * fill, "border"), (right, "border")]

    def row(segs):
        pad = " " * max(0, inner - length(segs))
        lines.append([(" ", ""), (g["v"], "border"), ("  ", "")] + segs
                     + [(pad, ""), ("  ", ""), (g["v"], "border")])

    # Kopf
    lines.append(border(g["tl"], g["tr"], [(" ", ""), ("RAMFILLER", "title"),
                                            (f" {g['dot']} RAM Test Tool ", "dim")]))
    row([])
    row([("Gesamt ", "dim"), (f"{s['total']:,} MB", "bold"),
         ("   Belegt ", "dim"), (f"{s['used']:,} MB", lvl),
         ("   Frei ", "dim"), (f"{s['free']:,} MB", "ok")])

    # Balken
    bw = inner - 6
    used_w = round(bw * s["pct"])
    ours_w = min(used_w, round(bw * s["mine"] / s["total"]) if s["mine"] else 0)
    row([(g["full"] * ours_w, "ours"), (g["mid"] * (used_w - ours_w), lvl),
         (g["low"] * (bw - used_w), "dim"), (f" {s['pct']:5.0%}", lvl)])
    row([(g["full"], "ours"), (" von uns   ", "dim"), (g["mid"], lvl),
         (" andere Prozesse   ", "dim"), (g["low"], "dim"), (" frei", "dim")])
    row([])

    # Infos
    row([("Von uns belegt ", "dim"), (f"{s['mine']:,} MB", "ours")])
    if auto["on"]:
        row([("Auto-Modus ", "dim"), (g["on"] + " AN", "ok"),
             (f"   Ziel: {RESERVE_MB:,} MB frei", "dim")])
    else:
        row([("Auto-Modus ", "dim"), (g["off"] + " aus", "dim")])
    row([])

    # Buttons
    for name, buttons in ROWS:
        segs, x = [(f"{name:<10}", "dim")], 4 + 10
        for i, (label, act, key) in enumerate(buttons):
            if i:
                segs.append((" ", ""))
                x += 1
            text = f" [{key}] {label} "
            if act == "auto":
                style = "btn_auto_on" if auto["on"] else "btn_auto"
            elif isinstance(act, int):
                style = "btn_add" if act > 0 else "btn_sub"
            else:
                style = "btn_misc"
            segs.append((text, style))
            rects.append((len(lines), x, x + len(text), act))
            x += len(text)
        row(segs)
        row([])

    # Status + Fuß
    msg = status[:inner - 2]
    row([(g["arrow"] + " ", "dim"),
         (msg, "bad" if "voll" in status else "status")])
    hint = "Klick oder Taste in [ ]" if mouse else "Taste in [ ] drücken · Strg+C beendet"
    lines.append(border(g["bl"], g["br"], [(" ", ""), (hint, "dim"), (" ", "")]))
    return lines, rects


# ------------------------------------------- UI 1: curses (Linux/macOS)

def put(win, y, x, text, attr=0):
    try:
        win.addstr(y, x, text, attr)
    except curses.error:
        pass


def curses_attrs():
    colors = curses.has_colors()
    default = -1
    if colors:
        curses.start_color()
        try:
            curses.use_default_colors()
        except curses.error:
            default = curses.COLOR_BLACK
    attrs = {"": 0}
    for i, (name, (fg, bg, flags)) in enumerate(STYLES.items(), 1):
        a = 0
        if colors and (fg or bg):
            curses.init_pair(i, COLORS.index(fg) if fg else default,
                             COLORS.index(bg) if bg else default)
            a |= curses.color_pair(i)
        elif bg:
            a |= curses.A_REVERSE
        if "b" in flags:
            a |= curses.A_BOLD
        if "d" in flags:
            a |= curses.A_DIM
        attrs[name] = a
    return attrs


def curses_main(win):
    global GLYPHS
    GLYPHS = pick_glyphs(locale.getpreferredencoding(False))
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    curses.mousemask(curses.ALL_MOUSE_EVENTS)
    attrs = curses_attrs()
    win.timeout(500)  # Anzeige 2x pro Sekunde aktualisieren
    status = "Bereit."

    while True:
        lines, rects = build_screen(win.getmaxyx()[1], status)
        win.erase()
        for y, segs in enumerate(lines):
            x = 0
            for text, style in segs:
                put(win, y, x, text, attrs.get(style, 0))
                x += len(text)
        win.refresh()

        ch = win.getch()
        action = None
        if ch == curses.KEY_MOUSE:
            try:
                _, mx, my, _, state = curses.getmouse()
            except curses.error:
                continue
            if state & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED):
                for y, x0, x1, act in rects:
                    if my == y and x0 <= mx < x1:
                        action = act
        elif 0 <= ch < 256:
            action = key_action(chr(ch))

        if action is None:
            if auto["on"]:
                status = auto_step()
            continue
        quit_, msg = handle(action)
        if quit_:
            break
        status = msg


# ------------------------------- UI 2: Tastatur-UI ohne curses (Windows)

def ansi_code(style):
    fg, bg, flags = STYLES[style]
    codes = []
    if "b" in flags:
        codes.append("1")
    if "d" in flags:
        codes.append("2")
    if fg:
        codes.append(str(30 + COLORS.index(fg)))
    if bg:
        codes.append(str(40 + COLORS.index(bg)))
    return "\x1b[" + ";".join(codes) + "m"


def paint_ansi(lines):
    out = []
    for segs in lines:
        out.append("".join(ansi_code(s) + t + "\x1b[0m" if s else t for t, s in segs))
    return "".join(line + "\x1b[K\n" for line in out) + "\x1b[J"


def win_read_key(timeout):
    """Wartet bis zu `timeout` Sekunden auf eine Taste. None = keine Taste."""
    import msvcrt
    end = time.time() + timeout
    while time.time() < end:
        if msvcrt.kbhit():
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):  # Sondertaste (Pfeile etc.) -> ignorieren
                msvcrt.getwch()
                return ""
            return ch
        time.sleep(0.03)
    return None


def plain_main(read_key=win_read_key):
    global GLYPHS
    GLYPHS = pick_glyphs(sys.stdout.encoding)
    os.system("")  # aktiviert ANSI-Escape-Codes in der Windows-Konsole
    out = sys.stdout
    out.write("\x1b[?25l\x1b[2J")  # Cursor aus, Bildschirm leeren
    status = "Bereit."
    try:
        while True:
            width = shutil.get_terminal_size((80, 24)).columns
            lines, _ = build_screen(width, status, mouse=False)
            out.write("\x1b[H" + paint_ansi(lines))
            out.flush()
            ch = read_key(0.5)
            if ch == "\x03":  # Ctrl+C
                break
            action = key_action(ch) if ch else None
            if action is None:
                if auto["on"]:
                    status = auto_step()
                continue
            quit_, msg = handle(action)
            if quit_:
                break
            status = msg
    finally:
        out.write("\x1b[?25h\x1b[0m\n")
        out.flush()


if __name__ == "__main__":
    try:
        if curses is not None:
            locale.setlocale(locale.LC_ALL, "")  # nötig für Unicode-Zeichen in curses
            curses.wrapper(curses_main)
        elif sys.platform.startswith("win"):
            plain_main()
        else:
            sys.exit("curses fehlt in dieser Python-Installation.")
    except KeyboardInterrupt:
        pass