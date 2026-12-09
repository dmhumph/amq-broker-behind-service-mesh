#!/usr/bin/env python3
"""One client connection, hop by hop: who decrypts, who encrypts, who routes."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import D, MUTED

HERE = os.path.dirname(os.path.abspath(__file__))
d = D(1280, 604, "One broker connection through the mesh, hop by hop")
d.text(640, 50, "Same shape as an HTTP app: gateway in its own namespace, a VirtualService, a sidecar with mTLS. What travels through it is one long-lived TCP stream.",
       size=12, anchor="middle", fill=MUTED)

# ---- namespaces -------------------------------------------------------------
d.group(490, 84, 240, 96, "namespace istio-system")
d.node(505, 110, 210, 56, "istiod", ["config + certificates"], kind="cluster")
d.group(490, 222, 240, 148, "namespace mesh-ingress")

d.group(780, 84, 470, 300, "namespace amq-mesh")
d.node(1035, 110, 200, 56, "AMQ operator", ["no sidecar"], kind="cluster", mono_title=False)
d.group(795, 222, 440, 148, "pod broker-ss-0", dash="3 3")

# ---- the path ---------------------------------------------------------------
Y, H = 250, 104
d.node(30, Y, 170, H, "messaging client",
       ["outside the mesh", "amqps:// or core + SSL", "must send the server", "name (SNI)"],
       kind="device", mono_title=False)
d.node(250, Y, 190, H, "OpenShift router :443",
       ["Route amq, passthrough", "reads the SNI only", "does not decrypt"],
       kind="cluster", mono_title=False)
d.node(505, Y, 210, H, "gateway pod :8443",
       ["Envoy, 2 replicas", "ends the client's TLS", "opens mesh mTLS", "to the broker's sidecar"],
       kind="mesh", mono_title=False)
d.node(810, Y, 190, H, "istio-proxy sidecar",
       ["accepts mesh mTLS only", "(STRICT)", "hands the bytes on"],
       kind="mesh", mono_title=False)
d.node(1035, Y, 185, H, "broker :61616",
       ["plain text, pod-local", "sees every client", "as 127.0.0.6"],
       kind="storage", mono_title=False)

for x1, x2 in ((200, 250), (440, 505), (715, 810), (1000, 1035)):
    d.arrow(x1, Y + H / 2, x2, Y + H / 2)

# control plane and operator
d.arrow(695, 166, 695, Y, dash="4 4")
d.poly([(715, 138), (940, 138), (940, Y)], dash="4 4",
       label="config + certificates", label_at=(848, 132))
d.arrow(1135, 166, 1135, Y, dash="4 4")
d.text(1146, 200, ":8161 management,", size=10.5, fill="#7a1f1d")
d.text(1146, 214, "plain (the exception)", size=10.5, fill="#7a1f1d")

# ---- who encrypts what ------------------------------------------------------
BY = 420
for x in (115, 610, 905, 1127):
    d.parts.append(f'<path d="M{x},{Y+H} L{x},{BY+34}" stroke="#c7ccd6" stroke-width="1.2" stroke-dasharray="3 4" fill="none"/>')
d.text(30, BY - 12, "ENCRYPTION ON EACH STRETCH", size=11, weight="700", fill=MUTED)
d.box(115, BY, 495, 34, "external", r=6)
d.text(362, BY + 22, "TLS 1: client to gateway, the gateway's own certificate", size=11.5, anchor="middle", fill="#7a5310")
d.box(610, BY, 295, 34, "mesh", r=6)
d.text(757, BY + 22, "TLS 2: mesh mTLS, istiod certificates", size=11.5, anchor="middle", fill="#0f4f55")
d.box(905, BY, 222, 34, "plain", r=6)
d.text(1016, BY + 22, "plain TCP inside the pod", size=11.5, anchor="middle")

# ---- the things a reader would get wrong ------------------------------------
NY = 492
d.note(30, NY, 390, ["No SNI, no broker.",
                     "A client that connects without a server name gets the",
                     "router's default certificate and never reaches the",
                     "gateway. Plain (non-TLS) clients cannot use a Route at all."], kind="danger")
d.note(445, NY, 390, ["One connection, one fixed path.",
                      "The gateway pod and the broker chosen at connect time",
                      "carry that connection until it ends. Nothing rebalances",
                      "it, and anything on the path restarting ends it."])
d.note(860, NY, 390, ["The operator sits outside the mesh.",
                      "Under STRICT mTLS the sidecar reset its management",
                      "calls on 8161 until that one port was made PERMISSIVE.",
                      "Messaging on 61616 stays STRICT."], kind="danger")
d.save(os.path.join(HERE, "connection-path.png"))
