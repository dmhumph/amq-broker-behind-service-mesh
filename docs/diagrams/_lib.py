"""Tiny SVG builder for the architecture diagrams.

Diagrams are generated, not drawn by hand, so they can be reviewed as a diff and
regenerated when the system changes -- a picture that silently goes stale is
worse than no picture.

Output is PNG so it displays inline anywhere. Authored as SVG and rasterised
with rsvg-convert at 2x for a crisp result.
"""
import subprocess, os

BG      = "#ffffff"
INK     = "#1f2430"
MUTED   = "#6b7280"
LINE    = "#c7ccd6"

# One colour per KIND of thing, used consistently across every diagram.
KINDS = {
    "cluster":  ("#eef4ff", "#4a7fd0", "#1b3f77"),   # runs on OpenShift
    "external": ("#fff6e8", "#d99b3d", "#7a5310"),   # elsewhere on the LAN
    "storage":  ("#f3eefe", "#8b6fd0", "#432a80"),   # persistent data
    "internet": ("#eefaf3", "#4aa87a", "#14512f"),   # third-party over the net
    "device":   ("#f1f3f7", "#6b7280", "#2b3140"),   # phone / laptop / you
    "danger":   ("#fdeeee", "#c9524f", "#7a1f1d"),
    "plain":    ("#fafbfd", "#c7ccd6", "#1f2430"),
    "mesh":     ("#eaf7f7", "#3a9ca3", "#0f4f55"),   # a mesh proxy (gateway / sidecar)
}
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"


def esc(t):
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


class D:
    def __init__(self, w, h, title=None):
        self.w, self.h, self.parts = w, h, []
        if title:
            self.text(w / 2, 30, title, size=17, weight="700", anchor="middle")

    # --- primitives ---------------------------------------------------------
    def text(self, x, y, t, size=12.5, weight="400", anchor="start", fill=INK,
             mono=False, opacity=1.0):
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{MONO if mono else FONT}" '
            f'font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" '
            f'fill="{fill}" opacity="{opacity}">{esc(t)}</text>')

    def box(self, x, y, w, h, kind="plain", r=9, dash=None, fill=None, stroke=None):
        bg, br, _ = KINDS[kind]
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" '
            f'fill="{fill or bg}" stroke="{stroke or br}" stroke-width="1.4"{d}/>')

    def node(self, x, y, w, h, title, lines=(), kind="plain", mono_title=True, r=9):
        """A labelled box: bold identifier, then muted detail lines."""
        _, _, tc = KINDS[kind]
        self.box(x, y, w, h, kind, r=r)
        self.text(x + w / 2, y + 21, title, size=13, weight="700", anchor="middle",
                  fill=tc, mono=mono_title)
        for i, ln in enumerate(lines):
            self.text(x + w / 2, y + 38 + i * 14.5, ln, size=11, anchor="middle", fill=MUTED)

    def group(self, x, y, w, h, label, dash="6 5", stroke=LINE):
        self.box(x, y, w, h, "plain", r=13, dash=dash, fill="none", stroke=stroke)
        self.text(x + 13, y + 19, label, size=11.5, weight="700", fill=MUTED)

    def arrow(self, x1, y1, x2, y2, label=None, dash=None, colour="#5b6474",
              lx=None, ly=None, curve=0, label_size=10.5, anchor="middle"):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        if curve:
            mx, my = (x1 + x2) / 2 + curve, (y1 + y2) / 2
            path = f'M{x1:.1f},{y1:.1f} Q{mx:.1f},{my:.1f} {x2:.1f},{y2:.1f}'
        else:
            path = f'M{x1:.1f},{y1:.1f} L{x2:.1f},{y2:.1f}'
        self.parts.append(
            f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="1.5"'
            f'{d} marker-end="url(#a)"/>')
        if label:
            tx = lx if lx is not None else (x1 + x2) / 2
            ty = ly if ly is not None else (y1 + y2) / 2 - 6
            # a little plate so the label stays readable where it crosses a line
            wpx = len(label) * label_size * 0.55
            ox = {"middle": wpx / 2, "start": 0, "end": wpx}[anchor]
            self.parts.append(
                f'<rect x="{tx-ox-4:.1f}" y="{ty-10:.1f}" width="{wpx+8:.1f}" height="14" '
                f'rx="4" fill="{BG}" opacity="0.92"/>')
            self.text(tx, ty, label, size=label_size, anchor=anchor, fill="#4b5563")

    def note(self, x, y, w, lines, kind="plain", size=11):
        """A short aside. Keep these to things a reader would otherwise get wrong."""
        h = 12 + len(lines) * 15
        self.box(x, y, w, h, kind, r=8)
        for i, ln in enumerate(lines):
            self.text(x + 11, y + 20 + i * 15, ln, size=size,
                      fill=KINDS[kind][2] if kind != "plain" else INK)
        return h

    def poly(self, pts, label=None, colour="#5b6474", dash=None,
             label_at=None, label_size=10.5):
        """An arrow routed through waypoints.

        Straight lines between distant boxes cut through whatever sits between
        them, and a line that crosses a box reads as a connection to it. Routing
        through a deliberate corridor keeps each arrow's meaning unambiguous."""
        d = f' stroke-dasharray="{dash}"' if dash else ""
        path = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        self.parts.append(
            f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="1.5"'
            f'{d} marker-end="url(#a)"/>')
        if label:
            tx, ty = label_at if label_at else pts[len(pts) // 2]
            wpx = len(label) * label_size * 0.55
            self.parts.append(
                f'<rect x="{tx-wpx/2-4:.1f}" y="{ty-10:.1f}" width="{wpx+8:.1f}" height="14" '
                f'rx="4" fill="{BG}" opacity="0.95"/>')
            self.text(tx, ty, label, size=label_size, anchor="middle", fill="#4b5563")

    # --- output -------------------------------------------------------------
    def svg(self):
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}">'
            f'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,1 L9,5 L0,9 z" fill="#5b6474"/></marker></defs>'
            f'<rect width="{self.w}" height="{self.h}" fill="{BG}"/>'
            + "".join(self.parts) + "</svg>")

    def save(self, path, scale=2):
        svg_path = path.replace(".png", ".svg")
        open(svg_path, "w").write(self.svg())
        try:
            subprocess.run(["rsvg-convert", "-z", str(scale), "-o", path, svg_path],
                           check=True, capture_output=True)
        except Exception:
            import cairosvg
            cairosvg.svg2png(url=svg_path, write_to=path, scale=scale)
        os.remove(svg_path)          # the PNG is the artefact; the SVG is scaffolding
        print(f"  {os.path.basename(path)}  {self.w}x{self.h} @{scale}x")
