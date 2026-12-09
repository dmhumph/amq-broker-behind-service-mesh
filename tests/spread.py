#!/usr/bin/env python3
"""Open N STOMP connections through the gateway, each subscribed to one queue,
and hold them. While they are held, the consumer count of that queue on each
broker shows how the mesh spread the connections.

  AMQ_USER=... AMQ_PASSWORD=... python3 spread.py [connections] [hold seconds] [queue]
"""
import os, socket, ssl, sys, time

HOST = os.environ.get("AMQ_HOST", "amq.apps.example.com")
PORT = int(os.environ.get("AMQ_PORT", "443"))
CA = os.environ.get("AMQ_CA", os.path.join(os.path.dirname(__file__), "..", "manifests", "gateway-cert.pem"))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 10
HOLD = int(sys.argv[2]) if len(sys.argv) > 2 else 30
QUEUE = sys.argv[3] if len(sys.argv) > 3 else "spread"

ctx = ssl.create_default_context(cafile=CA)
conns = []
for i in range(N):
    s = ctx.wrap_socket(socket.create_connection((HOST, PORT), timeout=15), server_hostname=HOST)
    s.settimeout(15)
    s.sendall(("CONNECT\naccept-version:1.2\nhost:%s\nlogin:%s\npasscode:%s\nheart-beat:0,0\n\n" % (
        HOST, os.environ["AMQ_USER"], os.environ["AMQ_PASSWORD"])).encode() + b"\x00")
    buf = b""
    while b"\x00" not in buf:
        buf += s.recv(4096)
    if not buf.startswith(b"CONNECTED"):
        sys.exit("connection %d refused" % i)
    s.sendall(("SUBSCRIBE\nid:0\ndestination:%s\nack:auto\n\n" % QUEUE).encode() + b"\x00")
    conns.append(s)
print("%d connections open, holding %d s" % (N, HOLD), flush=True)
time.sleep(HOLD)
for s in conns:
    try:
        s.sendall(b"DISCONNECT\n\n\x00"); s.close()
    except OSError:
        pass
print("closed")
