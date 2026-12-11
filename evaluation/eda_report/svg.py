"""Vector plots with real Chinese text, numeric axes, and accessible point titles."""

from html import escape
from pathlib import Path
import math

import numpy as np

INK, MUTED, GRID = "#18313b", "#4e6570", "#dce5e6"
PAL = ["#087f77", "#cf672e", "#4269aa", "#915c98", "#8e7425", "#376c87", "#b54d62", "#606c38"]
FONT = "PingFang SC, Microsoft YaHei, Noto Sans CJK SC, Arial, sans-serif"


def esc(x):
    return escape(str(x), quote=True)


def num(x):
    return f"{x:.3f}".rstrip("0").rstrip(".") or "0"


def blend(a, b, w):
    def rgb(s):
        return [int(s[i : i + 2], 16) for i in (1, 3, 5)]

    return "#" + "".join(
        f"{round(x + (y - x) * max(0, min(1, w))):02x}" for x, y in zip(rgb(a), rgb(b))
    )


def fill(v, diverge=False):
    if not np.isfinite(v):
        return "#e0e3e7"
    if diverge and v < 0:
        return blend("#fffaf1", "#aa452c", -v)
    return blend("#f5f9f7", "#086764", v)


def limits(vals, pad=0.09):
    v = np.asarray(vals, float)
    v = v[np.isfinite(v)]
    if not len(v):
        return (0, 1)
    a, b = v.min(), v.max()
    r = (b - a) or 1
    return a - pad * r, b + pad * r


def ticks(a, b, target=5):
    step = 10 ** math.floor(math.log10((b - a) / target))
    step *= next(v for v in (1, 2, 2.5, 5, 10) if v >= (b - a) / target / step - 1e-10)
    return np.arange(math.ceil((a - 1e-9) / step) * step, b + 1e-9, step)


class SVG:
    def __init__(self, w, h, title, subtitle):
        self.w, self.h, self.title, self.sub = w, h, title, subtitle
        self.data = []
        self.rect(0, 0, w, h, "#ffffff")
        self.text(30, 39, title, 24, bold=True)
        self.text(30, 66, subtitle, 14, MUTED)

    def text(self, x, y, t, size=13, color=INK, align="start", bold=False, rot=0):
        tr = f' transform="rotate({rot} {x:.2f} {y:.2f})"' if rot else ""
        self.data.append(
            f'<text x="{x:.2f}" y="{y:.2f}" fill="{color}" font-size="{size}" text-anchor="{align}" font-weight="{650 if bold else 400}"{tr}>{esc(t)}</text>'
        )

    def line(self, x, y, a, b, color=GRID, width=1, dash=""):
        dash = f' stroke-dasharray="{dash}"' if dash else ""
        self.data.append(
            f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{a:.2f}" y2="{b:.2f}" stroke="{color}" stroke-width="{width}"{dash}/>'
        )

    def rect(self, x, y, w, h, color, stroke="none", tip=""):
        self.data.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{max(0, w):.2f}" height="{max(0, h):.2f}" fill="{color}" stroke="{stroke}"><title>{esc(tip)}</title></rect>'
        )

    def dot(self, x, y, color, r=3.2, shape=0, tip="", alpha=0.72, pid=""):
        att = f'fill="{color}" fill-opacity="{alpha}" stroke="#fff" stroke-width=".65"'
        self.data.append(
            f'<g transform="translate({x:.2f} {y:.2f})" data-paper="{esc(pid)}"><title>{esc(tip)}</title>'
        )
        if shape == 0:
            self.data.append(f'<circle r="{r}" {att}/>')
        elif shape == 1:
            self.data.append(f'<rect x="{-r}" y="{-r}" width="{2 * r}" height="{2 * r}" {att}/>')
        else:
            points = {
                2: [(0, -1.3), (1.2, 1), (-1.2, 1)],
                3: [(0, -1.45), (1.05, 0), (0, 1.45), (-1.05, 0)],
                4: [(-1, -0.55), (0, -1.2), (1, -0.55), (1, 0.55), (0, 1.2), (-1, 0.55)],
                5: [(-1, -1), (1, -1), (0, 1.3)],
                6: [(-1.2, 0), (1, -1.1), (1, 1.1)],
                7: [(-1, -1.1), (1.2, 0), (-1, 1.1)],
            }[shape]
            p = " ".join(f"{a * r:.2f},{b * r:.2f}" for a, b in points)
            self.data.append(f'<polygon points="{p}" {att}/>')
        self.data.append("</g>")

    def path(self, coords, color, width=2, area=False, opacity=1):
        if not coords:
            return
        pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in coords)
        tag = "polygon" if area else "polyline"
        self.data.append(
            f'<{tag} points="{pts}" fill="{color if area else "none"}" stroke="{color if not area else "none"}" stroke-width="{width}" opacity="{opacity}"/>'
        )

    def save(self, path):
        xml = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" font-family="{FONT}">'
            f"<title>{esc(self.title)}</title><desc>{esc(self.sub)}</desc>"
            + "".join(self.data)
            + "</svg>"
        )
        Path(path).write_text(xml, encoding="utf-8")


class Panel:
    def __init__(self, s, box, title, xr, yr, xlabel, ylabel, xt=None, yt=None):
        self.s, self.xr, self.yr = s, xr, yr
        x, y, w, h = box
        self.x0, self.y0, self.w, self.h = x + 66, y + 33, w - 86, h - 100
        s.text(x + 18, y + 16, title, 15, bold=True)
        for val, lab in self.labels(yt, yr):
            v = self.Y(val)
            s.line(self.x0, v, self.x0 + self.w, v)
            s.text(self.x0 - 8, v + 4, lab, 11, MUTED, "end")
        for val, lab in self.labels(xt, xr):
            u = self.X(val)
            s.line(u, self.y0 + self.h, u, self.y0 + self.h + 4, MUTED)
            s.text(u, self.y0 + self.h + 18, lab, 11, MUTED, "middle")
        s.line(self.x0, self.y0, self.x0, self.y0 + self.h, MUTED)
        s.line(self.x0, self.y0 + self.h, self.x0 + self.w, self.y0 + self.h, MUTED)
        s.text(self.x0 + self.w / 2, y + h - 16, xlabel, 12, MUTED, "middle")
        s.text(x + 16, self.y0 + self.h / 2, ylabel, 12, MUTED, "middle", rot=-90)

    @staticmethod
    def labels(vals, span):
        if vals is None:
            vals = ticks(*span)
        return [v if isinstance(v, tuple) else (v, num(v)) for v in vals]

    def X(self, v):
        return self.x0 + (v - self.xr[0]) / (self.xr[1] - self.xr[0]) * self.w

    def Y(self, v):
        return self.y0 + self.h - (v - self.yr[0]) / (self.yr[1] - self.yr[0]) * self.h

    def dot(self, x, y, **kw):
        self.s.dot(self.X(x), self.Y(y), **kw)

    def line(self, a, b, c, d, **kw):
        self.s.line(self.X(a), self.Y(b), self.X(c), self.Y(d), **kw)

    def curve(self, xs, ys, color, width=2):
        self.s.path([(self.X(a), self.Y(b)) for a, b in zip(xs, ys)], color, width)


def grid(title, sub, n, cols=2, cell=(535, 285), top=92, foot=10):
    w, h = cell
    s = SVG(cols * w + 24, top + h * math.ceil(n / cols) + foot, title, sub)
    boxes = [(12 + w * (k % cols), top + h * (k // cols), w, h) for k in range(n)]
    return s, boxes


def matrix(s, x, y, data, row_labels, col_labels, cell, title, fmt, diverge=False, label_size=11):
    """x,y is the top-left corner of the matrix, after its labels."""
    cw, ch = cell
    s.text(x, y - 61, title, 15, bold=True)
    for j, label in enumerate(col_labels):
        s.text(
            x + (j + 0.50) * cw,
            y - 8,
            label,
            label_size,
            MUTED,
            "start" if len(col_labels) > 6 else "middle",
            rot=-48 if len(col_labels) > 6 else 0,
        )
    for i, label in enumerate(row_labels):
        s.text(x - 7, y + (i + 0.61) * ch, label, label_size, MUTED, "end")
        for j, v in enumerate(data[i]):
            lab = fmt(v) if np.isfinite(v) else "—"
            s.rect(
                x + j * cw,
                y + i * ch,
                cw - 0.6,
                ch - 0.6,
                fill(v, diverge),
                tip=f"{label} × {col_labels[j]}　{lab}",
            )
            if fmt and lab:
                s.text(
                    x + (j + 0.5) * cw,
                    y + (i + 0.63) * ch,
                    lab,
                    label_size,
                    "white" if np.isfinite(v) and abs(v) > 0.68 else INK,
                    "middle",
                )
