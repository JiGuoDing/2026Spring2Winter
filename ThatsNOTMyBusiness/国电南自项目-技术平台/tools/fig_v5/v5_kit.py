# -*- coding: utf-8 -*-
"""Shared drawing kit for the v5 unified figure suite (formal production deliverable scripts).

Strictly follows 《五图统一修改计划书（含全文图风格统一规范 v5）》 Section 3:
- Canvas width: 2400 px, 300 DPI.
- Font: Microsoft YaHei (msyh.ttc / msyhbd.ttc).
- Four font sizes only: 40 (title bar), 38 (score / tenant_id), 30 (titles & body), 28 (labels / notes / legend / goals).
- Zero dark solid fills outside the 84 px top title bar; zero left accent bars, dividers, bullets, gradients, shadows.
- 14 component primitives, 4 swallow-tail arrow styles (3 px shaft).
- Every box, text and connector is logged to JSON for pixel-level verification.
"""
import json
import math
from PIL import Image, ImageDraw, ImageFont

# ---------- v5 Palette (Section 3.3) ----------
NAVY, INK, TEXT, SUB, MUTE = "#0F294A", "#1E293B", "#334155", "#475569", "#64748B"
B300, B200, B100 = "#94A3B8", "#E2E8F0", "#CBD5E1"
S100, S50, WHITE = "#F1F5F9", "#F8FAFC", "#FFFFFF"
TEAL, TEAL_T = "#0F766E", "#F0FDFA"
ORANGE, ORANGE_T, ORANGE_B, ORANGE_TXT = "#C2410C", "#FFEDD5", "#FDBA74", "#9A3412"
AMBER, AMBER_T, AMBER_B, AMBER_TXT = "#D97706", "#FEF3C7", "#FCD34D", "#92400E"
TIER = {
    "L0": ("#475569", "#F1F5F9", "#CBD5E1"),
    "L1": ("#2563EB", "#EFF6FF", "#93C5FD"),
    "L2": ("#6D28D9", "#F5F3FF", "#C4B5FD"),
    "L3": ("#B91C1C", "#FEF2F2", "#FCA5A5"),
}

ALLOWED_PALETTE = {
    WHITE, NAVY, INK, TEXT, SUB, MUTE,
    B300, B200, B100, S100, S50,
    TEAL, TEAL_T,
    ORANGE, ORANGE_T, ORANGE_B, ORANGE_TXT,
    AMBER, AMBER_T, AMBER_B, AMBER_TXT,
    "#2563EB", "#EFF6FF", "#93C5FD",
    "#6D28D9", "#F5F3FF", "#C4B5FD",
    "#B91C1C", "#FEF2F2", "#FCA5A5",
}

REG_FONT_PATH = r"C:\Windows\Fonts\msyh.ttc"
BOLD_FONT_PATH = r"C:\Windows\Fonts\msyhbd.ttc"

STYLES = {
    "flow": dict(color=SUB, width=3, head=(16, 12), dash=None, both=False),
    "teal": dict(color=TEAL, width=3, head=(16, 12), dash=(8, 6), both=False),
    "teal2": dict(color=TEAL, width=3, head=(16, 12), dash=(8, 6), both=True),
    "amber": dict(color=AMBER, width=3, head=(16, 12), dash=None, both=False),
    "orange": dict(color=ORANGE, width=3, head=(14, 11), dash=None, both=False),
}
PITCH = 46


class V5Kit:
    def __init__(self, w, h):
        self.W, self.H = w, h
        self.img = Image.new("RGB", (w, h), WHITE)
        self.d = ImageDraw.Draw(self.img)
        self.boxes, self.texts, self.lines, self.legend_items = [], [], [], []
        self.colors_used = set()
        self._f = {}

    def _use(self, c):
        if c is not None:
            cu = c.upper()
            assert cu in ALLOWED_PALETTE, f"Color {cu} is NOT in v5 palette!"
            self.colors_used.add(cu)
        return c

    def font(self, bold, size):
        assert size in (40, 38, 30, 28), f"Font size {size} is NOT in v5 four-tier sizes (40/38/30/28)!"
        key = (bold, size)
        if key not in self._f:
            self._f[key] = ImageFont.truetype(BOLD_FONT_PATH if bold else REG_FONT_PATH, size)
        return self._f[key]

    @staticmethod
    def ink_top(font):
        return font.getbbox("国")[1]

    @staticmethod
    def ink_h(font):
        bb = font.getbbox("国")
        return bb[3] - bb[1]

    def tw(self, s, size=30, bold=False):
        return self.font(bold, size).getlength(s)

    def text(self, id, s, x, y, size=30, bold=False, colour=TEXT, mode="lt", y2=None, vertical=False, free=False):
        font = self.font(bold, size)
        w = font.getlength(s)
        if mode[0] == "c":
            x = x - w / 2.0
        if mode[1] == "c":
            y = y + (y2 - y - self.ink_h(font)) / 2.0
        x, y = int(round(x)), int(round(y))
        self.d.text((x, y - self.ink_top(font)), s, font=font, fill=self._use(colour))
        self.texts.append(dict(
            id=id, text=s, size=size, bold=bold, colour=colour.upper(),
            x=x, y=y, w=int(round(w)), mode=mode, vertical=vertical, free=free,
        ))
        return w

    def box(self, id, x1, y1, x2, y2, fill=None, outline=None, width=2, r=8, dash=None, kind=""):
        self._use(fill)
        self._use(outline)
        self.boxes.append(dict(
            id=id, kind=kind, x1=x1, y1=y1, x2=x2, y2=y2,
            w=x2 - x1, h=y2 - y1, fill=fill.upper() if fill else None,
            outline=outline.upper() if outline else None, width=width, r=r,
            dash=list(dash) if dash else None,
        ))
        if dash:
            if fill:
                self.d.rectangle([x1, y1, x2 - 1, y2 - 1], fill=fill)
            self.dash_line((x1, y1), (x2, y1), outline, width, dash)
            self.dash_line((x2 - 1, y1), (x2 - 1, y2), outline, width, dash)
            self.dash_line((x2, y2 - 1), (x1, y2 - 1), outline, width, dash)
            self.dash_line((x1, y2 - 1), (x1, y1), outline, width, dash)
        elif r:
            self.d.rounded_rectangle([x1, y1, x2 - 1, y2 - 1], radius=r, fill=fill, outline=outline, width=width)
        else:
            self.d.rectangle([x1, y1, x2 - 1, y2 - 1], fill=fill, outline=outline, width=width)

    def dash_line(self, p1, p2, colour, width, dash):
        self._use(colour)
        x1, y1 = p1
        x2, y2 = p2
        dist = math.hypot(x2 - x1, y2 - y1)
        if dist <= 0:
            return
        ux, uy = (x2 - x1) / dist, (y2 - y1) / dist
        pos = 0.0
        while pos < dist:
            end = min(pos + dash[0], dist)
            self.d.line([(x1 + ux * pos, y1 + uy * pos), (x1 + ux * end, y1 + uy * end)], fill=colour, width=width)
            pos += dash[0] + dash[1]

    # ---------- composite components ----------
    def title(self, s):
        self.box("titlebar", 0, 0, self.W, 84, NAVY, r=0, kind="titlebar")
        self.text("title", s, 40, 0, 40, True, WHITE, "lc", 84)

    def frame_tab(self, id, s, x1, x2, y, fill=WHITE, outline=B300, colour=NAVY, up=30, size=30):
        self._use(fill)
        self._use(outline)
        self.d.rounded_rectangle([x1, y - up, x2 - 1, y + 12], radius=8, fill=fill, outline=outline, width=2)
        self.d.rectangle([x1 + 2, y - 1, x2 - 3, y + 12], fill=fill)
        self.boxes.append(dict(
            id=id, kind="tab", x1=x1, y1=y - up, x2=x2, y2=y + 12,
            w=x2 - x1, h=up + 12, fill=fill.upper(), outline=outline.upper(),
            width=2, r=8, dash=None,
        ))
        self.text(id + "_t", s, (x1 + x2) / 2.0, y - up + 7, size, True, colour, "ct")

    def titled(self, id, title, lines, x1, y1, x2, y2, title_colour=NAVY, fill=WHITE, outline=B100, width=2, r=8, dash=None, pad=20, body_colour=TEXT, kind="card"):
        self.box(id, x1, y1, x2, y2, fill, outline, width, r, dash, kind)
        self.text(id + "t", title, x1 + pad, y1 + 12, 30, True, title_colour)
        for j, s in enumerate(lines):
            self.text(f"{id}_{j + 1}", s, x1 + pad, y1 + 60 + PITCH * j, 30, False, body_colour)

    def pill(self, id, s, cx, y1, y2, fill=WHITE, outline=B300, colour=TEXT, size=30, pad=20, kind="pill"):
        w = int(round(self.tw(s, size) + 2 * pad))
        x1 = int(round(cx - w / 2.0))
        self.box(id, x1, y1, x1 + w, y2, fill, outline, 2, (y2 - y1) // 2, None, kind)
        self.text(id, s, cx, y1, size, False, colour, "cc", y2)
        return x1, x1 + w

    def chip(self, id, s, x, y, h=38, fill=S100, colour=SUB, size=28, pad=12, r=6, outline=None):
        w = int(round(self.tw(s, size, True) + 2 * pad))
        self.box(id, x, y, x + w, y + h, fill, outline, 2 if outline else 0, r, None, "chip")
        self.text(id, s, x + pad, y, size, True, colour, "lc", y + h)
        return w

    def lead(self, id, lead, rest, x, y1, y2, size=30, lead_colour=NAVY, rest_colour=TEXT, mode="l"):
        w = self.text(id + "a", lead, x, y1, size, True, lead_colour, mode + "c", y2)
        self.text(id + "b", rest, x + w, y1, size, False, rest_colour, mode + "c", y2)

    def note(self, id, s, x, y1, y2, colour=MUTE, size=28, bold=False):
        self.text(id, s, x, y1, size, bold, colour, "lc", y2)

    def _head(self, tip, ang, length, width, colour):
        self._use(colour)
        x, y = tip
        ux, uy = math.cos(ang), math.sin(ang)
        px, py = -uy, ux
        bx, by = x - ux * length, y - uy * length
        nx, ny = x - ux * length * 0.62, y - uy * length * 0.62
        self.d.polygon([
            (x, y),
            (bx + px * width / 2, by + py * width / 2),
            (nx, ny),
            (bx - px * width / 2, by - py * width / 2),
        ], fill=colour)

    def arrow(self, id, p1, p2, style="flow"):
        st = STYLES[style]
        hl, hw = st["head"]
        x1, y1 = p1
        x2, y2 = p2
        ang = math.atan2(y2 - y1, x2 - x1)
        ux, uy = math.cos(ang), math.sin(ang)
        a = (x1 + ux * (hl * 0.62 + 3), y1 + uy * (hl * 0.62 + 3))
        b = (x2 - ux * (hl * 0.62 + 3), y2 - uy * (hl * 0.62 + 3))
        if st["dash"]:
            self.dash_line(a, b, st["color"], st["width"], st["dash"])
        else:
            self.d.line([a, b], fill=self._use(st["color"]), width=st["width"])
        self._head(p2, ang, hl, hw, st["color"])
        if st["both"]:
            self._head(p1, ang + math.pi, hl, hw, st["color"])
        self.lines.append(dict(id=id, x1=x1, y1=y1, x2=x2, y2=y2, style=style))

    def path(self, id, pts, style="flow"):
        st = STYLES[style]
        hl, hw = st["head"]
        pts = [(float(x), float(y)) for x, y in pts]
        seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts[:-1], pts[1:])]
        total = sum(seg)

        def at(dist):
            for i, s in enumerate(seg):
                if dist <= s or i == len(seg) - 1:
                    f = min(max(dist / s, 0.0), 1.0) if s else 0.0
                    return (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f)
                dist -= s
            return pts[-1]

        cut = hl * 0.62 + 3
        a, b = cut, total - cut
        self._use(st["color"])
        if st["dash"]:
            pos = a
            while pos < b:
                e = min(pos + st["dash"][0], b)
                self.d.line([at(pos), at(e)], fill=st["color"], width=st["width"])
                pos += st["dash"][0] + st["dash"][1]
        else:
            c = 0.0
            for s in seg:
                s0, s1 = max(c, a), min(c + s, b)
                if s1 > s0:
                    self.d.line([at(s0), at(s1)], fill=st["color"], width=st["width"])
                c += s
        for p in pts[1:-1]:
            self.d.ellipse([p[0] - st["width"] / 2.0, p[1] - st["width"] / 2.0, p[0] + st["width"] / 2.0, p[1] + st["width"] / 2.0], fill=st["color"])
        self._head(pts[-1], math.atan2(pts[-1][1] - pts[-2][1], pts[-1][0] - pts[-2][0]), hl, hw, st["color"])
        if st["both"]:
            self._head(pts[0], math.atan2(pts[0][1] - pts[1][1], pts[0][0] - pts[1][0]), hl, hw, st["color"])
        self.lines.append(dict(id=id, pts=[list(p) for p in pts], style=style))

    def band(self, id, x1, y1, x2, y2, fill=B200, r=8, kind="band"):
        self.box(id, x1, y1, x2, y2, fill, None, 0, r, None, kind)

    def label(self, id, s, x, y, colour=INK, size=28, h=40, pad=12, fill=WHITE, outline=B200):
        w = int(round(self.tw(s, size, True) + 2 * pad))
        self.box(id, x, y, x + w, y + h, fill, outline, 2, 8, None, "label")
        self.text(id, s, x + pad, y, size, True, colour, "lc", y + h)
        return w

    def legend(self, y, entries, h=48, x1=40, x2=None):
        x2 = x2 or self.W - 40
        self.box("legend", x1, y, x2, y + h, S50, None, 0, 8, None, "legend")
        ly = y + h // 2
        x = x1 + 32
        for i, (sample, s) in enumerate(entries):
            if sample.startswith("box:"):
                _, fill, outline = sample.split(":")
                self.box(f"leg{i}_box", x + 8, ly - 14, x + 68, ly + 14, fill, outline, 2, 6, None, "legend-sample")
            elif sample.startswith("dashbox"):
                self.box(f"leg{i}_box", x + 8, ly - 14, x + 68, ly + 14, S50, MUTE, 2, 0, (10, 6), "legend-sample")
            else:
                self.arrow(f"leg{i}", (x, ly), (x + 60, ly), sample)
            x += 72
            self.text(f"leg{i}_t", s, x, y, 28, False, SUB, "lc", y + h)
            self.legend_items.append(dict(sample=sample, text=s, x=x))
            x += int(round(self.tw(s, 28))) + 56

    def save(self, png, js=None, dpi=300):
        self.img.save(png, format="PNG", dpi=(dpi, dpi))
        if js:
            data = dict(
                canvas=dict(w=self.W, h=self.H, word_cm=[14.4, round(14.4 * self.H / self.W, 2)]),
                colors_used=sorted(self.colors_used),
                boxes=self.boxes,
                texts=self.texts,
                lines=self.lines,
                legend=self.legend_items,
            )
            with open(js, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
