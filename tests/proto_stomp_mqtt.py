#!/usr/bin/env python3
"""STOMP and MQTT round trips through the mesh gateway, with no client library.

Both go to the same door as every other client: TLS to port 443 with the
broker's host name as SNI. Credentials come from AMQ_USER / AMQ_PASSWORD in the
environment and are never printed.

  AMQ_USER=... AMQ_PASSWORD=... python3 proto_stomp_mqtt.py [stomp|mqtt|both]
"""
import os, socket, ssl, struct, sys, time

HOST = os.environ.get("AMQ_HOST", "amq.apps.example.com")
PORT = int(os.environ.get("AMQ_PORT", "443"))
CA = os.environ.get("AMQ_CA", os.path.join(os.path.dirname(__file__), "..", "manifests", "gateway-cert.pem"))
USER = os.environ["AMQ_USER"]
PASS = os.environ["AMQ_PASSWORD"]


def connect():
    ctx = ssl.create_default_context(cafile=CA)
    raw = socket.create_connection((HOST, PORT), timeout=15)
    s = ctx.wrap_socket(raw, server_hostname=HOST)   # server_hostname = SNI
    s.settimeout(15)
    return s


def stomp():
    s = connect()

    def frame(cmd, headers, body=b""):
        out = cmd + "\n" + "".join("%s:%s\n" % kv for kv in headers) + "\n"
        s.sendall(out.encode() + body + b"\x00")

    def read_frame():
        buf = b""
        while b"\x00" not in buf:
            chunk = s.recv(4096)
            if not chunk:
                raise RuntimeError("connection closed by peer")
            buf += chunk
        return buf.split(b"\x00")[0].decode(errors="replace").lstrip("\n")

    frame("CONNECT", [("accept-version", "1.2"), ("host", HOST), ("login", USER),
                      ("passcode", PASS), ("heart-beat", "0,0")])
    f = read_frame()
    cmd = f.split("\n")[0]
    if cmd != "CONNECTED":
        raise RuntimeError("STOMP expected CONNECTED, got %s: %s" % (cmd, f.split("\n\n")[-1][:120]))
    ver = [l for l in f.split("\n") if l.startswith("version:")]
    frame("SUBSCRIBE", [("id", "0"), ("destination", "prototest.stomp"), ("ack", "auto")])
    body = ("stomp-%d" % time.time()).encode()
    frame("SEND", [("destination", "prototest.stomp"), ("content-type", "text/plain"),
                   ("content-length", str(len(body)))], body)
    f = read_frame()
    ok = f.startswith("MESSAGE") and f.endswith(body.decode())
    frame("DISCONNECT", [])
    s.close()
    print("STOMP  %s  (%s; sent and received '%s')" % ("OK" if ok else "FAILED", ver[0] if ver else "?", body.decode()))
    return ok


def mqtt():
    s = connect()

    def mstr(x):
        b = x.encode()
        return struct.pack("!H", len(b)) + b

    def pkt(first, payload):
        n, rl = len(payload), b""
        while True:
            d, n = n % 128, n // 128
            rl += bytes([d | (0x80 if n else 0)])
            if not n:
                break
        s.sendall(bytes([first]) + rl + payload)

    def read_pkt():
        first = s.recv(1)
        if not first:
            raise RuntimeError("connection closed by peer")
        mult, n = 1, 0
        while True:
            d = s.recv(1)[0]
            n += (d & 127) * mult
            mult *= 128
            if not d & 128:
                break
        data = b""
        while len(data) < n:
            data += s.recv(n - len(data))
        return first[0], data

    # MQTT 3.1.1 CONNECT: clean session, user name + password, keep-alive 30 s
    pkt(0x10, mstr("MQTT") + bytes([4, 0xC2]) + struct.pack("!H", 30)
        + mstr("prototest-%d" % os.getpid()) + mstr(USER) + mstr(PASS))
    t, d = read_pkt()
    if t != 0x20 or d[1] != 0:
        raise RuntimeError("MQTT CONNACK refused, return code %s" % (d[1] if len(d) > 1 else "?"))
    topic = "prototest/mqtt"
    pkt(0x82, struct.pack("!H", 1) + mstr(topic) + bytes([0]))          # SUBSCRIBE qos 0
    t, d = read_pkt()
    if t != 0x90:
        raise RuntimeError("MQTT expected SUBACK, got packet type 0x%02x" % t)
    body = ("mqtt-%d" % time.time()).encode()
    pkt(0x30, mstr(topic) + body)                                       # PUBLISH qos 0
    t, d = read_pkt()
    tl = struct.unpack("!H", d[:2])[0]
    ok = (t & 0xF0) == 0x30 and d[2:2 + tl].decode() == topic and d[2 + tl:] == body
    pkt(0xC0, b"")                                                      # PINGREQ
    t2, _ = read_pkt()
    ok = ok and t2 == 0xD0
    pkt(0xE0, b"")                                                      # DISCONNECT
    s.close()
    print("MQTT   %s  (3.1.1; published and received '%s', ping answered)" % ("OK" if ok else "FAILED", body.decode()))
    return ok


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "both"
    results = []
    for name, fn in (("stomp", stomp), ("mqtt", mqtt)):
        if which in (name, "both"):
            try:
                results.append(fn())
            except Exception as e:                       # report, keep going
                print("%-6s FAILED  %s: %s" % (name.upper(), type(e).__name__, e))
                results.append(False)
    sys.exit(0 if all(results) else 1)
