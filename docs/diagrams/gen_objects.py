#!/usr/bin/env python3
"""Which object configures what, and which namespace owns it."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import D, MUTED

HERE = os.path.dirname(os.path.abspath(__file__))
d = D(1280, 592, "Who owns which object")
d.text(640, 50, "In the usual split a gateway team owns the left column and the application team the middle one. The one link between them is the VirtualService naming the Gateway.",
       size=12, anchor="middle", fill=MUTED)

W, H, P = 370, 62, 78
cols = [
    (30, "namespace mesh-ingress  (the way in)", "mesh", [
        ("Route  amq", ["passthrough on 443, host amq.apps...", "the router picks it by SNI"]),
        ("Service  amq-gateway", ["443 -> gateway pods on 8443"]),
        ("Deployment  amq-gateway", ["the Envoy gateway pods (injected template)"]),
        ("Gateway  amq-gateway", ["port 8443, protocol TLS, mode SIMPLE:", "decrypt, then treat as plain TCP"]),
        ("Secret  amq-gateway-tls", ["the certificate clients see"]),
    ]),
    (455, "namespace amq-mesh  (the broker)", "cluster", [
        ("ActiveMQArtemis  broker", ["the broker; pod label sidecar.istio.io/inject", "is what puts it in the mesh"]),
        ("Service  broker-tcp", ["port NAMED tcp-all: tells the proxies", "this is a byte stream, do not guess"]),
        ("PeerAuthentication  broker", ["STRICT, except 8161 PERMISSIVE", "for the operator"]),
        ("VirtualService  broker", ["tcp route: port 8443 -> broker-tcp:61616", "gateways: mesh-ingress/amq-gateway"]),
        ("DestinationRule  broker-tcp", ["ISTIO_MUTUAL, connect timeout, keepalives"]),
    ]),
    (880, "mesh-wide  (the platform)", "plain", [
        ("Istio  default", ["the control plane (istiod) in istio-system;", "only sees namespaces labelled istio-discovery"]),
        ("IstioCNI  default", ["sets up traffic redirection on each node"]),
        ("PeerAuthentication  default", ["in istio-system: STRICT mTLS for", "every sidecar in the mesh"]),
    ]),
]
for x, label, kind, items in cols:
    d.group(x, 76, W, 34 + len(items) * P, label)
    for i, (title, lines) in enumerate(items):
        d.node(x + 14, 104 + i * P, W - 28, H, title, lines, kind=kind)

# the one cross-namespace link: VirtualService (row 4, middle) -> Gateway (row 4, left)
y = 104 + 3 * P + H / 2
d.arrow(469, y, 386, y)
d.text(427, y - 9, "binds to", size=10.5, anchor="middle", fill="#4b5563")

d.note(880, 360, 370, ["For TCP there is nothing to route on except the",
                       "port and, because of TLS, the server name.",
                       "No paths, headers or methods exist at this level,",
                       "so one host name = one broker endpoint."])
d.note(30, 520, 1220, ["Changing the Gateway entry or the VirtualService route for the broker closes every open broker connection 45 seconds later (measured).",
                       "Edits to another application's host on the same gateway port did not (also measured). Treat the broker's own two objects as change-controlled."], kind="danger")
d.save(os.path.join(HERE, "mesh-objects.png"))
