#!/usr/bin/env python3
"""Counts for one FlightTest run.

  flight_report.py <produce log> <consume log> [kill time as epoch ms]

Every number the producer got a confirmation for must reach the consumer.
  lost       confirmed by the broker, never received
  duplicate  received more than once
  late       received after a higher number (order broken)
"""
import sys, collections

def read(path):
    rows = []
    for line in open(path, errors="replace"):
        f = line.rstrip("\n").split(" ", 2)
        if len(f) >= 2 and f[0].isdigit():
            rows.append((int(f[0]), f[1], f[2] if len(f) > 2 else ""))
    return rows

prod, cons = read(sys.argv[1]), read(sys.argv[2])
kill = int(sys.argv[3]) if len(sys.argv) > 3 else None

sent = {}            # n -> (time confirmed, ms the send took, tries)
fails = collections.Counter()
for t, k, rest in prod:
    if k == "S":
        n, ms, tries = rest.split()
        sent[int(n)] = (t, int(ms), int(tries))
    elif k == "F":
        fails[rest.split(" ", 1)[1].split(":")[0]] += 1
got = collections.defaultdict(list)   # n -> [(time, redelivered flag)]
order = []
for t, k, rest in cons:
    if k == "R":
        n, red, _ = rest.split()
        got[int(n)].append((t, red == "1"))
        order.append((t, int(n)))

lost = sorted(n for n in sent if n not in got)
dups = sorted(n for n in got if len(got[n]) > 1)
extra = sum(len(got[n]) - 1 for n in dups)
flagged = sum(1 for n in dups for (_, red) in got[n][1:] if red)
resent = sorted(n for n, v in sent.items() if v[2] > 1)
late, top = 0, -1
seen = set()
for t, n in order:
    if n in seen:
        continue
    seen.add(n)
    if n < top:
        late += 1
    top = max(top, n)

def gap(times):
    best = (0, None)
    for a, b in zip(times, times[1:]):
        if b - a > best[0]:
            best = (b - a, a)
    return best

print("confirmed sends      %d (numbers 0..%d)" % (len(sent), max(sent) if sent else -1))
print("failed send calls    %d %s" % (sum(fails.values()), dict(fails) if fails else ""))
print("numbers sent twice+  %d %s" % (len(resent), resent[:8]))
print("received             %d, distinct %d" % (len(order), len(got)))
print("LOST                 %d %s" % (len(lost), lost[:10]))
print("DUPLICATES           %d extra copies of %d numbers %s (%d flagged redelivered)" % (extra, len(dups), dups[:10], flagged))
print("received out of order %d" % late)
pc = [t for t, k, _ in prod if k == "C"]; cc = [t for t, k, _ in cons if k == "C"]
print("connections opened   producer %d, consumer %d" % (len(pc), len(cc)))
st = sorted(v[0] for v in sent.values()); rt = [t for t, _ in order]
g, at = gap(st)
print("longest send pause   %.1f s%s" % (g / 1000, (" (starting %.1f s after the kill)" % ((at - kill) / 1000)) if kill and at else ""))
g, at = gap(rt)
print("longest receive pause %.1f s%s" % (g / 1000, (" (starting %.1f s after the kill)" % ((at - kill) / 1000)) if kill and at else ""))
if kill:
    before = [n for n, v in sent.items() if v[0] <= kill and n in got]
    if before:
        last = max(min(t for t, _ in got[n]) for n in before)
        print("everything confirmed before the kill had arrived %.1f s after it" % ((last - kill) / 1000))
    waits = [(min(t for t, _ in got[n]) - sent[n][0]) / 1000 for n in sent if n in got]
    slow = sum(1 for w in waits if w > 2)
    print("messages that took over 2 s from confirmed to received: %d (longest %.1f s)" % (slow, max(waits) if waits else 0))
