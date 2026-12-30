#!/usr/bin/env python3
"""EAGLE-Doku-Generator fuer EAGLE 6+ XML-Dateien (.sch / .brd).

Erzeugt pro Projekt (gleicher Dateiname fuer .sch und .brd):

  renders/<P>-sheet<N>.svg|png   Schaltplanseiten (mehrere Rahmen pro Blatt = mehrere Seiten)
  renders/<P>-top.svg|png        Board-Oberseite, fotorealistisch
  renders/<P>-bottom.svg|png     Board-Unterseite (gespiegelt, wie von unten gesehen)
  renders/<P>-layout.svg|png     Technische Layoutansicht (alle Lagen, Luftlinien)
  pdfs/<P>-schematic.pdf         Schaltplan (Vektor, A4 quer, 1:1)
  pdfs/<P>-board.pdf             Board-Ansichten (Vektor)
  pdfs/<P>-doku.pdf              Gesamtdokumentation: Deckblatt, Schaltplan, Board, BOM, Prüfbericht
  bom/<P>-bom.csv                Stückliste
  checks/<P>-checks.md           Automatische Prüfungen (ERC-light, Schaltplan <-> Board)
  index.html, README.md          Uebersichtsseite (GitHub Pages / eagle-docs-Branch)

Usage:
  eagle_render.py [--out DIR] [--png-dpi 200] [--commit SHA] [--repo OWNER/REPO] FILES...

Abhaengigkeiten: cairosvg, shapely, pypdf (siehe scripts/requirements.txt)
"""
import argparse
import collections
import csv
import datetime
import html
import io
import math
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

try:
    import cairosvg
except ImportError:  # pragma: no cover
    cairosvg = None
try:
    from shapely.geometry import LineString, Point, Polygon, box
    from shapely.ops import unary_union, polygonize
    from shapely import affinity
except ImportError:  # pragma: no cover
    LineString = None

FONT = "DejaVu Sans, Liberation Sans, Arial, Helvetica, sans-serif"
MONO = "DejaVu Sans Mono, Liberation Mono, Courier New, monospace"
FONT_SCALE = 1.25          # EAGLE-Textgroesse (Versalhoehe) -> SVG font-size
CAP = 0.73                 # Versalhoehe / font-size (DejaVu Sans)
A4 = (297.0, 210.0)

# --------------------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------------------


def esc(s):
    return html.escape(str(s), quote=True)


def fnum(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def parse_len(v, default=0.0):
    """'0.15mm' / '8mil' / '0.25' -> mm."""
    if v is None:
        return default
    m = re.match(r"^\s*([-+0-9.eE]+)\s*(mm|mil|in|inch)?\s*$", str(v))
    if not m:
        return default
    x = float(m.group(1))
    unit = m.group(2) or "mm"
    return {"mm": x, "mil": x * 0.0254, "in": x * 25.4, "inch": x * 25.4}[unit]


def lib_key(el):
    """Library-Schluessel eines Bauteils (part/element): Name + URN.

    Eine lokale und eine verwaltete Library duerfen in EAGLE denselben Namen tragen; nur die
    URN unterscheidet sie.
    """
    return el.get("library"), el.get("library_urn") or ""


def parse_rot(rot):
    rot = rot or "R0"
    mirror = "M" in rot
    spin = "S" in rot
    digits = re.sub(r"[^0-9.]", "", rot)
    return mirror, spin, float(digits or 0) % 360


class Xf:
    """EAGLE-Transformation: erst drehen, dann (optional) x spiegeln, dann verschieben."""

    def __init__(self, x=0.0, y=0.0, rot="R0", parent=None):
        self.mirror, self.spin, self.angle = parse_rot(rot)
        self.x, self.y = x, y
        a = math.radians(self.angle)
        self.c, self.s = math.cos(a), math.sin(a)
        self.parent = parent

    def local(self, px, py):
        rx = px * self.c - py * self.s
        ry = px * self.s + py * self.c
        if self.mirror:
            rx = -rx
        return self.x + rx, self.y + ry

    def __call__(self, px, py):
        p = self.local(px, py)
        return self.parent(*p) if self.parent else p

    def vec(self, dx, dy):
        x0, y0 = self(0, 0)
        x1, y1 = self(dx, dy)
        return x1 - x0, y1 - y0

    @property
    def total_mirror(self):
        m = self.mirror
        p = self.parent
        while p:
            m ^= p.mirror
            p = p.parent
        return m

    def text_angle(self, angle, mirror):
        """Gesamtdrehung/-spiegelung (Konvention: erst drehen, dann spiegeln) nach Transformation."""
        a = angle
        m = mirror
        t = self
        while t:
            a = a - t.angle if m else a + t.angle
            m ^= t.mirror
            t = t.parent
        return a % 360, m

    def geo_angle(self, angle, mirror=False):
        """Drehwinkel fuer symmetrische Geometrie (Pads), Spiegelung beruecksichtigt."""
        a, m = self.text_angle(angle, mirror)
        return (-a) % 360 if m else a


def arc_points(x1, y1, x2, y2, curve, segs_per_90=12):
    """Punkte entlang eines EAGLE-Bogens (curve in Grad, positiv = gegen Uhrzeigersinn)."""
    th = math.radians(curve)
    cx_, cy_ = (x1 + x2) / 2, (y1 + y2) / 2
    dx, dy = x2 - x1, y2 - y1
    c = math.hypot(dx, dy)
    if c < 1e-9 or abs(th) < 1e-9:
        return [(x1, y1), (x2, y2)]
    nx, ny = -dy / c, dx / c
    d = (c / 2) / math.tan(th / 2)
    cx, cy = cx_ + nx * d, cy_ + ny * d
    r = math.hypot(x1 - cx, y1 - cy)
    a0 = math.atan2(y1 - cy, x1 - cx)
    n = max(4, int(abs(curve) / 90 * segs_per_90))
    return [(cx + r * math.cos(a0 + th * i / n), cy + r * math.sin(a0 + th * i / n)) for i in range(n + 1)]


def split_align(align):
    ha = va = None
    for tok in (align or "bottom-left").split("-"):
        if tok in ("left", "right"):
            ha = tok
        elif tok in ("top", "bottom"):
            va = tok
        elif tok == "center":
            if ha is None and va is None and "-" not in (align or ""):
                ha = va = "center"
            elif va is None:
                va = "center"
            else:
                ha = "center"
    return (ha or "left"), (va or "bottom")


FLIP_H = {"left": "right", "right": "left", "center": "center"}
FLIP_V = {"top": "bottom", "bottom": "top", "center": "center"}


def git_date(path):
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cI", "--", path], capture_output=True,
                             text=True, cwd=os.path.dirname(os.path.abspath(path)) or ".", timeout=10).stdout.strip()
        if out:
            return datetime.datetime.fromisoformat(out)
    except Exception:
        pass
    return datetime.datetime.fromtimestamp(os.path.getmtime(path))


# --------------------------------------------------------------------------------------
# SVG-Ausgabe
# --------------------------------------------------------------------------------------


class Svg:
    """Sammelt SVG-Elemente in Weltkoordinaten (mm, y nach oben)."""

    def __init__(self, xmin, ymin, xmax, ymax, mirror_x=False, bg=None):
        self.xmin, self.ymin, self.xmax, self.ymax = xmin, ymin, xmax, ymax
        self.W, self.H = xmax - xmin, ymax - ymin
        self.mirror_x = mirror_x
        self.out = []
        self.defs = []
        self.bg = bg

    def X(self, x, y):
        xx = (self.xmax - x) if self.mirror_x else (x - self.xmin)
        return xx, self.ymax - y

    def pts(self, points):
        return " ".join(f"{a:.3f},{b:.3f}" for a, b in (self.X(*p) for p in points))

    def line(self, x1, y1, x2, y2, col, w, cap="round", extra=""):
        a, b = self.X(x1, y1)
        c, d = self.X(x2, y2)
        self.out.append(f'<line x1="{a:.3f}" y1="{b:.3f}" x2="{c:.3f}" y2="{d:.3f}" stroke="{col}" '
                        f'stroke-width="{w:.3f}" stroke-linecap="{cap}"{extra}/>')

    def polyline(self, points, col, w, extra=""):
        self.out.append(f'<polyline points="{self.pts(points)}" fill="none" stroke="{col}" '
                        f'stroke-width="{w:.3f}" stroke-linecap="round" stroke-linejoin="round"{extra}/>')

    def polygon(self, points, fill, stroke="none", w=0.0, extra=""):
        self.out.append(f'<polygon points="{self.pts(points)}" fill="{fill}" stroke="{stroke}" '
                        f'stroke-width="{w:.3f}" stroke-linejoin="round"{extra}/>')

    def circle(self, x, y, r, fill="none", stroke="none", w=0.0, extra=""):
        cx, cy = self.X(x, y)
        self.out.append(f'<circle cx="{cx:.3f}" cy="{cy:.3f}" r="{r:.3f}" fill="{fill}" stroke="{stroke}" '
                        f'stroke-width="{w:.3f}"{extra}/>')

    def rect(self, x1, y1, x2, y2, fill="none", stroke="none", w=0.0, rx=0, extra=""):
        a, b = self.X(x1, y1)
        c, d = self.X(x2, y2)
        self.out.append(f'<rect x="{min(a, c):.3f}" y="{min(b, d):.3f}" width="{abs(c - a):.3f}" '
                        f'height="{abs(d - b):.3f}" rx="{rx:.3f}" fill="{fill}" stroke="{stroke}" '
                        f'stroke-width="{w:.3f}"{extra}/>')

    def geom(self, g, fill, stroke="none", w=0.0, extra=""):
        """shapely-Geometrie als Pfad (evenodd)."""
        if g is None or g.is_empty:
            return
        polys = [g] if g.geom_type == "Polygon" else [p for p in getattr(g, "geoms", []) if p.geom_type == "Polygon"]
        d = []
        for p in polys:
            for ring in [p.exterior] + list(p.interiors):
                cs = list(ring.coords)
                if len(cs) < 3:
                    continue
                d.append("M" + " L".join(f"{a:.3f} {b:.3f}" for a, b in (self.X(*c) for c in cs)) + " Z")
        if d:
            self.out.append(f'<path d="{" ".join(d)}" fill="{fill}" fill-rule="evenodd" stroke="{stroke}" '
                            f'stroke-width="{w:.3f}" stroke-linejoin="round"{extra}/>')

    def text(self, x, y, text, size, col, angle=0.0, ha="left", va="bottom", mirror_glyph=False,
             weight="normal", family=FONT, extra="", linedist=50):
        """Text an Weltposition; angle in Grad (gegen Uhrzeigersinn), Ausrichtung nach EAGLE."""
        if text is None or text == "":
            return
        cx, cy = self.X(x, y)
        fs = size * FONT_SCALE
        mg = mirror_glyph
        a = angle
        if self.mirror_x:
            a = -a
            mg = not mg
            ha = FLIP_H[ha]
        if mg:
            ha = FLIP_H[ha]
        anchor = {"left": "start", "center": "middle", "right": "end"}[ha]
        lines = str(text).split("\n")
        pitch = size * (1 + linedist / 100.0)
        n = len(lines)
        capf = fs * CAP
        # Baseline der ersten Zeile relativ zum Ankerpunkt (y nach unten)
        if va == "bottom":
            y0 = -(n - 1) * pitch
        elif va == "top":
            y0 = capf
        else:
            y0 = capf / 2 - (n - 1) * pitch / 2
        tsp = []
        over = ""       # Ueberstriche als Linien, cairosvg unterstuetzt text-decoration nicht
        mono = family == MONO
        for i, ln in enumerate(lines):
            ln, spans = split_overline(ln)
            yb = y0 + i * pitch
            tsp.append(f'<tspan x="0" y="{yb:.3f}">{esc(ln)}</tspan>')
            xs = {"left": 0, "center": -0.5, "right": -1}[ha] * text_width(ln, size, mono)
            for s0, s1 in spans:
                xa, xb = xs + text_width(ln[:s0], size, mono), xs + text_width(ln[:s1], size, mono)
                yo = yb - capf - 0.12 * fs
                over += (f'<line x1="{xa:.3f}" y1="{yo:.3f}" x2="{xb:.3f}" y2="{yo:.3f}" stroke="{col}" '
                         f'stroke-width="{0.07 * fs:.3f}"/>')
        sx = -1 if mg else 1
        self.out.append(f'<g transform="translate({cx:.3f} {cy:.3f}) rotate({-a:.2f}) scale({sx} 1)">'
                        f'<text font-size="{fs:.3f}" fill="{col}" text-anchor="{anchor}" font-family="{family}" '
                        f'font-weight="{weight}"{extra}>{"".join(tsp)}</text>{over}</g>')

    def raw(self, s):
        self.out.append(s)

    def render(self, title=None):
        bg = f'<rect x="0" y="0" width="{self.W:.3f}" height="{self.H:.3f}" fill="{self.bg}"/>' if self.bg else ""
        t = f"<title>{esc(title)}</title>" if title else ""
        defs = f"<defs>{''.join(self.defs)}</defs>" if self.defs else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="{self.W:.3f}mm" '
                f'height="{self.H:.3f}mm" viewBox="0 0 {self.W:.3f} {self.H:.3f}">{t}{defs}{bg}\n'
                + "\n".join(self.out) + "\n</svg>\n")


def text_layout(angle, mirror, spin, align):
    """EAGLE-Lesbarkeitsregel: liefert (winkel, ha, va, glyphen_gespiegelt) fuer die Darstellung."""
    ha, va = split_align(align)
    a = angle % 360
    if mirror:
        a = (-a) % 360
        ha = FLIP_H[ha]
    if not spin and 90 < a <= 270:
        a = (a - 180) % 360
        ha, va = FLIP_H[ha], FLIP_V[va]
    return a, ha, va


# Zeichenbreiten von DejaVu Sans in 1/1000 em, Zeichen 32..126
CHAR_W = (
    318, 401, 460, 838, 636, 950, 780, 275, 390, 390, 500, 838, 318, 361, 318, 337, 636, 636, 636,
    636, 636, 636, 636, 636, 636, 636, 337, 337, 838, 838, 838, 531, 1000, 684, 686, 698, 770, 632,
    575, 775, 752, 295, 295, 656, 557, 863, 748, 787, 603, 787, 695, 635, 611, 732, 684, 989, 685,
    611, 685, 390, 337, 390, 838, 500, 500, 613, 635, 550, 635, 615, 352, 635, 634, 278, 278, 579,
    278, 974, 634, 612, 635, 635, 411, 521, 392, 634, 592, 818, 592, 592, 525, 636, 337, 636, 838,
)


def split_overline(line):
    """EAGLE: '!' schaltet den Ueberstrich um. Liefert (text ohne '!', [(start, ende), ...])."""
    if "!" not in line or len(line) < 2:
        return line, []
    out, spans, start = "", [], None
    for ch in line:
        if ch != "!":
            out += ch
        elif start is None:
            start = len(out)
        else:
            spans.append((start, len(out)))
            start = None
    if start is not None:
        spans.append((start, len(out)))
    return out, [s for s in spans if s[1] > s[0]]


def text_width(text, size, mono=False):
    def width(s):
        if mono:
            return 602 * len(s)
        return sum(CHAR_W[ord(c) - 32] if 32 <= ord(c) < 127 else 640 for c in s)
    return max(width(split_overline(s)[0]) for s in str(text).split("\n")) / 1000 * size * FONT_SCALE


def text_box(x, y, text, size, angle, ha, va, linedist=50, mono=False):
    """Eckpunkte des Textfeldes in Weltkoordinaten."""
    w = text_width(text, size, mono)
    h = size + str(text).count("\n") * size * (1 + linedist / 100.0)
    x0 = {"left": 0, "center": -w / 2, "right": -w}[ha]
    y0 = {"bottom": 0, "center": -h / 2, "top": -h}[va]
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return [(x + px * c - py * s, y + px * s + py * c)
            for px, py in ((x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h))]


# --------------------------------------------------------------------------------------
# Schaltplan
# --------------------------------------------------------------------------------------

SCH_COL = {
    "bg": "#ffffff",
    "frame": "#7f8c8d",
    "frame_text": "#2c3e50",
    "symbol": "#8e1b1b",
    "pin": "#8e1b1b",
    "pin_text": "#5d6d7e",
    "net": "#1e7d3a",
    "bus": "#1f4e9e",
    "junction": "#1e7d3a",
    "label": "#145a32",
    "name": "#1b2631",
    "value": "#4d5656",
    "info": "#34495e",
    "group": "#95a5a6",
    "default": "#34495e",
}
SCH_LAYER = {91: "net", 92: "bus", 93: "pin", 94: "symbol", 95: "name", 96: "value", 97: "info", 98: "info"}


class Schematic:
    def __init__(self, path):
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        self.root = ET.parse(path).getroot()
        self.sch = self.root.find("drawing/schematic")
        self.date = git_date(path)
        self.libs = {}
        libs = self.sch.find("libraries")
        for lib in (libs if libs is not None else []):
            self.libs[(lib.get("name"), lib.get("urn") or "")] = lib
        self.symbols = {}
        self.devicesets = {}
        for lk, lib in self.libs.items():
            for s in lib.iter("symbol"):
                self.symbols[(lk, s.get("name"))] = s
            for ds in lib.iter("deviceset"):
                self.devicesets[(lk, ds.get("name"))] = ds
        self.globals = {}
        ga = self.sch.find("attributes")
        if ga is not None:
            for a in ga:
                self.globals[a.get("name").upper()] = a.get("value") or ""
        self.parts = {p.get("name"): p for p in self.sch.find("parts")}
        self.sheets = list(self.sch.find("sheets"))
        self.pin_net = {}  # (part, gate, pin) -> net
        for sh in self.sheets:
            for net in sh.findall("nets/net"):
                for pr in net.iter("pinref"):
                    self.pin_net[(pr.get("part"), pr.get("gate"), pr.get("pin"))] = net.get("name")

    # -- Bibliotheksdaten -----------------------------------------------------------------
    def deviceset(self, part):
        return self.devicesets.get((lib_key(part), part.get("deviceset")))

    def device(self, part):
        ds = self.deviceset(part)
        if ds is None:
            return None
        for d in ds.iter("device"):
            if d.get("name", "") == part.get("device", ""):
                return d
        return None

    def gate(self, part, gname):
        ds = self.deviceset(part)
        if ds is None:
            return None
        for g in ds.iter("gate"):
            if g.get("name") == gname:
                return g
        return None

    def value(self, part):
        v = part.get("value")
        if v:
            return v
        ds = self.deviceset(part)
        if ds is None:
            return ""
        name = ds.get("name")
        tech = part.get("technology", "")
        dev = part.get("device", "")
        name = name.replace("*", tech) if "*" in name else name
        name = name.replace("?", dev) if "?" in name else name + dev
        return name

    def shown_value(self, part):
        """Wert, wie EAGLE ihn im Schaltplan zeigt: leer, wenn der Anwender ihn selbst setzen muss."""
        ds = self.deviceset(part)
        if not part.get("value") and ds is not None and ds.get("uservalue") == "yes":
            return ""
        return self.value(part)

    def part_attrs(self, part):
        attrs = {}
        dev = self.device(part)
        if dev is not None:
            for t in dev.iter("technology"):
                if t.get("name", "") == part.get("technology", ""):
                    for a in t.findall("attribute"):
                        attrs[a.get("name").upper()] = a.get("value") or ""
        for a in part.findall("attribute"):
            attrs[a.get("name").upper()] = a.get("value") or ""
        return attrs

    def package_name(self, part):
        d = self.device(part)
        return d.get("package") if d is not None else None

    def pin_pads(self, part):
        d = self.device(part)
        res = {}
        if d is not None and d.find("connects") is not None:
            for c in d.find("connects"):
                res[(c.get("gate"), c.get("pin"))] = c.get("pad")
        return res

    def is_frame_symbol(self, sym):
        return sym is not None and sym.find("frame") is not None

    # -- Seiten -----------------------------------------------------------------------------
    def pages(self):
        """Liste von (sheet_index, frame_rect oder None)."""
        res = []
        for si, sh in enumerate(self.sheets, 1):
            frames = []
            for inst in sh.findall("instances/instance"):
                part = self.parts.get(inst.get("part"))
                g = self.gate(part, inst.get("gate")) if part is not None else None
                sym = self.symbols.get((lib_key(part), g.get("symbol"))) if g is not None else None
                if self.is_frame_symbol(sym):
                    xf = Xf(fnum(inst.get("x")), fnum(inst.get("y")), inst.get("rot"))
                    pts = []
                    for el in sym:
                        pts.extend(prim_points(el, xf))
                    if pts:
                        frames.append(bbox_of(pts))
            for fr in sh.findall("plain/frame"):
                frames.append((fnum(fr.get("x1")), fnum(fr.get("y1")), fnum(fr.get("x2")), fnum(fr.get("y2"))))
            if frames:
                frames.sort(key=lambda r: (-r[3], r[0]))
                for fr in frames:
                    res.append((si, fr))
            else:
                res.append((si, None))
        return res

    def subst_ctx(self, page_no, page_total, part=None, gname=None):
        ctx = dict(self.globals)
        ctx.update({
            "SHEET": f"{page_no}/{page_total}", "SHEETNR": str(page_no), "SHEETS": str(page_total),
            "SHEETNR_TOTAL": str(page_total),
            "DRAWING_NAME": self.name,
            "LAST_DATE_TIME": self.date.strftime("%d.%m.%Y %H:%M"),
            "PLOT_DATE_TIME": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
        })
        if part is not None:
            ctx.update(self.part_attrs(part))
            ctx["NAME"] = part.get("name")
            ctx["PART"] = part.get("name")
            ctx["GATE"] = gname or ""
            ctx["VALUE"] = self.shown_value(part)
            nets = sorted({n for (p, g, pin), n in self.pin_net.items() if p == part.get("name")})
            ctx["TP_SIGNAL_NAME"] = ", ".join(nets)
        return ctx

    def render_page(self, sheet_idx, frame, page_no, page_total):
        sh = self.sheets[sheet_idx - 1]
        ctx_glob = self.subst_ctx(page_no, page_total)

        def sub(text, ctx):
            if text and text.startswith(">") and len(text) > 1:
                key = text[1:].strip().upper()
                return ctx.get(key, "")
            return text

        dr = Drawer(SCH_COL)
        plain = sh.find("plain")
        if plain is not None:
            for el in plain:
                dr.in_groups(el)
                if el.tag == "frame":
                    dr.frame(el, Xf())
                else:
                    dr.element(el, Xf(), lambda t: sub(t, ctx_glob))
        for inst in sh.findall("instances/instance"):
            part = self.parts.get(inst.get("part"))
            dr.in_groups(inst)
            if part is None:
                continue
            g = self.gate(part, inst.get("gate"))
            if g is None:
                continue
            sym = self.symbols.get((lib_key(part), g.get("symbol")))
            if sym is None:
                continue
            is_frame = self.is_frame_symbol(sym)
            dr.cells = []
            ctx = self.subst_ctx(page_no, page_total, part, g.get("name"))
            xf = Xf(fnum(inst.get("x")), fnum(inst.get("y")), inst.get("rot"))
            if is_frame:
                # senkrechte Linien des Schriftfelds begrenzen die Texte
                for el in sym.findall("wire"):
                    (xa, ya), (xb, yb) = prim_points(el, xf)
                    if abs(xa - xb) < 0.01:
                        dr.cells.append((xa, min(ya, yb), max(ya, yb)))
            smashed = inst.get("smashed") == "yes"
            inst_attrs = {a.get("name").upper() for a in inst.findall("attribute")}
            skip = set()
            if smashed:
                skip = {"NAME", "VALUE", "PART", "GATE"} | inst_attrs
            pads = self.pin_pads(part)
            show_gate = len(list(self.deviceset(part).iter("gate"))) > 1 and not g.get("name", "").startswith("G$")
            if show_gate:
                ctx["NAME"] = part.get("name") + g.get("name")
            for el in sym:
                if el.tag == "text":
                    t = (el.text or "").strip()
                    if t.startswith(">") and t[1:].strip().upper() in skip:
                        continue
                if el.tag == "pin":
                    dr.pin(el, xf, pads.get((g.get("name"), el.get("name"))))
                elif el.tag == "frame":
                    dr.frame(el, xf)
                else:
                    dr.element(el, xf, lambda t, c=ctx: sub(t, c), color="frame" if is_frame else None)
            for a in inst.findall("attribute"):
                disp = a.get("display", "value")
                if disp == "off":
                    continue
                an = a.get("name").upper()
                val = ctx.get(an, "")
                txt = {"value": val, "name": a.get("name"), "both": f"{a.get('name')}={val}"}.get(disp, val)
                if not txt:
                    continue
                dr.text_el(a, Xf(), txt, layer=int(a.get("layer", 95)), color="frame_text" if is_frame else None)
        dr.cells = []
        for net in sh.findall("nets/net"):
            for seg in net.findall("segment"):
                for el in seg:
                    dr.in_groups(el)
                    if el.tag == "wire":
                        dr.wire(el, Xf(), cls="net")
                    elif el.tag == "junction":
                        dr.junction(fnum(el.get("x")), fnum(el.get("y")))
                    elif el.tag == "label":
                        dr.label(el, net.get("name"), xref=el.get("xref") == "yes")
        for bus in sh.findall("busses/bus"):
            for seg in bus.findall("segment"):
                for el in seg:
                    dr.in_groups(el)
                    if el.tag == "wire":
                        dr.wire(el, Xf(), cls="bus")
                    elif el.tag == "label":
                        dr.label(el, bus.get("name"), xref=el.get("xref") == "yes", cls="bus")
        dr.in_groups(None)
        dr.groups(self.sch.findall("groups/schematic_group"))
        if frame is not None:
            x1, y1, x2, y2 = frame
            m = 1.5
            bb = (x1 - m, y1 - m, x2 + m, y2 + m)
        else:
            bb = dr.bbox(margin=5)
        if bb is None:
            return None
        svg = Svg(*bb, bg=SCH_COL["bg"])
        dr.emit(svg)
        return svg.render(title=f"{self.name} Blatt {page_no}")


def prim_points(el, xf):
    t = el.tag
    try:
        if t == "wire":
            return [xf(fnum(el.get("x1")), fnum(el.get("y1"))), xf(fnum(el.get("x2")), fnum(el.get("y2")))]
        if t in ("rectangle", "frame"):
            return [xf(fnum(el.get("x1")), fnum(el.get("y1"))), xf(fnum(el.get("x2")), fnum(el.get("y2")))]
        if t == "circle":
            r = fnum(el.get("radius")) + fnum(el.get("width")) / 2
            x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
            return [(x - r, y - r), (x + r, y + r)]
        if t == "polygon":
            return [xf(fnum(v.get("x")), fnum(v.get("y"))) for v in el.findall("vertex")]
        if t in ("pin", "text", "junction", "label", "hole", "pad", "smd", "via"):
            return [xf(fnum(el.get("x")), fnum(el.get("y")))]
    except Exception:
        pass
    return []


def bbox_of(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


DASH = {"longdash": ' stroke-dasharray="2 1"', "shortdash": ' stroke-dasharray="0.8 0.8"',
        "dashdot": ' stroke-dasharray="2 0.6 0.4 0.6"'}


class Drawer:
    """Schaltplan-Primitive sammeln (Weltkoordinaten) und in SVG ausgeben."""

    def __init__(self, colors):
        self.C = colors
        self.ops = []   # (z, callable(svg))
        self.pts = []
        self.cells = []     # senkrechte Zellgrenzen (x, y1, y2) des Schriftfelds
        self.cur_groups = []
        self.group_pts = collections.defaultdict(list)

    def col(self, layer, override=None):
        if override:
            return self.C.get(override, override)
        return self.C.get(SCH_LAYER.get(layer, "default"), self.C["default"])

    def add(self, z, fn, pts):
        self.ops.append((z, len(self.ops), fn))
        self.pts.extend(pts)
        for g in self.cur_groups:
            self.group_pts[g].extend(pts)

    def in_groups(self, el):
        """Folgende Primitive gehoeren zu den Schaltplangruppen dieses Elements."""
        self.cur_groups = (el.get("grouprefs") or "").split() if el is not None else []

    def groups(self, defs, grid=2.54):
        """Rahmen und Namen der Schaltplangruppen; wie in EAGLE im Raster um den Inhalt gelegt."""
        parents = {g.get("name"): (g.get("grouprefs") or "").split() for g in defs}

        def depth(n, seen=()):
            return 0 if n in seen else 1 + max([depth(p, seen + (n,)) for p in parents.get(n, [])], default=0)

        c = self.C["group"]
        for g in sorted(defs, key=lambda e: -depth(e.get("name"))):  # innere zuerst
            name = g.get("name")
            if not self.group_pts.get(name):
                continue
            x1, y1, x2, y2 = bbox_of(self.group_pts[name])
            x1, y1 = (math.floor(v / grid - 0.5 + 1e-6) * grid for v in (x1, y1))
            x2, y2 = (math.ceil(v / grid + 1 - 1e-6) * grid for v in (x2, y2))
            dash = DASH.get(g.get("style"), "")
            xm, yt, size = (x1 + x2) / 2, y2 + 0.5, 1.6
            self.cur_groups = parents[name]
            self.add(1, lambda s, r=(x1, y1, x2, y2), d=dash: s.rect(*r, stroke=c, w=0.2, extra=d),
                     [(x1, y1), (x2, y2)])
            self.add(5, lambda s, a=(xm, yt, name, size): s.text(*a, c, 0, "center", "bottom"),
                     text_box(xm, yt, name, size, 0, "center", "bottom"))
        self.cur_groups = []

    def bbox(self, margin=5):
        if not self.pts:
            return None
        x1, y1, x2, y2 = bbox_of(self.pts)
        return x1 - margin, y1 - margin, x2 + margin, y2 + margin

    def emit(self, svg):
        for _, _, fn in sorted(self.ops, key=lambda o: (o[0], o[1])):
            fn(svg)

    # -- Primitive ----------------------------------------------------------------------
    def wire(self, el, xf, cls=None, color=None):
        layer = int(el.get("layer", 94))
        c = self.col(layer, color or cls)
        w = fnum(el.get("width"))
        w = max(w, {"net": 0.18, "bus": 0.45}.get(cls, 0.2))
        a = xf(fnum(el.get("x1")), fnum(el.get("y1")))
        b = xf(fnum(el.get("x2")), fnum(el.get("y2")))
        curve = fnum(el.get("curve"))
        style = el.get("style", "continuous")
        dash = DASH.get(style, "")
        z = 3 if cls in ("net", "bus") else 2
        if curve:
            if xf.total_mirror:
                curve = -curve
            pts = arc_points(a[0], a[1], b[0], b[1], curve)
            self.add(z, lambda s: s.polyline(pts, c, w, dash), pts)
        else:
            self.add(z, lambda s: s.line(a[0], a[1], b[0], b[1], c, w, extra=dash), [a, b])

    def element(self, el, xf, sub, color=None):
        t = el.tag
        layer = int(el.get("layer", 94))
        c = self.col(layer, color)
        if t == "wire":
            self.wire(el, xf, color=color)
        elif t == "rectangle":
            x1, y1, x2, y2 = (fnum(el.get(k)) for k in ("x1", "y1", "x2", "y2"))
            r = Xf(0, 0, el.get("rot"))
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            pts = [xf(cx + px, cy + py) for px, py in
                   (r.local(x1 - cx, y1 - cy), r.local(x2 - cx, y1 - cy), r.local(x2 - cx, y2 - cy), r.local(x1 - cx, y2 - cy))]
            self.add(2, lambda s: s.polygon(pts, c), pts)
        elif t == "circle":
            x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
            r = fnum(el.get("radius"))
            w = fnum(el.get("width"))
            if w <= 0:
                self.add(2, lambda s: s.circle(x, y, r, fill=c), [(x - r, y - r), (x + r, y + r)])
            else:
                self.add(2, lambda s: s.circle(x, y, r, stroke=c, w=max(w, 0.15)), [(x - r, y - r), (x + r, y + r)])
        elif t == "polygon":
            pts = poly_vertices(el, xf)
            w = fnum(el.get("width"))
            if len(pts) >= 3:
                self.add(2, lambda s: s.polygon(pts, c, c, w), pts)
        elif t == "text":
            txt = sub((el.text or "").strip())
            if txt:
                self.text_el(el, xf, txt, layer, color="frame_text" if color == "frame" else None)
        elif t == "frame":
            self.frame(el, xf)
        elif t == "dimension":
            a = xf(fnum(el.get("x1")), fnum(el.get("y1")))
            b = xf(fnum(el.get("x2")), fnum(el.get("y2")))
            self.add(2, lambda s: s.line(a[0], a[1], b[0], b[1], c, 0.1), [a, b])

    def text_el(self, el, xf, txt, layer, color=None):
        x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
        m, spin, ang = parse_rot(el.get("rot"))
        ang, mirror = xf.text_angle(ang, m)
        a, ha, va = text_layout(ang, mirror, spin, el.get("align"))
        size = fnum(el.get("size"), 1.778)
        c = self.col(layer, color)
        ld = fnum(el.get("distance"), 50)
        fam = MONO if el.get("font") == "fixed" else FONT
        mono = fam == MONO
        if a == 0 and ha == "left":
            # im Schriftfeld: zu lange Texte verkleinern statt ueber die Zelle hinausragen zu lassen
            room = min([cx - x - 0.5 for cx, y1, y2 in self.cells if cx > x + 0.5 and y1 < y + size / 2 < y2],
                       default=None)
            if room is not None:
                size *= min(1.0, room / text_width(txt, size, mono))
        self.add(5, lambda s: s.text(x, y, txt, size, c, a, ha, va, family=fam, linedist=ld),
                 text_box(x, y, txt, size, a, ha, va, ld, mono))

    def junction(self, x, y):
        self.add(6, lambda s: s.circle(x, y, 0.55, fill=self.C["junction"]), [(x, y)])

    def label(self, el, name, xref=False, cls="net"):
        x, y = fnum(el.get("x")), fnum(el.get("y"))
        m, spin, ang = parse_rot(el.get("rot"))
        size = fnum(el.get("size"), 1.778)
        a, ha, va = text_layout(ang, m, spin, el.get("align", "bottom-left"))
        c = self.C["label"] if cls == "net" else self.C["bus"]
        if not xref:
            self.add(5, lambda s: s.text(x, y, name, size, c, a, ha, va), [(x, y)])
            return
        # Querverweis-Label: Flagge um den Text
        w = text_width(name, size) + size * 0.8
        h = size * 1.7
        ux, uy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        if m:
            ux = -ux
        vx, vy = -uy, ux
        if m:
            vx, vy = -vx, -vy
        p0 = (x, y)
        pts = [p0,
               (x + ux * h / 2 + vx * h / 2, y + uy * h / 2 + vy * h / 2),
               (x + ux * (w + h / 2) + vx * h / 2, y + uy * (w + h / 2) + vy * h / 2),
               (x + ux * (w + h / 2) - vx * h / 2, y + uy * (w + h / 2) - vy * h / 2),
               (x + ux * h / 2 - vx * h / 2, y + uy * h / 2 - vy * h / 2)]
        tx, ty = x + ux * (h / 2 + size * 0.4), y + uy * (h / 2 + size * 0.4)
        ta = math.degrees(math.atan2(uy, ux)) % 360
        tha = "left"
        if 90 < ta <= 270:
            ta = (ta - 180) % 360
            tha = "right"
        self.add(4, lambda s: s.polygon(pts, "#eef8f0", c, 0.15), pts)
        self.add(5, lambda s: s.text(tx, ty, name, size, c, ta, tha, "center"), pts)

    def pin(self, el, xf, pad):
        x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
        m, spin, ang = parse_rot(el.get("rot"))
        L = {"point": 0.0, "short": 2.54, "middle": 5.08, "long": 7.62}.get(el.get("length", "long"), 7.62)
        dx, dy = xf.vec(math.cos(math.radians(ang)), math.sin(math.radians(ang)))
        ex, ey = x + dx * L, y + dy * L
        c = self.C["pin"]
        func = el.get("function", "none")
        vis = el.get("visible", "both")
        pts = [(x, y), (ex, ey)]
        if L > 0:
            bub = 0.0
            if func in ("dot", "dotclk"):
                bub = 0.75
                bx, by = ex - dx * bub, ey - dy * bub
                self.add(2, lambda s: s.circle(bx, by, bub, stroke=c, w=0.18), pts)
            self.add(2, lambda s: s.line(x, y, ex - dx * 2 * bub, ey - dy * 2 * bub, c, 0.18), pts)
            if func in ("clk", "dotclk"):
                nx, ny = -dy, dx
                tri = [(ex + nx * 0.8, ey + ny * 0.8), (ex + dx * 1.3, ey + dy * 1.3), (ex - nx * 0.8, ey - ny * 0.8)]
                self.add(2, lambda s: s.polyline(tri, c, 0.18), tri)
        horiz = abs(dx) >= abs(dy)
        name = re.sub(r"@.*$", "", el.get("name", ""))
        if vis in ("pin", "both") and name and L > 0:
            gap = 1.7 if func in ("clk", "dotclk") else 0.9     # Platz fuer das Takt-Dreieck
            nx_, ny_ = ex + dx * gap, ey + dy * gap
            if horiz:
                a, ha = 0, ("left" if dx > 0 else "right")
            else:
                a, ha = 90, ("left" if dy > 0 else "right")
            self.add(5, lambda s: s.text(nx_, ny_, name, 1.4, self.C["pin_text"], a, ha, "center"), [(nx_, ny_)])
        if vis in ("pad", "both") and pad and L > 0:
            mx, my = x + dx * L * 0.5, y + dy * L * 0.5
            p = pad.split()[0]
            if horiz:
                self.add(5, lambda s: s.text(mx, my + 0.3, p, 1.0, self.C["pin_text"], 0, "center", "bottom"),
                         [(mx, my)])
            else:
                self.add(5, lambda s: s.text(mx - 0.3, my, p, 1.0, self.C["pin_text"], 90, "center", "bottom"),
                         [(mx, my)])
        if L == 0:
            self.pts.append((x, y))

    def frame(self, el, xf):
        x1, y1 = xf(fnum(el.get("x1")), fnum(el.get("y1")))
        x2, y2 = xf(fnum(el.get("x2")), fnum(el.get("y2")))
        x1, x2 = min(x1, x2), max(x1, x2)
        y1, y2 = min(y1, y2), max(y1, y2)
        cols, rows = int(el.get("columns", 0) or 0), int(el.get("rows", 0) or 0)
        c = self.C["frame"]
        bw = 3.81
        sides = {s: el.get(f"border-{s}", "yes") != "no" for s in ("left", "top", "right", "bottom")}
        ix1 = x1 + (bw if sides["left"] else 0)
        ix2 = x2 - (bw if sides["right"] else 0)
        iy1 = y1 + (bw if sides["bottom"] else 0)
        iy2 = y2 - (bw if sides["top"] else 0)
        pts = [(x1, y1), (x2, y2)]

        def draw(s):
            s.rect(x1, y1, x2, y2, stroke=c, w=0.3)
            s.rect(ix1, iy1, ix2, iy2, stroke=c, w=0.25)
            if cols > 0:
                cw = (ix2 - ix1) / cols
                for i in range(cols):
                    cx = ix1 + cw * (i + 0.5)
                    if i:
                        for (ya, yb, on) in ((iy2, y2, sides["top"]), (y1, iy1, sides["bottom"])):
                            if on:
                                s.line(ix1 + cw * i, ya, ix1 + cw * i, yb, c, 0.2)
                    if sides["top"]:
                        s.text(cx, (iy2 + y2) / 2, str(i + 1), 1.8, c, 0, "center", "center")
                    if sides["bottom"]:
                        s.text(cx, (y1 + iy1) / 2, str(i + 1), 1.8, c, 0, "center", "center")
            if rows > 0:
                rh = (iy2 - iy1) / rows
                for j in range(rows):
                    cy = iy2 - rh * (j + 0.5)
                    letter = chr(ord("A") + j)
                    if j:
                        for (xa, xb, on) in ((x1, ix1, sides["left"]), (ix2, x2, sides["right"])):
                            if on:
                                s.line(xa, iy2 - rh * j, xb, iy2 - rh * j, c, 0.2)
                    if sides["left"]:
                        s.text((x1 + ix1) / 2, cy, letter, 1.8, c, 0, "center", "center")
                    if sides["right"]:
                        s.text((ix2 + x2) / 2, cy, letter, 1.8, c, 0, "center", "center")

        self.add(0, draw, pts)


def poly_vertices(el, xf):
    vs = el.findall("vertex")
    pts = []
    for i, v in enumerate(vs):
        x, y = fnum(v.get("x")), fnum(v.get("y"))
        curve = fnum(v.get("curve"))
        nxt = vs[(i + 1) % len(vs)]
        if curve:
            seg = arc_points(x, y, fnum(nxt.get("x")), fnum(nxt.get("y")), curve)
            pts.extend(seg[:-1])
        else:
            pts.append((x, y))
    return [xf(*p) for p in pts]


# --------------------------------------------------------------------------------------
# Board
# --------------------------------------------------------------------------------------

BRD_REAL = {
    "bg": "#1c2128",
    "shadow": "#0d1014",
    "substrate": "#c9b27c",
    "mask": "#145a32",
    "mask_edge": "#0b3d22",
    "copper_mask": "#23803f",
    "exposed": "#d9b44a",
    "exposed_edge": "#b8922c",
    "silk": "#f4f6f6",
    "hole": "#1c2128",
    "hole_ring": "#0f1317",
    "offboard_pad": "#c9a440",
    "airwire": "#f7dc6f",
}

BRD_TECH = {
    "bg": "#101418",
    1: "#e74c3c", 16: "#3498db",
    "pads": "#2ecc71", "vias": "#27ae60",
    20: "#f1c40f", 21: "#ecf0f1", 22: "#aab7b8",
    25: "#d5d8dc", 26: "#95a5a6", 27: "#85929e", 28: "#717d7e",
    19: "#f7dc6f", 51: "#7f8c8d", 52: "#5d6d7e",
    "hole": "#101418",
}


class Board:
    def __init__(self, path):
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        self.root = ET.parse(path).getroot()
        self.brd = self.root.find("drawing/board")
        self.dr = {}
        d = self.brd.find("designrules")
        if d is not None:
            for p in d.findall("param"):
                self.dr[p.get("name")] = p.get("value")
        self.pkgs = {}
        libs = self.brd.find("libraries")
        for lib in (libs if libs is not None else []):
            for pkg in lib.iter("package"):
                self.pkgs[((lib.get("name"), lib.get("urn") or ""), pkg.get("name"))] = pkg
        self.elements = list(self.brd.find("elements"))
        self.signals = list(self.brd.find("signals"))
        self.contact_net = {}
        for s in self.signals:
            for c in s.findall("contactref"):
                self.contact_net[(c.get("element"), c.get("pad"))] = s.get("name")
        self.collect()

    # -- Design Rules ---------------------------------------------------------------------
    def drv(self, name, default):
        v = self.dr.get(name)
        if v is None:
            return default
        return parse_len(v, default) if re.search(r"[a-z]", v) else fnum(v.split()[0], default)

    def restring(self, drill, kind):
        if kind == "pad":
            pct, lo, hi = self.drv("rvPadTop", 0.25), self.drv("rlMinPadTop", 0.254), self.drv("rlMaxPadTop", 0.508)
        else:
            pct, lo, hi = self.drv("rvViaOuter", 0.25), self.drv("rlMinViaOuter", 0.2032), self.drv("rlMaxViaOuter", 0.508)
        return min(max(drill * pct, lo), hi)

    # -- Sammeln -------------------------------------------------------------------------
    def collect(self):
        L = collections.defaultdict(list)          # layer -> [shapely geom]  (Zeichnung, nicht Kupfer)
        self.copper = collections.defaultdict(list)  # layer -> [(net, geom)]
        self.pads = []      # dict: x,y,geom_top,geom_bot,drill,net,element,exposed
        self.smds = []      # dict: geom, layer, net
        self.vias = []
        self.holes = []     # (x,y,d)
        self.texts = []     # dict
        self.outline_lines = []
        self.milling = []
        self.airwires = []
        self.polys = []     # signal polygons
        self.elem_centers = []
        plain = self.brd.find("plain")
        for el in (plain if plain is not None else []):
            self._draw_el(el, Xf(), None, L, net=None)
        for s in self.signals:
            net = s.get("name")
            for el in s:
                if el.tag == "wire":
                    layer = int(el.get("layer"))
                    g = wire_geom(el, Xf())
                    if layer == 19:
                        self.airwires.append(wire_line(el))
                    elif layer in (1, 16) or 2 <= layer <= 15:
                        self.copper[layer].append((net, g))
                elif el.tag == "via":
                    drill = fnum(el.get("drill"), 0.3)
                    dia = fnum(el.get("diameter")) or drill + 2 * self.restring(drill, "via")
                    x, y = fnum(el.get("x")), fnum(el.get("y"))
                    shape = el.get("shape", "round")
                    g = pad_shape(shape, x, y, dia, dia, 0)
                    self.vias.append(dict(x=x, y=y, drill=drill, geom=g, net=net,
                                          tented=drill <= self.drv("mlViaStopLimit", 0)))
                    for lay in (1, 16):
                        self.copper[lay].append((net, g))
                elif el.tag == "polygon":
                    self.polys.append((net, el))
        for e in self.elements:
            pkg = self.pkgs.get((lib_key(e), e.get("package")))
            xf = Xf(fnum(e.get("x")), fnum(e.get("y")), e.get("rot"))
            self.elem_centers.append((e.get("name"), fnum(e.get("x")), fnum(e.get("y"))))
            smashed = e.get("smashed") == "yes"
            ctx = {"NAME": e.get("name"), "VALUE": e.get("value") or ""}
            for a in e.findall("attribute"):
                ctx.setdefault(a.get("name").upper(), a.get("value") or "")
            if pkg is not None:
                for ch in pkg:
                    if ch.tag == "text" and smashed:
                        t = (ch.text or "").strip().upper()
                        if t in (">NAME", ">VALUE"):
                            continue
                    self._draw_el(ch, xf, e, L, ctx=ctx)
            for a in e.findall("attribute"):
                if a.get("display", "value") == "off" or a.get("x") is None:
                    continue
                an = a.get("name").upper()
                val = {"NAME": e.get("name"), "VALUE": e.get("value") or ""}.get(an, a.get("value") or "")
                disp = a.get("display", "value")
                txt = {"value": val, "name": a.get("name"), "both": f"{a.get('name')}={val}"}.get(disp, val)
                if txt:
                    self._text(a, Xf(), txt, int(a.get("layer", 25)))
        self.L = L

    def _text(self, el, xf, txt, layer):
        x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
        m, spin, ang = parse_rot(el.get("rot"))
        ang, mirror = xf.text_angle(ang, m)
        a, ha, va = text_layout(ang, mirror, spin, el.get("align"))
        self.texts.append(dict(x=x, y=y, text=txt, size=fnum(el.get("size"), 1.27), angle=a, ha=ha, va=va,
                               mirror=mirror, layer=layer, ratio=fnum(el.get("ratio"), 8)))

    def _draw_el(self, el, xf, elem, L, net=None, ctx=None):
        t = el.tag
        mir = xf.total_mirror
        layer = int(el.get("layer", 0) or 0)
        if mir and layer:
            layer = MIRROR_LAYER.get(layer, layer)
        if t == "wire":
            if layer == 20:
                self.outline_lines.append(wire_line(el, xf))
                return
            g = wire_geom(el, xf)
            if layer == 46:
                self.milling.append(g)
            elif layer in (1, 16):
                self.copper[layer].append((None, g))
            L[layer].append(g)
        elif t == "circle":
            x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
            r, w = fnum(el.get("radius")), fnum(el.get("width"))
            if layer == 20:
                self.outline_lines.append(LineString(Point(x, y).buffer(r, 64).exterior.coords))
                return
            g = Point(x, y).buffer(r + w / 2, 48)
            if w > 0:
                g = g.difference(Point(x, y).buffer(max(r - w / 2, 0), 48))
            L[layer].append(g)
            if layer in (1, 16):
                self.copper[layer].append((None, g))
        elif t == "rectangle":
            x1, y1, x2, y2 = (fnum(el.get(k)) for k in ("x1", "y1", "x2", "y2"))
            r = Xf(0, 0, el.get("rot"))
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            pts = [xf(cx + px, cy + py) for px, py in (r.local(x1 - cx, y1 - cy), r.local(x2 - cx, y1 - cy),
                                                       r.local(x2 - cx, y2 - cy), r.local(x1 - cx, y2 - cy))]
            g = Polygon(pts)
            L[layer].append(g)
            if layer in (1, 16):
                self.copper[layer].append((None, g))
        elif t == "polygon":
            pts = poly_vertices(el, xf)
            if len(pts) >= 3:
                g = Polygon(pts).buffer(fnum(el.get("width")) / 2)
                L[layer].append(g)
                if layer in (1, 16):
                    self.copper[layer].append((None, g))
        elif t == "hole":
            x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
            self.holes.append((x, y, fnum(el.get("drill"))))
        elif t == "text":
            txt = (el.text or "").strip()
            if txt.startswith(">"):
                txt = (ctx or {}).get(txt[1:].upper(), "")
            if txt:
                el2 = dict(el.attrib)
                el2["layer"] = str(layer)
                self._text(_Attr(el2), xf, txt, layer)
        elif t == "pad":
            x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
            drill = fnum(el.get("drill"))
            dia = fnum(el.get("diameter")) or drill + 2 * self.restring(drill, "pad")
            shape = el.get("shape", "round")
            m, spin, ang = parse_rot(el.get("rot"))
            ang = xf.geo_angle(ang, m)
            if shape == "long":
                w, h = dia * (1 + self.drv("psElongationLong", 100) / 100), dia
                g = pad_shape("long", x, y, w, h, ang)
            elif shape == "offset":
                el_ = self.drv("psElongationOffset", 100) / 100
                w, h = dia * (1 + el_), dia
                ox, oy = math.cos(math.radians(ang)) * dia * el_ / 2, math.sin(math.radians(ang)) * dia * el_ / 2
                g = pad_shape("long", x + ox, y + oy, w, h, ang)
            else:
                g = pad_shape(shape, x, y, dia, dia, ang)
            pnet = self.contact_net.get((elem.get("name"), el.get("name"))) if elem is not None else None
            self.pads.append(dict(x=x, y=y, drill=drill, geom=g, net=pnet, stop=el.get("stop", "yes") != "no",
                                  element=elem.get("name") if elem is not None else None))
            for lay in (1, 16):
                self.copper[lay].append((pnet, g))
        elif t == "smd":
            x, y = xf(fnum(el.get("x")), fnum(el.get("y")))
            dx, dy = fnum(el.get("dx")), fnum(el.get("dy"))
            m, spin, ang = parse_rot(el.get("rot"))
            ang = xf.geo_angle(ang, m)
            rnd = fnum(el.get("roundness")) / 100.0
            g = rounded_rect(x, y, dx, dy, ang, rnd * min(dx, dy) / 2)
            pnet = self.contact_net.get((elem.get("name"), el.get("name"))) if elem is not None else None
            self.smds.append(dict(geom=g, layer=layer, net=pnet, stop=el.get("stop", "yes") != "no"))
            self.copper[layer].append((pnet, g))

    # -- Geometrie -----------------------------------------------------------------------
    def outline(self):
        lines = [ln for ln in self.outline_lines if ln is not None and ln.length > 0]
        if not lines:
            return None
        merged = unary_union([LineString([(round(a, 3), round(b, 3)) for a, b in ln.coords]) for ln in lines])
        faces = list(polygonize(merged))
        if not faces:
            hull = merged.convex_hull
            return hull if hull.geom_type == "Polygon" else None
        shape = None
        for f in faces:
            p = Polygon(f.exterior)
            shape = p if shape is None else shape.symmetric_difference(p)
        if self.milling:
            shape = shape.difference(unary_union(self.milling))
        return shape

    def drills(self):
        res = [(p["x"], p["y"], p["drill"]) for p in self.pads if p["drill"] > 0]
        res += [(v["x"], v["y"], v["drill"]) for v in self.vias]
        res += self.holes
        return res

    def pours(self, layer, board):
        """Polygonfuellungen berechnen (Freistellung zu fremden Netzen, Inseln entfernen)."""
        result = []
        iso_default = max(self.drv("mdWireWire", 0.2), self.drv("mdPolygon", 0) if "mdPolygon" in self.dr else 0)
        dim_clear = self.drv("mdCopperDimension", 0.4)
        polys = [(n, p) for n, p in self.polys if int(p.get("layer")) == layer]
        polys.sort(key=lambda np_: int(np_[1].get("rank", 1)))
        for net, p in polys:
            w = fnum(p.get("width"), 0.2)
            iso = max(fnum(p.get("isolate")), iso_default)
            area = Polygon(poly_vertices(p, Xf()))
            if not area.is_valid:
                area = area.buffer(0)
            area = area.buffer(w / 2)
            if board is not None:
                area = area.intersection(board.buffer(-dim_clear))
            obst = [g.buffer(iso) for n, g in self.copper[layer] if n != net]
            obst += [g.buffer(iso) for n, g in result if n != net]
            obst += [Point(x, y).buffer(d / 2 + iso, 24) for x, y, d in self.holes]
            if obst:
                area = area.difference(unary_union(obst))
            area = area.buffer(-w / 2).buffer(w / 2)
            if p.get("orphans", "no") != "yes":
                same = [g for n, g in self.copper[layer] if n == net]
                same_u = unary_union(same) if same else None
                parts = [area] if area.geom_type == "Polygon" else list(getattr(area, "geoms", []))
                keep = [q for q in parts if same_u is not None and q.intersects(same_u)]
                area = unary_union(keep) if keep else Polygon()
            if p.get("pour", "solid") == "hatch":
                sp = fnum(p.get("spacing"), 1.27)
                minx, miny, maxx, maxy = area.bounds if not area.is_empty else (0, 0, 0, 0)
                hl = []
                x = minx
                while x <= maxx:
                    hl.append(LineString([(x, miny), (x, maxy)]).buffer(w / 2, cap_style=2))
                    x += sp
                y = miny
                while y <= maxy:
                    hl.append(LineString([(minx, y), (maxx, y)]).buffer(w / 2, cap_style=2))
                    y += sp
                outline = area.boundary.buffer(w / 2)
                area = area.intersection(unary_union(hl)).union(outline.intersection(area))
            result.append((net, area))
        return result

    def view_bbox(self, board, margin=3.0, side=None):
        cu_layers = {"top": (1,), "bottom": (16,)}.get(side, (1, 16))
        draw_layers = {"top": (21, 25), "bottom": (22, 26)}.get(side, (20, 21, 22, 25, 26, 27, 28, 51, 52))
        geoms = []
        if board is not None:
            geoms.append(board)
        for lay in cu_layers:
            geoms += [g for _, g in self.copper[lay]]
        geoms += [p["geom"] for p in self.pads]
        for lay, gs in self.L.items():
            if lay in draw_layers:
                geoms += gs
        b = unary_union(geoms).bounds if geoms else None
        if b is None or any(math.isnan(v) for v in b):
            return None
        tx = [t for t in self.texts if t["layer"] in draw_layers]
        xs = [b[0], b[2]] + [t["x"] for t in tx]
        ys = [b[1], b[3]] + [t["y"] for t in tx]
        return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin

    # -- Darstellung ---------------------------------------------------------------------
    def render_real(self, side, board, pours):
        C = BRD_REAL
        top = side == "top"
        cu = 1 if top else 16
        silk_layers = (21, 25) if top else (22, 26)
        bb = self.view_bbox(board, margin=4, side=side)
        if bb is None:
            return None
        s = Svg(*bb, mirror_x=not top, bg=C["bg"])
        on_board = board if board is not None else None
        if board is not None:
            shadow = affinity.translate(board, 0.6, -0.8)
            s.geom(shadow, C["shadow"], extra=' opacity="0.8"')
            s.geom(board, C["mask"], C["mask_edge"], 0.3)
        # Kupfer unter Lack
        cu_geoms = [g for _, g in self.copper[cu]] + [g for _, g in pours.get(cu, [])]
        cu_u = unary_union(cu_geoms) if cu_geoms else None
        if cu_u is not None and on_board is not None:
            s.geom(cu_u.intersection(on_board), C["copper_mask"])
            off = cu_u.difference(on_board)
            s.geom(off, C["copper_mask"], extra=' opacity="0.55"')
        elif cu_u is not None:
            s.geom(cu_u, C["copper_mask"])
        # Bestueckungsdruck
        silk = unary_union(self.L.get(silk_layers[0], []) + self.L.get(silk_layers[1], []))
        s.geom(silk, C["silk"])
        for t in self.texts:
            if t["layer"] in silk_layers:
                s.text(t["x"], t["y"], t["text"], t["size"], C["silk"], t["angle"], t["ha"], t["va"],
                       mirror_glyph=t["mirror"], weight="bold", family=MONO)
        # offene Kupferflaechen (Loetstopp-Oeffnungen)
        exp = [p["geom"] for p in self.pads if p["stop"]]
        exp += [d["geom"] for d in self.smds if d["layer"] == cu and d["stop"]]
        exp += [v["geom"] for v in self.vias if not v["tented"]]
        stop_layer = 29 if top else 30
        exp += self.L.get(stop_layer, [])
        if exp:
            eu = unary_union(exp)
            if cu_u is not None:
                eu = eu.intersection(cu_u.buffer(0.001))
            s.geom(eu, C["exposed"], C["exposed_edge"], 0.06)
        # Bohrungen
        for x, y, d in self.drills():
            s.circle(x, y, d / 2, fill=C["hole"], stroke=C["hole_ring"], w=0.05)
        return s

    def render_tech(self, board, pours):
        C = BRD_TECH
        bb = self.view_bbox(board, margin=4)
        if bb is None:
            return None
        s = Svg(*bb, bg=C["bg"])
        if board is not None:
            s.geom(board, "#1b2631", C[20], 0.25)
        for lay, op in ((16, 0.55), (1, 0.7)):
            gs = [g for n, g in self.copper[lay]] + [g for _, g in pours.get(lay, [])]
            if gs:
                s.geom(unary_union(gs), C[lay], extra=f' fill-opacity="{op}"')
        for lay in (52, 51, 22, 21, 28, 27, 26, 25):
            g = unary_union(self.L.get(lay, [])) if self.L.get(lay) else None
            if g is not None:
                s.geom(g, C[lay])
        pg = [p["geom"] for p in self.pads] + [v["geom"] for v in self.vias]
        if pg:
            s.geom(unary_union(pg), C["pads"])
        for x, y, d in self.drills():
            s.circle(x, y, d / 2, fill=C["hole"])
        for t in self.texts:
            if t["layer"] in (21, 22, 25, 26, 27, 28):
                s.text(t["x"], t["y"], t["text"], t["size"], C.get(t["layer"], "#ccc"), t["angle"], t["ha"],
                       t["va"], mirror_glyph=t["mirror"], family=MONO)
        for ln in self.airwires:
            (x1, y1), (x2, y2) = ln.coords[0], ln.coords[-1]
            s.line(x1, y1, x2, y2, C[19], 0.12)
        return s


class _Attr:
    def __init__(self, d):
        self.d = d

    def get(self, k, default=None):
        return self.d.get(k, default)


MIRROR_LAYER = {1: 16, 16: 1, 21: 22, 22: 21, 23: 24, 24: 23, 25: 26, 26: 25, 27: 28, 28: 27, 29: 30, 30: 29,
                31: 32, 32: 31, 33: 34, 34: 33, 35: 36, 36: 35, 37: 38, 38: 37, 39: 40, 40: 39, 41: 42, 42: 41,
                51: 52, 52: 51}


def wire_line(el, xf=None):
    xf = xf or Xf()
    a = xf(fnum(el.get("x1")), fnum(el.get("y1")))
    b = xf(fnum(el.get("x2")), fnum(el.get("y2")))
    curve = fnum(el.get("curve"))
    if curve:
        if xf.total_mirror:
            curve = -curve
        return LineString(arc_points(a[0], a[1], b[0], b[1], curve))
    if a == b:
        return LineString([a, (a[0] + 1e-6, a[1])])
    return LineString([a, b])


def wire_geom(el, xf):
    w = fnum(el.get("width"))
    ln = wire_line(el, xf)
    cap = 2 if el.get("cap") == "flat" else 1
    return ln.buffer(max(w, 0.05) / 2, cap_style=cap, quad_segs=8)


def rounded_rect(x, y, dx, dy, ang, r):
    r = min(r, dx / 2, dy / 2)
    if r > 0.001:
        g = box(-dx / 2 + r, -dy / 2 + r, dx / 2 - r, dy / 2 - r).buffer(r, quad_segs=8)
    else:
        g = box(-dx / 2, -dy / 2, dx / 2, dy / 2)
    g = affinity.rotate(g, ang, origin=(0, 0))
    return affinity.translate(g, x, y)


def pad_shape(shape, x, y, w, h, ang):
    if shape == "square":
        g = box(-w / 2, -h / 2, w / 2, h / 2)
    elif shape == "octagon":
        r = w / 2 / math.cos(math.radians(22.5))
        g = Polygon([(r * math.cos(math.radians(22.5 + 45 * i)), r * math.sin(math.radians(22.5 + 45 * i)))
                     for i in range(8)])
    elif shape == "long":
        rr = h / 2
        g = LineString([(-w / 2 + rr, 0), (w / 2 - rr, 0)]).buffer(rr, quad_segs=12)
    else:
        g = Point(0, 0).buffer(w / 2, quad_segs=12)
    g = affinity.rotate(g, ang, origin=(0, 0))
    return affinity.translate(g, x, y)


# --------------------------------------------------------------------------------------
# BOM & Prüfungen
# --------------------------------------------------------------------------------------


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def build_bom(sch):
    groups = collections.OrderedDict()
    for name, p in sch.parts.items():
        pkg = sch.package_name(p)
        if not pkg:
            continue  # Versorgungssymbole, Rahmen
        val = sch.value(p)
        key = (val, pkg, p.get("library"), p.get("deviceset"))
        groups.setdefault(key, []).append(name)
    rows = []
    for (val, pkg, lib, ds), names in groups.items():
        names.sort(key=natural_key)
        rows.append(dict(refs=names, value=val, package=pkg, library=lib, deviceset=ds, qty=len(names)))
    rows.sort(key=lambda r: natural_key(r["refs"][0]))
    return rows


def run_checks(sch, brd):
    """Einfache automatische Prüfungen. Liefert Liste (level, text)."""
    res = []
    if sch is not None:
        nets = collections.defaultdict(list)
        for k, n in sch.pin_net.items():
            nets[n].append(k)
        for n, refs in sorted(nets.items()):
            real = [r for r in refs if sch.package_name(sch.parts[r[0]])]
            if len(refs) == 1 and real:
                res.append(("Fehler", f"Netz `{n}` hat nur einen Anschluss ({refs[0][0]}.{refs[0][2]})"))
        placed = set()
        for sh in sch.sheets:
            for i in sh.findall("instances/instance"):
                placed.add((i.get("part"), i.get("gate")))
        for name, p in sch.parts.items():
            ds = sch.deviceset(p)
            if ds is None:
                continue
            for g in ds.iter("gate"):
                if (name, g.get("name")) in placed:
                    continue
                sym = sch.symbols.get((lib_key(p), g.get("symbol")))
                pins = [pn for pn in (sym.findall("pin") if sym is not None else [])]
                pwr = [pn.get("name") for pn in pins if pn.get("direction") in ("pwr", "sup")]
                if pwr:
                    hidden = [pn for pn in pwr if pn not in nets]
                    lvl = "Fehler" if hidden else "Hinweis"
                    res.append((lvl, f"{name}: Versorgungs-Gate `{g.get('name')}` nicht platziert – Pins "
                                     f"{', '.join(pwr)} hängen implizit an gleichnamigen Netzen"
                                     + (f" (Netz {', '.join(hidden)} existiert sonst nicht!)" if hidden else "")))
                elif pins:
                    ins = [pn.get("name") for pn in pins if pn.get("direction") in ("in", "io", None)]
                    res.append(("Warnung", f"{name}: Gate `{g.get('name')}` nicht platziert"
                                           + (f" – Eingänge {', '.join(ins)} offen" if ins else "")))
    if brd is not None:
        board = brd.outline()
        if board is None:
            res.append(("Warnung", "Keine Platinenkontur (Layer 20) gefunden"))
        else:
            outside = [n for n, x, y in brd.elem_centers if not board.buffer(0.01).contains(Point(x, y))]
            if outside:
                res.append(("Warnung", f"{len(outside)} von {len(brd.elem_centers)} Bauteilen liegen außerhalb "
                                       f"der Platinenkontur: {', '.join(sorted(outside, key=natural_key))}"))
        unrouted = collections.Counter()
        for s in brd.signals:
            n = len([w for w in s.findall("wire") if w.get("layer") == "19"])
            if n:
                unrouted[s.get("name")] = n
        if unrouted:
            res.append(("Warnung", f"{sum(unrouted.values())} ungeroutete Verbindungen (Luftlinien) in "
                                   f"{len(unrouted)} Signalen"))
        for s in brd.signals:
            if len(s.findall("contactref")) == 1 and not s.findall("wire"):
                c = s.find("contactref")
                res.append(("Fehler", f"Board-Signal `{s.get('name')}` hat nur einen Anschluss "
                                      f"({c.get('element')}.{c.get('pad')})"))
    if sch is not None and brd is not None:
        sch_parts = {n for n, p in sch.parts.items() if sch.package_name(p)}
        brd_parts = {e.get("name") for e in brd.elements}
        if sch_parts - brd_parts:
            res.append(("Fehler", f"Im Board fehlen: {', '.join(sorted(sch_parts - brd_parts, key=natural_key))}"))
        if brd_parts - sch_parts:
            res.append(("Fehler", f"Nur im Board: {', '.join(sorted(brd_parts - sch_parts, key=natural_key))}"))
    return res


# --------------------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------------------

PAGE_STYLE = {"ink": "#1b2631", "muted": "#5d6d7e", "accent": "#1e7d3a", "line": "#d5d8dc", "band": "#f4f6f6"}


def page_svg(body, w=A4[0], h=A4[1]):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>{body}</svg>')


def embed(svg_text, x, y, w, h):
    """Ein SVG-Dokument in eine Seite einbetten (eingepasst, zentriert)."""
    m = re.search(r'viewBox="([-0-9. ]+)"', svg_text)
    vb = [float(v) for v in m.group(1).split()]
    inner = svg_text[svg_text.index(">", svg_text.index("<svg")) + 1: svg_text.rindex("</svg>")]
    sc = min(w / vb[2], h / vb[3])
    dw, dh = vb[2] * sc, vb[3] * sc
    ox, oy = x + (w - dw) / 2, y + (h - dh) / 2
    return (f'<svg x="{ox:.3f}" y="{oy:.3f}" width="{dw:.3f}" height="{dh:.3f}" '
            f'viewBox="{vb[0]} {vb[1]} {vb[2]} {vb[3]}">{inner}</svg>'), sc


def header_footer(title, subtitle, meta, page_label):
    S = PAGE_STYLE
    w, h = A4
    return (f'<rect x="0" y="0" width="{w}" height="16" fill="{S["band"]}"/>'
            f'<rect x="0" y="16" width="{w}" height="0.6" fill="{S["accent"]}"/>'
            f'<text x="12" y="10.5" font-family="{FONT}" font-size="6" font-weight="bold" fill="{S["ink"]}">{esc(title)}</text>'
            f'<text x="{w - 12}" y="10.5" font-family="{FONT}" font-size="4" fill="{S["muted"]}" text-anchor="end">{esc(subtitle)}</text>'
            f'<line x1="12" y1="{h - 10}" x2="{w - 12}" y2="{h - 10}" stroke="{S["line"]}" stroke-width="0.3"/>'
            f'<text x="12" y="{h - 5}" font-family="{FONT}" font-size="3" fill="{S["muted"]}">{esc(meta)}</text>'
            f'<text x="{w - 12}" y="{h - 5}" font-family="{FONT}" font-size="3" fill="{S["muted"]}" text-anchor="end">{esc(page_label)}</text>')


def svg_to_pdf_bytes(svg_text):
    return cairosvg.svg2pdf(bytestring=svg_text.encode("utf-8"))


def write_pdf(pages, out_path, title=None):
    """pages: Liste (svg_text, bookmark_title_or_None, level)."""
    from pypdf import PdfWriter, PdfReader
    writer = PdfWriter()
    parents = {}
    for svg_text, bm, level in pages:
        reader = PdfReader(io.BytesIO(svg_to_pdf_bytes(svg_text)))
        idx = len(writer.pages)
        for pg in reader.pages:
            writer.add_page(pg)
        if bm:
            parent = parents.get(level - 1) if level > 0 else None
            parents[level] = writer.add_outline_item(bm, idx, parent=parent)
    if title:
        writer.add_metadata({"/Title": title, "/Creator": "eagle_render.py"})
    writer.page_mode = "/UseOutlines"
    with open(out_path, "wb") as f:
        writer.write(f)


def fit_page(svg_text, title, subtitle, meta, label, note=None):
    w, h = A4
    body, sc = embed(svg_text, 12, 22, w - 24, h - 22 - 16)
    scale = f"Maßstab ca. {sc:.2f}:1" if sc >= 1 else f"Maßstab ca. 1:{1 / sc:.2f}"
    extra = (f'<text x="12" y="{h - 12.5}" font-family="{FONT}" font-size="3" fill="{PAGE_STYLE["muted"]}">'
             f'{esc(scale + ("  ·  " + note if note else ""))}</text>')
    return page_svg(header_footer(title, subtitle, meta, label) + body + extra)


def schematic_pdf_page(svg_text):
    w, h = A4
    body, _ = embed(svg_text, 4, 4, w - 8, h - 8)
    return page_svg(body)


def table_pages(title, subtitle, meta, header, rows, widths, label_fmt, start_no):
    """Einfacher Tabellensatz ueber mehrere Seiten."""
    S = PAGE_STYLE
    w, h = A4
    x0, y0 = 12, 26
    lh = 4.4
    pages = []
    i = 0
    first = True
    while i < len(rows) or first:
        first = False
        out = []
        y = y0
        xs = [x0]
        for cw in widths:
            xs.append(xs[-1] + cw)
        out.append(f'<rect x="{x0}" y="{y - 3.6}" width="{xs[-1] - x0}" height="{lh + 0.6}" fill="{S["accent"]}"/>')
        for k, head in enumerate(header):
            out.append(f'<text x="{xs[k] + 1.5}" y="{y}" font-family="{FONT}" font-size="2.9" font-weight="bold" '
                       f'fill="#ffffff">{esc(head)}</text>')
        y += lh + 1.2
        n_on_page = 0
        while i < len(rows):
            r = rows[i]
            cells = [wrap_cell(str(c), widths[k]) for k, c in enumerate(r)]
            nl = max(len(c) for c in cells)
            if y + nl * 3.6 > h - 18 and n_on_page:
                break
            if i % 2 == 0:
                out.append(f'<rect x="{x0}" y="{y - 3.3}" width="{xs[-1] - x0}" height="{nl * 3.6 + 1.0}" fill="{S["band"]}"/>')
            for k, lines in enumerate(cells):
                for li, ln in enumerate(lines):
                    out.append(f'<text x="{xs[k] + 1.5}" y="{y + li * 3.6:.2f}" font-family="{FONT}" font-size="2.8" '
                               f'fill="{S["ink"]}">{esc(ln)}</text>')
            y += nl * 3.6 + 1.2
            i += 1
            n_on_page += 1
        pages.append(page_svg(header_footer(title, subtitle, meta, label_fmt(start_no + len(pages))) + "".join(out)))
        if not rows:
            break
    return pages


def wrap_cell(text, width_mm, size=2.8):
    maxc = max(4, int(width_mm / (size * 0.56)))
    out = []
    for para in text.split("\n"):
        words = para.split(" ")
        cur = ""
        for wd in words:
            while len(wd) > maxc:
                if cur:
                    out.append(cur)
                    cur = ""
                out.append(wd[:maxc])
                wd = wd[maxc:]
            if len(cur) + len(wd) + (1 if cur else 0) <= maxc:
                cur = (cur + " " + wd) if cur else wd
            else:
                out.append(cur)
                cur = wd
        out.append(cur)
    return out or [""]


def title_page(proj, sch, brd_top_svg, meta, contents, commit, repo):
    S = PAGE_STYLE
    w, h = A4
    g = sch.globals if sch else {}
    pname = g.get("PROJEKT") or proj
    rows = [("Projekt", pname), ("Datei", proj), ("Organisation", g.get("ORGANISATION", "")),
            ("Ersteller", g.get("ERSTELLER", "")), ("Version", g.get("VERSION", "")),
            ("Stand", meta), ("Commit", commit or "-"), ("Repository", repo or "-")]
    out = [f'<rect x="0" y="0" width="{w}" height="{h}" fill="#ffffff"/>',
           f'<rect x="0" y="0" width="10" height="{h}" fill="{S["accent"]}"/>',
           f'<text x="24" y="40" font-family="{FONT}" font-size="5" fill="{S["muted"]}">Hardware-Dokumentation</text>',
           f'<text x="24" y="56" font-family="{FONT}" font-size="14" font-weight="bold" fill="{S["ink"]}">{esc(pname)}</text>',
           f'<text x="24" y="66" font-family="{FONT}" font-size="6" fill="{S["ink"]}">{esc(proj)}</text>']
    y = 84
    for k, v in rows:
        if not v:
            continue
        out.append(f'<text x="24" y="{y}" font-family="{FONT}" font-size="3.4" fill="{S["muted"]}">{esc(k)}</text>')
        out.append(f'<text x="58" y="{y}" font-family="{FONT}" font-size="3.4" fill="{S["ink"]}">{esc(v)}</text>')
        y += 6.5
    y += 6
    out.append(f'<text x="24" y="{y}" font-family="{FONT}" font-size="4" font-weight="bold" fill="{S["ink"]}">Inhalt</text>')
    y += 7
    for c in contents:
        out.append(f'<text x="24" y="{y}" font-family="{FONT}" font-size="3.4" fill="{S["ink"]}">{esc(c)}</text>')
        y += 5.5
    if brd_top_svg:
        body, _ = embed(brd_top_svg, 150, 72, 130, 108)  # unterhalb des Titels
        out.append(body)
    return page_svg("".join(out))


# --------------------------------------------------------------------------------------
# Projekt-Verarbeitung
# --------------------------------------------------------------------------------------


def save_svg_png(svg_text, base, dpi):
    with open(base + ".svg", "w", encoding="utf-8") as f:
        f.write(svg_text)
    cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), write_to=base + ".png", dpi=dpi)


def process_project(proj, files, out, dpi, commit, repo):
    rd = os.path.join(out, "renders")
    pd = os.path.join(out, "pdfs")
    bd = os.path.join(out, "bom")
    cd = os.path.join(out, "checks")
    for d in (rd, pd, bd, cd):
        os.makedirs(d, exist_ok=True)
    info = dict(name=proj, sheets=[], board_views=[], pdfs={}, bom=None, checks=[], errors=[])
    sch = brd = None
    if "sch" in files:
        try:
            sch = Schematic(files["sch"])
        except Exception as e:
            info["errors"].append(f"Schaltplan nicht lesbar: {e}")
    if "brd" in files:
        try:
            brd = Board(files["brd"])
        except Exception as e:
            info["errors"].append(f"Board nicht lesbar: {e}")
    stamp_src = files.get("sch") or files.get("brd")
    stamp = git_date(stamp_src).strftime("%d.%m.%Y %H:%M") if stamp_src else ""
    meta = f"{proj}  ·  Stand {stamp}" + (f"  ·  {commit[:8]}" if commit else "")

    sheet_svgs = []
    if sch is not None:
        pages = sch.pages()
        for i, (si, fr) in enumerate(pages, 1):
            try:
                svg = sch.render_page(si, fr, i, len(pages))
            except Exception as e:
                import traceback
                traceback.print_exc()
                info["errors"].append(f"Schaltplanseite {i}: {e}")
                continue
            if not svg:
                continue
            base = os.path.join(rd, f"{proj}-sheet{i}")
            save_svg_png(svg, base, dpi)
            sheet_svgs.append(svg)
            info["sheets"].append(f"{proj}-sheet{i}")
            print(f"  {base}.svg/.png")
        if sheet_svgs:
            p = os.path.join(pd, f"{proj}-schematic.pdf")
            write_pdf([(schematic_pdf_page(s), f"Blatt {i}", 0) for i, s in enumerate(sheet_svgs, 1)], p,
                      title=f"{proj} – Schaltplan")
            info["pdfs"]["schematic"] = f"{proj}-schematic.pdf"
            print(f"  {p}")

    board_svgs = []
    if brd is not None:
        try:
            outline = brd.outline()
            pours = {lay: brd.pours(lay, outline) for lay in (1, 16)}
            for view, title in (("top", "Oberseite"), ("bottom", "Unterseite (von unten gesehen)"),
                                ("layout", "Layout (alle Lagen, Luftlinien)")):
                s = brd.render_tech(outline, pours) if view == "layout" else brd.render_real(view, outline, pours)
                if s is None:
                    continue
                svg = s.render(title=f"{proj} {title}")
                base = os.path.join(rd, f"{proj}-{view}")
                save_svg_png(svg, base, dpi * 2)
                board_svgs.append((view, title, svg))
                info["board_views"].append((view, f"{proj}-{view}", title))
                print(f"  {base}.svg/.png")
            if board_svgs:
                p = os.path.join(pd, f"{proj}-board.pdf")
                pages = [(fit_page(svg, f"{proj} – Board", title, meta, f"{i}/{len(board_svgs)}"), title, 0)
                         for i, (_, title, svg) in enumerate(board_svgs, 1)]
                write_pdf(pages, p, title=f"{proj} – Board")
                info["pdfs"]["board"] = f"{proj}-board.pdf"
                print(f"  {p}")
        except Exception as e:
            import traceback
            traceback.print_exc()
            info["errors"].append(f"Board-Rendering: {e}")

    bom = build_bom(sch) if sch is not None else []
    if bom:
        p = os.path.join(bd, f"{proj}-bom.csv")
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            wr = csv.writer(f, delimiter=";")
            wr.writerow(["Pos", "Menge", "Bauteile", "Wert", "Gehäuse", "Bibliothek", "Device"])
            for i, r in enumerate(bom, 1):
                wr.writerow([i, r["qty"], ", ".join(r["refs"]), r["value"], r["package"], r["library"], r["deviceset"]])
        info["bom"] = f"{proj}-bom.csv"
        info["bom_rows"] = bom

    checks = run_checks(sch, brd)
    info["checks"] = checks
    with open(os.path.join(cd, f"{proj}-checks.md"), "w", encoding="utf-8") as f:
        f.write(f"# Automatische Prüfung – {proj}\n\n")
        f.write("Automatisch erzeugt; ersetzt kein ERC/DRC in EAGLE.\n\n")
        if not checks:
            f.write("Keine Auffälligkeiten gefunden.\n")
        for lvl, txt in checks:
            f.write(f"- **{lvl}:** {txt}\n")

    # Gesamtdokumentation
    try:
        doc = []
        contents = []
        if sheet_svgs:
            contents.append(f"Schaltplan ({len(sheet_svgs)} Seite{'n' if len(sheet_svgs) > 1 else ''})")
        if board_svgs:
            contents.append(f"Board ({', '.join(t.split(' (')[0] for _, t, _ in board_svgs)})")
        if bom:
            contents.append(f"Stückliste ({sum(r['qty'] for r in bom)} Bauteile, {len(bom)} Positionen)")
        contents.append("Automatische Prüfung")
        top_svg = next((svg for v, _, svg in board_svgs if v == "top"), None)
        doc.append((title_page(proj, sch, top_svg, stamp, contents, commit, repo), "Deckblatt", 0))
        for i, s in enumerate(sheet_svgs, 1):
            doc.append((schematic_pdf_page(s), f"Schaltplan Blatt {i}", 0))
        for _, title, svg in board_svgs:
            doc.append((fit_page(svg, f"{proj} – Board", title, meta, ""), f"Board – {title}", 0))
        if bom:
            rows = [(i, r["qty"], ", ".join(r["refs"]), r["value"], r["package"]) for i, r in enumerate(bom, 1)]
            tp = table_pages(f"{proj} – Stückliste", f"{sum(r['qty'] for r in bom)} Bauteile", meta,
                             ["Pos", "Menge", "Bauteile", "Wert", "Gehäuse"], rows, [12, 16, 120, 70, 55],
                             lambda n: "", 0)
            for k, pg in enumerate(tp):
                doc.append((pg, "Stückliste" if k == 0 else None, 0))
        rows = [(lvl, txt.replace("`", "")) for lvl, txt in checks] or [("OK", "Keine Auffälligkeiten gefunden")]
        tp = table_pages(f"{proj} – Automatische Prüfung", "ersetzt kein ERC/DRC", meta, ["Stufe", "Befund"], rows,
                         [24, 249], lambda n: "", 0)
        for k, pg in enumerate(tp):
            doc.append((pg, "Automatische Prüfung" if k == 0 else None, 0))
        p = os.path.join(pd, f"{proj}-doku.pdf")
        write_pdf(doc, p, title=f"{proj} – Dokumentation")
        info["pdfs"]["doku"] = f"{proj}-doku.pdf"
        print(f"  {p}")
    except Exception as e:
        import traceback
        traceback.print_exc()
        info["errors"].append(f"Gesamt-PDF: {e}")
    return info


# --------------------------------------------------------------------------------------
# Uebersichtsseite
# --------------------------------------------------------------------------------------

INDEX_CSS = """
:root{--bg:#0f1419;--card:#171d24;--ink:#e6edf3;--muted:#8b98a5;--accent:#3fb950;--line:#2a333d;--err:#f85149;--warn:#d29922}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{padding:32px 24px 8px;max-width:1200px;margin:auto}h1{margin:0 0 4px;font-size:28px}header p{margin:0;color:var(--muted)}
main{max-width:1200px;margin:auto;padding:16px 24px 48px}section{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin:20px 0}
h2{margin:0 0 12px;font-size:22px}h3{margin:20px 0 8px;font-size:16px;color:var(--muted);font-weight:600}
.btns{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 4px}.btns a{background:#21262d;border:1px solid var(--line);color:var(--ink);text-decoration:none;padding:6px 12px;border-radius:8px;font-size:14px}
.btns a.primary{background:#238636;border-color:#2ea043}.btns a:hover{border-color:var(--accent)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;align-items:start}
figure{margin:0;background:#0b0f13;border:1px solid var(--line);border-radius:10px;overflow:hidden}figure img{width:100%;display:block;background:#fff}
figure.dark img{background:#1c2128}figcaption{padding:6px 10px;color:var(--muted);font-size:13px}
ul.checks{margin:0;padding-left:18px}ul.checks li{margin:3px 0}.Fehler{color:var(--err)}.Warnung{color:var(--warn)}.Hinweis{color:var(--muted)}
footer{color:var(--muted);text-align:center;padding:24px;font-size:13px}
"""


def write_index(out, infos, commit, repo):
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
    parts = [f"<!doctype html><html lang='de'><head><meta charset='utf-8'><meta name='viewport' "
             f"content='width=device-width,initial-scale=1'><title>{esc(repo or 'EAGLE')} – Hardware-Doku</title>"
             f"<style>{INDEX_CSS}</style></head><body><header><h1>{esc((repo or '').split('/')[-1] or 'EAGLE')} "
             f"– Hardware-Dokumentation</h1><p>Automatisch erzeugt aus den EAGLE-Dateien · {now}"
             + (f" · Commit <code>{esc(commit[:8])}</code>" if commit else "") + "</p></header><main>"]
    md = [f"# {(repo or '').split('/')[-1] or 'EAGLE'} – Hardware-Dokumentation\n",
          f"Automatisch erzeugt · {now}" + (f" · Commit `{commit[:8]}`" if commit else "") + "\n"]
    for info in infos:
        p = info["name"]
        btn = []
        if info["pdfs"].get("doku"):
            btn.append(f"<a class='primary' href='pdfs/{info['pdfs']['doku']}'>Gesamt-Doku (PDF)</a>")
        if info.get("ibom"):
            btn.append(f"<a class='primary' href='iBOM/{info['ibom']}'>Interaktive BOM</a>")
        if info["pdfs"].get("schematic"):
            btn.append(f"<a href='pdfs/{info['pdfs']['schematic']}'>Schaltplan (PDF)</a>")
        if info["pdfs"].get("board"):
            btn.append(f"<a href='pdfs/{info['pdfs']['board']}'>Board (PDF)</a>")
        if info.get("bom"):
            btn.append(f"<a href='bom/{info['bom']}'>Stückliste (CSV)</a>")
        btn.append(f"<a href='checks/{p}-checks.md'>Prüfbericht</a>")
        parts.append(f"<section id='{esc(p)}'><h2>{esc(p)}</h2><div class='btns'>{''.join(btn)}</div>")
        md.append(f"\n## {p}\n")
        md.append(" · ".join(f"[{t}]({u})" for t, u in [
            ("Gesamt-Doku (PDF)", f"pdfs/{info['pdfs'].get('doku')}" if info["pdfs"].get("doku") else None),
            ("Interaktive BOM", f"iBOM/{info['ibom']}" if info.get("ibom") else None),
            ("Schaltplan (PDF)", f"pdfs/{info['pdfs'].get('schematic')}" if info["pdfs"].get("schematic") else None),
            ("Board (PDF)", f"pdfs/{info['pdfs'].get('board')}" if info["pdfs"].get("board") else None),
            ("Stückliste (CSV)", f"bom/{info['bom']}" if info.get("bom") else None)] if u) + "\n")
        if info["board_views"]:
            parts.append("<h3>Board</h3><div class='grid'>")
            for view, base, title in info["board_views"]:
                parts.append(f"<figure class='dark'><a href='renders/{base}.svg'><img loading='lazy' src='renders/{base}.png' "
                             f"alt='{esc(title)}'></a><figcaption>{esc(title)}</figcaption></figure>")
                md.append(f"\n![{title}](renders/{base}.png)\n")
            parts.append("</div>")
        if info["sheets"]:
            parts.append("<h3>Schaltplan</h3><div class='grid'>")
            for i, base in enumerate(info["sheets"], 1):
                parts.append(f"<figure><a href='renders/{base}.svg'><img loading='lazy' src='renders/{base}.png' "
                             f"alt='Blatt {i}'></a><figcaption>Blatt {i}</figcaption></figure>")
                md.append(f"\n![Blatt {i}](renders/{base}.png)\n")
            parts.append("</div>")
        parts.append("<h3>Automatische Prüfung</h3><ul class='checks'>")
        for lvl, txt in info["checks"] or [("Hinweis", "Keine Auffälligkeiten gefunden")]:
            t = esc(txt)
            t = re.sub(r"`([^`]*)`", r"<code>\1</code>", t)
            parts.append(f"<li><span class='{lvl}'>{lvl}:</span> {t}</li>")
        for e in info["errors"]:
            parts.append(f"<li><span class='Fehler'>Renderfehler:</span> {esc(e)}</li>")
        parts.append("</ul></section>")
    parts.append("</main><footer>Erzeugt mit scripts/eagle_render.py und "
                 "<a href='https://github.com/openscopeproject/InteractiveHtmlBom' style='color:inherit'>"
                 "InteractiveHtmlBom</a></footer></body></html>")
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write("".join(parts))
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    with open(os.path.join(out, ".nojekyll"), "w") as f:
        f.write("")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--out", default="docs-out", help="Ausgabeverzeichnis")
    ap.add_argument("--png-dpi", type=int, default=150)
    ap.add_argument("--commit", default=os.environ.get("GITHUB_SHA", ""))
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"),
                    help="Markdown-Zusammenfassung anhaengen (GitHub Step Summary)")
    args = ap.parse_args()
    if cairosvg is None or LineString is None:
        print("Fehlende Abhaengigkeiten: pip install -r scripts/requirements.txt", file=sys.stderr)
        return 2
    os.makedirs(args.out, exist_ok=True)
    projects = collections.OrderedDict()
    status = 0
    for path in sorted(args.files, key=natural_key):
        with open(path, "rb") as f:
            head = f.read(64)
        if b"<?xml" not in head:
            print(f"::warning file={path}::Kein EAGLE-6+-XML (Binärformat wird nicht unterstützt) – übersprungen")
            status = 1
            continue
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        proj = os.path.splitext(os.path.basename(path))[0]
        projects.setdefault(proj, {})[ext] = path
    infos = []
    for proj, files in projects.items():
        print(f"== {proj}")
        info = process_project(proj, files, args.out, args.png_dpi, args.commit, args.repo)
        ib = os.path.join(args.out, "iBOM", f"{proj}_ibom.html")
        if os.path.exists(ib):
            info["ibom"] = f"{proj}_ibom.html"
        for lvl, txt in info["checks"]:
            kind = {"Fehler": "error", "Warnung": "warning"}.get(lvl, "notice")
            f = files.get("sch") or files.get("brd")
            print(f"::{kind} file={f},title={proj}::{txt.replace('`', '')}")
        for e in info["errors"]:
            print(f"::error title={proj}::{e}")
            status = 1
        infos.append(info)
    write_index(args.out, infos, args.commit, args.repo)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write("## EAGLE-Doku\n\n| Projekt | Seiten | Board-Ansichten | Bauteile | Fehler | Warnungen |\n|---|---|---|---|---|---|\n")
            for i in infos:
                c = collections.Counter(l for l, _ in i["checks"])
                f.write(f"| {i['name']} | {len(i['sheets'])} | {len(i['board_views'])} | "
                        f"{sum(r['qty'] for r in i.get('bom_rows', []))} | {c.get('Fehler', 0)} | {c.get('Warnung', 0)} |\n")
            f.write("\n")
            for i in infos:
                if i["checks"]:
                    f.write(f"<details><summary>{i['name']}: Prüfbericht</summary>\n\n")
                    for lvl, txt in i["checks"]:
                        f.write(f"- **{lvl}:** {txt}\n")
                    f.write("\n</details>\n\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
