#!/usr/bin/env python3
"""The same gateway restart, seen by HTTP callers and by a broker client."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import D, MUTED, KINDS

HERE = os.path.dirname(os.path.abspath(__file__))
d = D(1280, 590, "Why a broker behaves differently behind the same mesh")
d.text(640, 50, "Time runs left to right. Both lanes go through the same two gateway pods, and pod A is replaced half way along.",
       size=12, anchor="middle", fill=MUTED)

X0, X1, XE = 250, 1230, 720          # timeline start, end, the moment pod A goes away
GAP = 110                             # how long pod A is away

def lane(y, title, sub):
    d.group(30, y, 1220, 190, title)
    d.text(44, y + 38, sub, size=11, fill=MUTED)
    for i, name in enumerate(("gateway pod A", "gateway pod B")):
        ry = y + 78 + i * 56
        d.text(54, ry + 5, name, size=11.5, weight="700", fill="#0f4f55")
        d.parts.append(f'<path d="M{X0},{ry} L{X1},{ry}" stroke="#c7ccd6" stroke-width="1.2" fill="none"/>')
    return y + 78, y + 134

def tick(x, y, w=16, kind="cluster"):
    bg, br, _ = KINDS[kind]
    d.parts.append(f'<rect x="{x}" y="{y-10}" width="{w}" height="20" rx="4" fill="{bg}" stroke="{br}" stroke-width="1.4"/>')

ya, yb = lane(84, "HTTP APPLICATION", "Many short requests. Each one is routed, balanced, retried and measured on its own.")
ta, tb = lane(300, "BROKER CLIENT", "One connection, opened once and held for hours. The mesh sees a stream of bytes, not messages.")

# ---- the event, across both lanes (drawn first, so it sits BEHIND the content)
for ry in (ya, ta):
    d.parts.append(f'<rect x="{XE}" y="{ry-17}" width="{GAP}" height="34" rx="4" fill="#fdeeee"/>')
    d.text(XE + GAP / 2, ry - 22, "pod A away", size=10, anchor="middle", fill="#7a1f1d")
d.parts.append(f'<path d="M{XE},64 L{XE},500" stroke="#c9524f" stroke-width="1.4" stroke-dasharray="5 4" fill="none"/>')
d.text(XE + 8, 76, "pod A is replaced", size=11, weight="700", fill="#7a1f1d")

# ---- HTTP -------------------------------------------------------------------
x, i = X0 + 14, 0
while x < X1 - 20:
    on_a = (i % 2 == 0)
    if on_a and XE - 18 < x < XE + GAP:
        on_a = False                  # pod A is away: this request simply goes to B
    tick(x, ya if on_a else yb)
    x += 34; i += 1

# ---- broker -----------------------------------------------------------------
bg, br, tc = KINDS["mesh"]
d.parts.append(f'<rect x="{X0+14}" y="{ta-11}" width="{XE-X0-14}" height="22" rx="5" fill="{bg}" stroke="{br}" stroke-width="1.4"/>')
d.text((X0 + XE) / 2, ta + 4, "one open connection, pinned to pod A", size=11, anchor="middle", fill=tc)
d.parts.append(f'<rect x="{XE+34}" y="{tb-11}" width="{X1-XE-34}" height="22" rx="5" fill="{bg}" stroke="{br}" stroke-width="1.4"/>')
d.text((XE + 34 + X1) / 2, tb + 4, "a NEW connection, made by the client, lands on pod B", size=11, anchor="middle", fill=tc)
d.poly([(XE, ta + 11), (XE, tb - 30), (XE + 34, tb - 30), (XE + 34, tb - 11)], colour="#c9524f")
d.text(XE + 44, tb - 26, "cut: the client must notice, reconnect and resume", size=10.5, fill="#7a1f1d")

# ---- consequences -----------------------------------------------------------
d.note(30, 512, 600, ["HTTP: the NEXT request goes to pod B. Callers notice nothing,",
                      "and the mesh can retry, split traffic and report per request."], kind="internet")
d.note(650, 512, 600, ["Broker: every client on pod A is disconnected at once. No retries, no",
                       "per-message balancing or metrics. The client's reconnect logic is the safety net."], kind="danger")
d.save(os.path.join(HERE, "http-vs-tcp.png"))
