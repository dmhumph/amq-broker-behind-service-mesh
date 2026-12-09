#!/usr/bin/env python3
"""What was done to the running system, and whether open connections survived."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import D, MUTED

HERE = os.path.dirname(os.path.abspath(__file__))
d = D(1280, 740, "What cuts an open broker connection")
d.text(640, 50, "Measured 2026-12-08 and 09 on Service Mesh 3.5.1 (Istio 1.31.4) and AMQ Broker 7.14.2, with one core consumer and one AMQP producer connected through the route.",
       size=12, anchor="middle", fill=MUTED)

W, H, P = 560, 62, 76
left = [
    ("Control plane (istiod) restarted", ["The proxies keep running on their last configuration."]),
    ("Another application's host added, then removed", ["Same gateway pods, same port 8443. Only that host's entry changed."]),
    ("The broker's DestinationRule changed", ["A keepalive setting, 60 s to 45 s."]),
    ("14 hours with normal client heartbeats", ["Core consumer and AMQP producer held one connection each.", "5,005 messages sent, 5,005 delivered."]),
]
right = [
    ("The broker's own Gateway entry changed", ["A TLS setting on its server entry.", "Both connections cut 45 s after the change."]),
    ("The broker's own VirtualService route changed", ["A different destination.", "Both connections cut 45 s after the change."]),
    ("Gateway pods restarted (rolling)", ["Each connection cut once, 9 to 18 s into the restart."]),
    ("Broker restarted, or crashed", ["Clean restart: every client noticed within 3 s, back in about 30 s.", "Crash: broker back in 20 s, Java clients took 48 to 118 s to notice."]),
    ("Silent for one hour (client heartbeats switched off)", ["Cut after 1 h: the proxies' default idle timeout. In 2 of 12 cycles the", "client was left on a dead connection for a second hour."]),
]
d.group(30, 76, W + 28, 34 + len(left) * P, "SURVIVED", stroke="#4aa87a")
for i, (t, l) in enumerate(left):
    d.node(44, 104 + i * P, W, H, t, l, kind="internet", mono_title=False)
d.group(648, 76, W + 28, 34 + len(right) * P, "CUT", stroke="#c9524f")
for i, (t, l) in enumerate(right):
    d.node(662, 104 + i * P, W, H, t, l, kind="danger", mono_title=False)

# ---- the 45 seconds ---------------------------------------------------------
TY = 512
d.group(30, TY, 1206, 200, "WHY 45 SECONDS: HOW A PROXY APPLIES A CHANGED ENTRY")
x0, x1, y = 120, 1010, TY + 116
d.parts.append(f'<path d="M{x0},{y} L{x1+150},{y}" stroke="#5b6474" stroke-width="1.5" fill="none" marker-end="url(#a)"/>')
for x, lab in ((x0, "change applied"), (x1, "45 s later")):
    d.parts.append(f'<path d="M{x},{y-9} L{x},{y+9}" stroke="#5b6474" stroke-width="1.5" fill="none"/>')
    d.text(x, y + 26, lab, size=11, weight="700", anchor="middle")
d.box(x0, y - 42, x1 - x0, 24, "plain", r=5)
d.text((x0 + x1) / 2, y - 25, "old entry: existing connections keep working, no new ones accepted", size=11, anchor="middle")
d.box(x0, y - 74, x1 - x0 + 150, 24, "internet", r=5)
d.text((x0 + x1 + 150) / 2, y - 57, "new entry: every new connection uses it from the first moment", size=11, anchor="middle", fill="#14512f")
d.text(x1 + 12, y - 25, "old entry removed,", size=10.5, fill="#7a1f1d")
d.text(x1 + 12, y - 11, "its connections closed", size=10.5, fill="#7a1f1d")
d.text(44, TY + 178, "For HTTP those 45 seconds are enough for every request in flight to finish. A broker connection never finishes by itself, so it is closed. 45 s is Envoy's drain time in this install.",
       size=11, fill=MUTED)
d.save(os.path.join(HERE, "what-cuts-a-connection.png"))
