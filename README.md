# A message broker behind the service mesh (lab test)

A working test on a lab OpenShift cluster that answers one question:

> If a message broker has to follow the same mesh rules as HTTP applications
> (traffic in through a gateway in its own namespace, a VirtualService, and a
> sidecar with mTLS next to the workload), what changes because the traffic
> is one long-lived TCP connection and not a stream of short HTTP calls?

Built and measured 2026-12-08 with OpenShift 4.22, Service Mesh 3.5.1
(Istio 1.31.4) and AMQ Broker 7.14.2 (ActiveMQ Artemis).

## The short answer

It works, with the same objects an HTTP app uses. Seven things are different:

1. **Disconnects become visible.** Restarting a gateway pod, or editing the
   broker's own Gateway entry or VirtualService route, closes every open
   broker connection. For HTTP the same events are invisible. Clients must
   reconnect by themselves.
2. **The way in must be TLS with a server name (SNI).** An OpenShift Route
   carries non-HTTP traffic only as TLS passthrough on 443.
3. **The mesh sees bytes, not messages.** No retries, no per-message
   balancing, metrics or routing rules. The broker also loses the client's
   address: every client appears as `127.0.0.6`.
4. **Anything outside the mesh that talks to the broker needs an exception.**
   Here that was the AMQ operator on the management port.
5. **Clients must keep heartbeats on, and the gateway needs one of two
   changes.** When the broker's side of a connection closes first, a gateway
   that terminates TLS does not hang up on the client. It sends a TLS-level
   close notice that Java clients on TLS 1.3 ignore, and the client finds out
   only when its own traffic or heartbeats fail. After a broker crash that
   took 50 to 120 s, with the broker itself back in about 20 s. Capping the
   gateway at TLS 1.2, or passing TLS through to the broker, brings it under
   a second with no client change. See "Making the gateway hang up".
6. **Two brokers work, with three additions.** The brokers cluster through
   their sidecars on mesh mTLS and a crash then costs a client about 2.5 s.
   Core clients need `useTopologyForLoadBalancing=false`. The brokers'
   failure-detection port needs a Service of its own, and the broker
   sidecars' one-hour idle timer has to be turned off or that connection is
   gone after an hour. Red Hat's documents do not mention the idle-timer
   setting. See "Two brokers".
7. **A crash loses no confirmed message, but it can deliver one twice and
   out of order.** In eight crashes with messages flowing, none of 15,616
   confirmed messages was lost and three arrived twice, unmarked. A core
   client that reconnects through its library can also stall for 30 s. See
   "Messages in flight during a crash".

## How one connection travels

![connection path](docs/diagrams/connection-path.png)

## HTTP calls and a broker connection through the same gateway

![http vs tcp](docs/diagrams/http-vs-tcp.png)

## Which object does what, and who owns it

![mesh objects](docs/diagrams/mesh-objects.png)

## What cuts an open connection (measured)

![what cuts a connection](docs/diagrams/what-cuts-a-connection.png)

| Event | Open connections |
|---|---|
| istiod (control plane) restarted | survived |
| Another application's host added and removed on the same gateway port | survived |
| The broker's DestinationRule changed | survived |
| The broker's own Gateway entry changed (a TLS setting) | both cut, 45 s after the change |
| The broker's own VirtualService route changed | both cut, 45 s after the change |
| Gateway pods restarted (rolling) | each cut once, 9 to 18 s in |
| Broker pod restarted | cut; clients back about 25 s later |
| A pod outside the mesh connecting straight to the broker Service | reset by the sidecar (STRICT mTLS holds) |
| 14 hours with normal client heartbeats | survived on one connection each; 5,005 of 5,005 messages delivered |
| A fully silent connection (client heartbeats off) | cut after exactly 1 hour, 10 times out of 12 |
| The same, the other 2 times out of 12 | broker side cut after 1 hour, but the client was left holding a dead connection for a second hour |
| Broker side closed first, client with default heartbeats | client found out 40 to 56 s later |
| Broker pod restarted again, five clients including one with heartbeats off | all noticed within 3 s; reconnected 32 to 35 s after the delete |
| Broker process killed (crash), default heartbeats | broker back in 14 to 24 s; clients found out 48 to 118 s after the kill |
| Broker process killed (crash), heartbeats off | client never found out |
| Broker process killed (crash), core client with heartbeat settings of 10 s / 20 s, 5 s / 10 s, 2 s / 4 s | found out in 33 to 40 s, 14 to 20 s, 7 s |

### Idle connections

Neither the gateway nor the sidecar sets an idle timeout for the broker's TCP
route, which leaves Envoy's default of 1 hour. The OpenShift router's tunnel
timeout is also 1 hour. Normal clients send heartbeats (the core client pings
every 30 s, AMQP exchanges empty frames), so they never go idle.

(Since 2026-12-10 the broker's sidecar has its idle timer turned off, see
"Two brokers". Everything in this section was measured before that.)

`manifests/07-silent-client.yaml` runs a consumer with heartbeats switched
off to measure what happens to a truly silent connection.

**Result:** the silent connection was closed after exactly one hour
(3,600,172 ms in the gateway's log, 3,600,171 ms in the sidecar's). Gateway,
sidecar and router all have the same 1 hour limit, so the logs do not show
which of them acted first. Over the same hour the two clients that send
heartbeats each kept a single connection, and all 364 messages sent were
delivered.

**Followed overnight (12 cycles, 2026-12-08 21:42 to 2026-12-09 11:43 UTC):**
ten cycles ended after one hour as above. In the other two the client's
connection lasted two hours (7,200,231 ms and 7,200,152 ms in the gateway's
log) while the sidecar's log shows the broker side closed at one hour. During
the second hour of one of them, checked live:

- the client's socket was still established,
- the gateway still held the client's side open, with no connection behind it,
- the broker listed no consumer on the queue.

A message sent to that queue in that hour would have sat undelivered. The
gateway and the sidecar run the same one-hour timer. When the gateway's fires
first it closes both sides. In these two cycles the sidecar's fired first (by
milliseconds), and the gateway kept the client's side while its own timer ran a
second hour. The next section shows why.

So: a client with heartbeats on is unaffected, and its heartbeats are also
what tell it that a connection has died behind the gateway. A client or
bridge that turns them off, or sits behind something that swallows them,
loses its connection after an hour of silence. The limit can be raised per route
(`connectionPool.tcp.idleTimeout` in the DestinationRule, plus the router's
tunnel timeout annotation on the Route). Both settings exist; neither was
changed or tested here. The sidecar's own inbound limit is a separate
setting: a Sidecar object with `inboundConnectionPool.tcp.idleTimeout` was
tried and did not change it (it only set an HTTP timeout); an EnvoyFilter did.

### When the broker side closes first

Tested 2026-12-09 with `manifests/08-heartbeat-test.yaml`, which gives the
sidecar a 20 s idle timeout so it always closes before the gateway does. That
reproduces the dead connection on demand.

What the gateway does, from its debug log: when the sidecar closes, the
gateway sends the client a TLS close notice (`close_notify`) and then keeps
the TCP connection open, waiting for the client to close its side. The Java
clients used here do not act on that notice. The client's next data is
accepted, and the one after that fails with a broken pipe on the gateway's
dead connection to the sidecar; only then does the gateway close the client.

| Client | When it learned the broker side was gone |
|---|---|
| Core, heartbeats off | never during the test; still unaware when stopped (and up to 1 hour in the overnight run) |
| Core, default heartbeats, quiet queue | 40 s later, every cycle: on its second ping |
| Core consumer receiving a message every 10 s | 56 s later |
| AMQP producer sending every 10 s | 25 s later |
| Core, heartbeats off, JVM option `-Djdk.tls.acknowledgeCloseNotify=true` | at once (under 0.1 s), every cycle |

So heartbeats do detect it, within about two heartbeat intervals, which for
the core client's defaults (ping every 30 s, give up after 60 s) is up to a
minute. During that time the broker has no consumer for that client. Shorter
`clientFailureCheckPeriod` and `connectionTTL` values shorten it (measured
below, under "Shorter heartbeat settings"). The JVM option
removes the wait for Java clients: Java then answers the close notice and the
gateway finishes closing. Other client libraries were not tested.

A clean broker restart is a different case. With the 20 s timeout removed,
deleting the broker pod was noticed by every client within 3 s, including the
one with heartbeats off, and all were reconnected 32 to 35 s after the delete.

### A broker crash

Tested twice on 2026-12-09: the broker's Java process was killed with
`kill -9` from the node. The pod and its sidecar stayed up, and the container
restarted in place. The broker accepted connections again 14 to 24 s after
the kill.

| Client | Run 1 | Run 2 |
|---|---|---|
| Core, heartbeats off, JVM option `-Djdk.tls.acknowledgeCloseNotify=true` | 0.05 s | 0.1 s |
| AMQP producer sending every 10 s | 48 s | 59 s |
| Core consumer, default heartbeats, was receiving a message every 10 s | 78 s | 104 s |
| Core consumer, default heartbeats, quiet queue | 118 s | 83 s |
| Core, heartbeats off | never (still unaware when stopped, about 3 minutes later) | never (same) |

Times are from the kill to the moment the client's connection closed. Only
the first client was back as soon as the broker was; the others stayed on a
dead connection for one to two minutes while the broker was already up again.

What the logs show:

- The gateway learned of the crash within 0.1 s and sent every client the TLS
  close notice at once. So the delay is entirely the client not acting on
  that notice.
- The core clients were not closed by the gateway here; in run 2's debug log
  each closed its own connection. The times fit the client checking once per
  `connectionTTL` (60 s by default) for any data from the broker, which means
  noticing 60 to 120 s after the last data. All four measurements fall in
  that range.
- A crash leaves two hops holding half-open connections (sidecar and
  gateway), so the gateway needs more client writes before it hangs up than
  in the test above. For the AMQP producer it did so on the fourth write
  after the kill. The message it sent 5 s after the kill went nowhere, and it
  sent no further messages before the connection closed.

So a crash is the worst case for Java clients with default settings: the
broker is back in about 20 s, and the clients take 50 to 120 s to find out.
The same JVM option brings that down to the broker's own restart time.

### Shorter heartbeat settings

Tested 2026-12-09 with `manifests/09-heartbeat-settings.yaml`: the same quiet
core consumer four times, each with different `clientFailureCheckPeriod` and
`connectionTTL` values on its connection URL, and the broker crashed three
times as above. Time from the kill to the client noticing:

| `clientFailureCheckPeriod` / `connectionTTL` | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| 30 s / 60 s (the defaults) | 99 s | 93 s | 80 s |
| 10 s / 20 s | 39 s | 33 s | 40 s |
| 5 s / 10 s | 20 s | 14 s | 18 s |
| 2 s / 4 s | 7 s | 7 s | 0.4 s |

- **The time to notice follows `connectionTTL`:** every value but one lies
  between one and two times the TTL. In run 3's debug log (the one
  examined) the gateway did not close these connections; each client closed
  its own.
- **The 0.4 s value** is a connection the proxies closed outright at the
  kill and did not leave half-open. Why that one was treated differently
  was not established.
- **No false disconnects:** none of the four settings dropped a connection
  outside the three crashes, over about 15 minutes with an idle broker. Load,
  long garbage-collection pauses and a slow network were not tested, and
  those are where a 4 s limit would be at risk.
- **Reconnecting is then limited by the broker.** With 2 s / 4 s the client
  was connected again 15 s after the first kill, which is the broker's own
  restart time. In runs 2 and 3 Kubernetes delayed the restart because the
  container had been killed repeatedly (28 s and 38 s), so those reconnect
  times say nothing about the settings.

`connectionTTL` set by the client is also how long the broker waits before it
drops that client, so both sides get the shorter limit. That is from the
Artemis documentation, not measured here.

## Making the gateway hang up (mesh-side fix, supported settings only)

Tested 2026-12-09 by crashing the broker (`kill -9` of its Java process) with
clients on their default settings and no JVM option.

The proxy cannot simply be told to close. Envoy 1.39 (in Service Mesh 3.5.1)
has no tcp_proxy option or runtime flag for it; the behaviour is by design
since 2018, and the upstream change that would add an option
(envoyproxy/envoy pull request 49708) is open and unreleased. Changing proxy
internals would need an EnvoyFilter, which Red Hat does not support. Two
settings that are supported both work:

| Way in | Core, heartbeats off | Core, default heartbeats | AMQP producer |
|---|---|---|---|
| Gateway terminates TLS, TLS 1.3 (as first built) | never | 78 to 118 s | 48 to 59 s |
| **A.** Gateway terminates TLS, capped at TLS 1.2 | 0.5 s, 0.5 s | 0.5 s, 0.4 s | 4 s, 6 s |
| **B.** Gateway passes TLS through, broker terminates it (TLS 1.3) | 0.5 s | not run | not run |

Times are from the kill to the client's connection ending. A was run twice,
B once.

**A. Cap the gateway's listener at TLS 1.2.** One line on the Gateway object:
`tls.maxProtocolVersion: TLSV1_2` (`manifests/05-gateway.yaml`). On TLS 1.2
Java always answers a close notice and closes; only on TLS 1.3 does it ignore
one unless `jdk.tls.acknowledgeCloseNotify` is set. Checked from both ends:
a client limited to TLS 1.2 against the uncapped gateway noticed a crash in
0.5 s, while a TLS 1.3 client next to it had still not noticed 75 s later. Cost: clients of this
listener cannot use TLS 1.3.

**B. TLS passthrough.** The gateway reads only the server name and forwards
the encrypted stream; the broker terminates TLS on its own listener
(`manifests/10-passthrough.yaml`, plus a second acceptor in
`manifests/03-broker.yaml`). The gateway's client side is then plain TCP, so
its close is a real TCP close that any client sees. TLS 1.3 stays available.
Costs: the client-facing certificate lives on the broker and not on the
gateway, and traffic is encrypted twice between gateway and sidecar. The
gateway is still in its own namespace, a VirtualService still routes (a `tls`
route in place of `tcp`), and gateway to sidecar is still mesh mTLS.

Both are deployed side by side in the lab: A on `amq.apps.example.com`,
B on `amq-pt.apps.example.com`. **Every result in the sections below
was measured before A was applied**, with the gateway offering TLS 1.3.

Not tested for either: clients that are not Java, and the idle-timeout and
drain cases (same close notice, so the same result is expected).

### What Red Hat supports

Checked against the OpenShift Service Mesh 3.5 feature support tables and the
AMQ Broker 7.14 documentation on 2026-12-09.

| Used here | Status |
|---|---|
| Gateway, VirtualService, DestinationRule; TCP and TLS protocols | GA |
| Gateway injection; TLS termination and SNI in gateways | GA |
| Connection pool settings (DestinationRule) | GA |
| PeerAuthentication, mesh mTLS, discovery selectors | GA |
| `maxProtocolVersion` and `PASSTHROUGH` | standard fields of the GA Gateway API; the tables have no row per field |
| AMQ Broker acceptor with TLS from a PEM secret | documented since AMQ Broker 7.12 |
| Clustered brokers (`deploymentPlan.size` above 1) | documented (AMQ Broker 7.14 deployment guide, "Deploy clustered brokers") |
| `useTopologyForLoadBalancing=false` on core clients | Red Hat's documented setting for clients outside the cluster (same guide, "Unsupported features") |
| The extra Service for port 7900 | an ordinary Kubernetes Service, no mesh exception; the AMQ documentation does not mention it |
| `ISTIO_META_IDLE_TIMEOUT` in the broker pods' `proxy.istio.io/config` annotation | the annotation is the per-pod form of ProxyConfig (GA); the key is an Istio setting that no Red Hat document found mentions. **Ask Red Hat** |
| `jdk.tls.acknowledgeCloseNotify` (client-side alternative) | documented JDK property since JDK 11 |
| `reconnectAttempts`, `retryInterval`, `callTimeout` on the core client URL; `failover:` addresses for the AMQP client | documented client options (AMQ Core Protocol JMS and Qpid JMS client guides); not re-checked page by page |
| EnvoyFilter | **not supported** ("Developer Preview"; "not supported, except where explicitly documented") |
| ProxyConfig `runtimeValues` | ProxyConfig is GA, but upstream Istio calls this field unsupported, and no flag exists for this anyway |

- **EnvoyFilter appears in this repo only in `manifests/08-heartbeat-test.yaml`,**
  as a way to provoke a fault during testing. It is not deployed and is not
  part of the setup.
- **AMQ Broker behind a service mesh:** no statement was found either way in
  the AMQ Broker supported-configurations article, the 7.14 deployment guide
  or the 7.12 to 7.14 release notes. Whether Red Hat supports a broker with a
  sidecar is a question to put to Red Hat directly.
- Killing the broker process is fault injection for the test, not
  configuration.

Sources: https://docs.redhat.com/en/documentation/red_hat_openshift_service_mesh/3.5/html/release_notes/ossm-release-notes-feature-support-tables
and https://docs.redhat.com/en/documentation/red_hat_amq_broker/7.14/html-single/deploying_amq_broker_on_openshift/index

## Two brokers

Measured 2026-12-09 with `deploymentPlan.size: 2`: two active brokers that
form one cluster, which is what the operator builds when the size is above 1.
Both gateway fixes from the previous section were in place. A leader-follower
pair (one active broker and a standby on a shared database or shared storage)
is a different layout and was not tested. The pictures above still show one
broker; with two, the gateway picks one broker for each new connection.

### What worked with no extra mesh object

- **The brokers found each other and linked up through their sidecars.** The
  broker-to-broker link runs on mesh mTLS like any other in-mesh traffic (the
  receiving sidecar logs the mesh server name
  `outbound_.61616_._.broker-hdls-svc...`). `artemis check cluster` passes on
  both brokers.
- **Messages cross between brokers.** 200 messages produced on one broker,
  with the only consumer on the other: all 200 arrived.
- **The gateway spreads new connections evenly.** 10 connections landed 5 and
  5, 20 landed 10 and 10, 40 landed 19 and 21 (`tests/spread.py`).
- **A crash now costs a client about 2.5 s.** In six crashes the core clients
  on the crashed broker noticed in 0.4 to 0.7 s, retried 2 s later (their own retry delay) and the
  first attempt landed on the surviving broker every time. With one broker
  they had to wait 14 to 24 s for it to come back. The AMQP producer noticed
  after 3 to 9 s, as before.

### Three things that need attention

**1. Core clients need `useTopologyForLoadBalancing=false`.** A clustered
broker sends core clients a list of every broker's internal pod name, and the
client uses that list for its next connections. Those names are not reachable
through the gateway. Measured with `tests/TopologyTest.java`, six connections
from one connection factory:

| Client URL | Connections that worked |
|---|---|
| defaults | 1 of 6 (the first; one of the failures hung for 30 s) |
| `&useTopologyForLoadBalancing=false` | 6 of 6 |

This is Red Hat's documented setting for clients outside the cluster, and
every core client in this repo now has it. The matching setting for Qpid JMS
clients that use a `failover:` address is
`failover.amqpOpenServerListAction=IGNORE` (not needed by the AMQP client
here, which has no `failover:` address, and not tested).

**2. The brokers' failure-detection port needs its own Service.** The brokers
watch each other with JGroups. The operator's headless Service names the
JGroups port 7800, so the sidecars carry it on mTLS. It does not name port
7900, where each broker listens so the other one learns at once that it died.
A port no Service names leaves the sidecar in plain text, and the receiving
sidecar refuses plain text under STRICT mTLS (`filter_chain_not_found` in its
log). `manifests/11-two-brokers.yaml` adds a headless Service that names the
port. Crashing the broker the other one had joined:

| | Without the Service (3 runs) | With the Service (2 runs) |
|---|---|---|
| Replacement waits to rejoin | 21 s (`too many JOIN attempts (10): becoming singleton`) | no wait |
| Killed once more by its liveness probe | 2 of 3 runs | never |
| Crashed broker serving again after | 36, 38, 30 s | 9, 9 s |
| Link between the brokers back after | 63, 63, 32 s | 15, 15 s |

The third run without the Service was a control: the Service was removed
again and the wait came back. Crashing the other broker without the Service
(one run) showed no wait: back in 12 s. The explanation that fits is that
the survivor still lists the dead broker as the group's coordinator until a
40 s timeout, so the replacement asks a dead member for admission. That part
is inferred from the logs, not seen directly.

The sidecars also refuse about 20 connections a minute per broker on ports
7801 to 7810. That is JGroups probing a port range where nothing listens.
It is noise, not a fault.

**Correction, 2026-12-10: the Service alone holds for one hour.** The
failure-detection connection carries no traffic, so the sidecars' one-hour
idle timer closed it (3,600,076 ms in both sidecars' logs) and the brokers
did not open it again. Seventeen hours later it was still gone. From that
point the cluster is back in the "without the Service" column. Both runs in
the "with the Service" column were made within minutes of the connection
being opened.

The fix turns that idle timer off on the broker sidecars, with a
pod annotation set through the broker resource (`manifests/03-broker.yaml`):

    proxy.istio.io/config: '{"proxyMetadata":{"ISTIO_META_IDLE_TIMEOUT":"0s"}}'

- **Confirmed in the sidecar's configuration:** every TCP proxy in the broker
  sidecars, inbound and outbound, now has an idle timeout of 0 s (off).
- **The connection now outlives the hour:** with both brokers left alone, the
  connection opened at 16:45:53 UTC was still open at 17:53, 67 minutes
  later, and neither sidecar had logged it closing. The lead broker was then
  crashed: one restart, no liveness kill, serving again after 7.8 s, cluster
  link back after 15.4 s. That is the "with the Service" result, this time on
  a connection older than the idle timer. One run.
- **Side effect:** the broker's sidecar no longer closes an idle client
  connection after an hour either. The gateway and the router still do.
- **Support:** the annotation is the per-pod form of ProxyConfig, which is GA.
  The key itself is an Istio setting and no Red Hat document was found that
  mentions it. Ask Red Hat before relying on it.
- **Not tested as an alternative:** a longer start-up allowance for the
  broker (`startupProbe` or `livenessProbe` in the broker resource), so that
  a 21 s wait to rejoin does not get it killed. That would leave a crash of
  the lead broker at about 30 s instead of 9 s.

**3. Connections do not move back, and messages on a crashed broker wait.**

- After a crash every client sat on the surviving broker and stayed there
  when the other came back. The mesh balances connections, not load: a
  returned broker stays empty until clients reconnect for some other reason.
- 50 messages were parked on a broker with no consumer, then it was crashed.
  A consumer on the other broker got them 64 s later, once the crashed broker
  was back and the link between the brokers had re-formed (that run had no
  failure-detection Service; with it the link was back in 15 s). The second
  broker shortens how long clients are without a connection. It does not make
  the messages on a dead broker available.

### Not covered

- Both broker pods run on the same node here. A real setup spreads them
  (the broker's `affinity` settings); the loss of a node was not tested.
- Going from two brokers back to one (message migration).

## Messages in flight during a crash

Measured 2026-12-10 with two brokers and both gateway fixes in place.
`tests/FlightTest.java` sends persistent messages numbered 0, 1, 2, ... at 20
a second through the gateway, and a second process receives them. The
producer waits for the broker's confirmation of every message and repeats a
failed send with the same number. The consumer acknowledges automatically.
About 20 s into each run one broker's process is killed. A run is about
1,950 messages over 100 s.

| Client | Reconnect done by | On the crashed broker | Confirmed | Lost | Duplicates | Out of order | Longest pause, send / receive |
|---|---|---|---|---|---|---|---|
| core | library | producer and consumer | 1,977 | 0 | 0 | 0 | 0.5 / 0.5 s |
| core | library | producer | 1,949 | 0 | 0 | 0 | 1.7 / 1.6 s |
| core | library | consumer | 1,963 | 0 | 1 | 209 | 0.5 / 30.9 s |
| AMQP | library | producer and consumer | 1,954 | 0 | 0 | 0 | 1.1 / 1.1 s |
| AMQP | library | producer | 1,962 | 0 | 0 | 0 | 1.0 / 1.0 s |
| AMQP | library | consumer | 1,966 | 0 | 1 | 29 | 0.5 / 1.6 s |
| core | application | producer and consumer | 1,948 | 0 | 0 | 0 | 1.2 / 1.2 s |
| AMQP | application | producer and consumer | 1,897 | 0 | 1 | 0 | 0.9 / 0.9 s |

"Library" is the client's own reconnect: `reconnectAttempts=-1` on the core
URL, a `failover:` address for AMQP. "Application" means the program drops
the connection on any error and opens a new one.

- **Nothing confirmed was lost:** 15,616 messages over eight crashes.
- **Duplicates happen, and they are not marked.** Three in eight runs, none
  with `JMSRedelivered` set. Two kinds were seen:
  - Consumer side (two runs): the message being acknowledged as the broker
    died came again once that broker was back.
  - Producer side (one run): a send was in progress at the kill and failed.
    The program repeated it, and the repeat went to the other broker. The
    crashed broker had already stored the first copy, which arrived 8.9 s
    later when it was back.

  A consumer must cope with seeing a message twice. The broker's duplicate
  detection was not tested; note that the repeat lands on a different broker.
- **A send in progress at the kill fails in the program** with the core
  client (three of three runs with the producer on the crashed broker), and
  the program has to repeat it. With the AMQP `failover:` address the library
  dealt with it and the program saw no error (two runs).
- **Order is lost when only the consumer was on the crashed broker.**
  Messages sent before the consumer was back on the surviving broker were
  routed toward the crashed one. They arrived after the link between the
  brokers returned: 29 messages, up to 15.4 s late (AMQP run). In the core
  run it was 577 messages, up to 30.9 s late, because of the stall below.

### The first second after a crash

For about a second after a crash the gateway still sends new connections to
the crashed broker. Its sidecar is alive and accepts them, and the news that
the broker behind it is gone takes that long to reach the gateway. Those
connections are closed at once, empty: 8 or 9 per crash in four runs, between
0.09 and 1.37 s after the kill. The gateway prefers the broker with the
fewest connections, which is the crashed one, so reconnecting clients are
sent there first.

What a reconnecting client makes of that, measured with
`tests/ReconnectTest.java` (24 connections per crash, each checked four times
a second; an immediate reconnect reads as about 2 s):

| Client, library reconnect | Connections that had to reconnect | Unusable for |
|---|---|---|
| core, defaults | 10 | 3 for 2.5 s, 7 for 31.6 to 32.7 s |
| core, `retryInterval=2000` | 3 | all 3 for 32.6 s |
| core, `callTimeout=5000` | 5 | 2 for 2.5 s, 3 for 6.2 to 6.3 s |
| core, through the passthrough listener (option B) | 6 | 1.7 to 2.5 s |
| AMQP, `failover:` address | 4 | 1.5 to 2.1 s |

- **The core client can stall for its call timeout, 30 s by default.** The
  gateway terminates TLS, so the client's TLS handshake succeeds before the
  gateway finds the broker dead. The client then treats the connection as
  good, sends its first request and waits for an answer that never comes.
  When the gateway closed during the handshake instead, the client retried
  at once (the 2.5 s cases). The part inside the client is inferred from its
  behaviour, not confirmed in its code.
- **A longer retry interval does not help.** The first retry is immediate.
- **A shorter call timeout bounds the stall** to that time. It also makes
  every other blocking call, such as a slow confirmed send, fail after that
  time.
- **Through the passthrough listener there was no stall** (6 of 6). There the
  handshake is with the broker itself, so it fails when the broker is dead
  and the client retries.
- **The AMQP client retried every time** and was back in about 2 s. In an
  earlier run of the same test that recorded only the library's own events,
  four more AMQP connections were restored 0.4 to 1.1 s after the kill.
- **A program that opens a new connection itself** got an immediate error
  (`Cannot connect to server(s)`) and was back in 1.2 s (one run).
- The test clients in "Two brokers" always reached the surviving broker at
  the first attempt because they wait 2 s before reconnecting, by which time
  the gateway no longer lists the crashed broker.

No mesh setting was found or tested that stops the gateway sending to the
crashed broker during that second.

## Protocols

The broker has one listener on 61616 that accepts every protocol, and the
mesh carries all of them as the same byte stream. Each of these did a real
send and receive through the full path (route, gateway, sidecar, broker) on
2026-12-09:

| Protocol | Client used | Result |
|---|---|---|
| Core (Artemis native) | `artemis consumer`, running since 2026-12-08 | works |
| AMQP 1.0 | `artemis producer --protocol amqp`, running since 2026-12-08 | works |
| OpenWire (ActiveMQ classic) | `tests/OpenWireTest.java`, ActiveMQ 5 client from the broker image | works |
| STOMP 1.2 | `tests/proto_stomp_mqtt.py`, from a laptop outside the cluster | works |
| MQTT 3.1.1 | `tests/proto_stomp_mqtt.py`, from a laptop outside the cluster | works |
| HornetQ (legacy) | none available | not tested |

Not tested: MQTT 5, and STOMP or MQTT over WebSockets.

What every protocol's client has to do is the same: open TLS to port 443 and
send the broker's host name as SNI. A client that cannot send SNI cannot be
routed. The old ActiveMQ 5.11 client logs an error on Java 17 while trying to
set the host name, then sends SNI anyway and connects;
`--add-opens java.base/sun.security.ssl=ALL-UNNAMED` silences it.

The broker image ships that ActiveMQ client without one small jar it needs
(JSR-77 statistics interfaces). `tests/j2ee-stubs/` holds stand-ins so the
test can run; a real OpenWire application brings its own client and does not
need them.

## Other findings

- **Operator and strict mTLS.** The AMQ operator is not in the mesh. It
  manages the broker over Jolokia on port 8161, and under mesh-wide STRICT
  mTLS the sidecar reset those calls (`BrokerPropertiesApplied=Unknown ...
  connection reset by peer`). Fixed by making port 8161 PERMISSIVE for the
  broker pod only. The alternative is to give the operator a sidecar.
- **Neither hop uses the Service's cluster IP.** The router's backend for the
  Route lists the two gateway pod addresses and connects to them directly.
  The gateway's proxy likewise connects straight to the broker pod's address.
  The Services are only how each side finds those pod addresses.
- **All of one client address's connections land on one gateway pod.** The
  router balances a passthrough route by source address (`balance source`).
  Clients behind one address, such as a NAT, share a gateway pod.
- **Port names matter.** The mesh decides the protocol from the Service port
  name. The broker has its own Service (`broker-tcp`) with a port named
  `tcp-all`, so the proxies treat it as a byte stream and do not guess.
- **Sidecar start and stop order.** The sidecar is injected as a native
  sidecar (an init container that keeps running), so it is up before the
  broker starts and still up while the broker shuts down. No extra settings
  were needed.
- **The broker listens on the pod's host name, not localhost.** In-pod
  commands must use `$(hostname -f)`.
- **Client truststores.** The core client accepted the gateway certificate
  as a PEM file. The AMQP JMS client did not and needed a PKCS12 truststore.
- **`oc patch gateway ...` hits the wrong kind** on a cluster that also has
  the Kubernetes Gateway API. Use `gateways.networking.istio.io`.

## Not tested here

Stated from general Istio behaviour, not measured in this test:

- Authorization policies for TCP can match only identity, namespace, address
  and port.
- A leader-follower broker pair, and the loss of a whole node.
- Mesh certificate rotation while connections are open.
- Service Mesh 2.x. The Gateway, VirtualService, DestinationRule and
  PeerAuthentication objects are the same; installation and how gateway pods
  are deployed differ.

## What is deployed

| File | What |
|---|---|
| `manifests/01-operators.yaml` | Service Mesh 3 and AMQ Broker operators |
| `manifests/02-mesh.yaml` | Control plane, CNI, mesh-wide STRICT mTLS. The mesh only sees namespaces labelled `istio-discovery=enabled` |
| `manifests/03-broker.yaml` | Two clustered brokers, each with a sidecar (namespace `amq-mesh`), and the `broker-tcp` Service |
| `manifests/04-broker-mesh-policy.yaml` | The 8161 exception and the DestinationRule |
| `manifests/05-gateway.yaml` | Gateway pods, Service, passthrough Route, Gateway, VirtualService (gateway in namespace `mesh-ingress`) |
| `manifests/06-clients.yaml` | A core consumer and an AMQP producer outside the mesh (namespace `amq-client`) |
| `manifests/07-silent-client.yaml` | The idle-test consumer |
| `manifests/08-heartbeat-test.yaml` | Test only, not left deployed: a 20 s sidecar idle timeout and two extra clients, for "When the broker side closes first" |
| `manifests/09-heartbeat-settings.yaml` | Test only, not left deployed: four core consumers with different heartbeat settings |
| `manifests/10-passthrough.yaml` | The passthrough way in (option B): Service, DestinationRule, Gateway, VirtualService, Route and a test client |
| `manifests/11-two-brokers.yaml` | The Service that names the brokers' failure-detection port 7900 |
| `manifests/12-flight-test.yaml` | Test only, not left deployed: the pod the in-flight tests run from |
| `manifests/broker-cert.pem` | Not included. The broker's certificate for the passthrough listener goes here |
| `manifests/gateway-cert.pem` | Not included. Your gateway's certificate goes here; the commands below create it |
| `check.sh` | Prints every connect and disconnect the test clients logged |
| `tests/proto_stomp_mqtt.py` | STOMP and MQTT round trips through the gateway, no client library needed |
| `tests/OpenWireTest.java`, `tests/run_openwire.sh` | OpenWire round trip, compiled and run inside a client pod |
| `tests/spread.py` | Opens N connections through the gateway and holds them, to see how they spread over the brokers |
| `tests/FlightTest.java`, `tests/flight_run.sh`, `tests/flight_report.py` | Numbered messages through the gateway during a crash, and the script that counts lost, duplicated and late ones |
| `tests/ReconnectTest.java` | Many reconnecting connections at once, to time how long each is unusable after a crash |
| `tests/TopologyTest.java`, `tests/run_topology.sh` | Several connections from one core connection factory, with and without `useTopologyForLoadBalancing=false` |

Applied by hand with `oc apply`, as cluster admin.

### Things that are not in a file

No password or private key is in this repo.

- **Broker credentials** are generated by the operator into the Secret
  `broker-credentials-secret` (`amq-mesh`). The clients use a copy of the two
  client keys in the Secret `broker-credentials` (`amq-client`).
- **Gateway certificate**: a self-signed pair made with `openssl`, stored as
  the Secret `amq-gateway-tls` (`mesh-ingress`). The private key was deleted
  after the Secret was created.
- **ConfigMap `gateway-cert`** (`amq-client`) holds `gateway-cert.pem` for
  the clients to trust.
- **For the passthrough way in:** the Secret `tls-ptls` (`amq-mesh`) holds the
  broker's certificate and key, made the same way as the gateway's, and the
  ConfigMap `broker-cert` (`amq-client`) holds `broker-cert.pem`. The private
  key was deleted after the Secret was created.

To rebuild from scratch: apply `01` and wait for both operators, apply `02`,
`03`, `04`, `05`, create the three objects above, then apply `06` and `07`.
For the passthrough way in and the second broker also apply `10` and `11`.

Commands of this form create the three objects (replace the host name with
the one in your Route and Gateway):

    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
      -keyout gateway.key -out manifests/gateway-cert.pem \
      -subj "/CN=amq.apps.example.com" \
      -addext "subjectAltName=DNS:amq.apps.example.com"
    oc create secret tls amq-gateway-tls -n mesh-ingress \
      --cert=manifests/gateway-cert.pem --key=gateway.key
    rm gateway.key
    oc create configmap gateway-cert -n amq-client \
      --from-file=gateway-cert.pem=manifests/gateway-cert.pem
    oc extract secret/broker-credentials-secret -n amq-mesh \
      --keys=AMQ_USER,AMQ_PASSWORD --to=creds
    oc create secret generic broker-credentials -n amq-client --from-file=creds
    rm -r creds

## Diagrams

The pictures are generated, so they can be reviewed as a diff and redrawn
when the setup changes:

    cd docs/diagrams && for g in gen_*.py; do python3 "$g"; done

They are PNG so they display anywhere. `rsvg-convert` does the rendering.

## Remove everything

    oc delete -f manifests/11-two-brokers.yaml -f manifests/10-passthrough.yaml -f manifests/07-silent-client.yaml -f manifests/06-clients.yaml -f manifests/05-gateway.yaml -f manifests/04-broker-mesh-policy.yaml -f manifests/03-broker.yaml
    oc delete pvc --all -n amq-mesh
    oc delete -f manifests/02-mesh.yaml
    oc delete sub servicemeshoperator3 -n openshift-operators
    oc delete csv -n openshift-operators -l operators.coreos.com/servicemeshoperator3.openshift-operators
    oc delete ns amq-mesh amq-client mesh-ingress istio-system istio-cni
