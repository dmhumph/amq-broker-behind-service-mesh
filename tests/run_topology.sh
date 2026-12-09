#!/bin/sh
# Copies TopologyTest.java into a client pod, compiles it there and runs it
# twice through the gateway: with the client's defaults, then with
# useTopologyForLoadBalancing=false. Usage: OC_ARGS="..." ./run_topology.sh [connections]
set -e
cd "$(dirname "$0")"
N="${1:-6}"
POD="deploy/consumer-core"   # outside the mesh, has the gateway certificate in /certs
URL='tcp://amq.apps.example.com:443?sslEnabled=true&sniHost=amq.apps.example.com&trustStoreType=PEM&trustStorePath=/certs/gateway-cert.pem&verifyHost=true'
oc $OC_ARGS exec -i -n amq-client $POD -- sh -c 'rm -rf /tmp/topo && mkdir -p /tmp/topo/classes && cat > /tmp/topo/TopologyTest.java' < TopologyTest.java
oc $OC_ARGS exec -n amq-client $POD -- sh -c 'cd /tmp/topo && javac -nowarn -d classes -cp "/opt/amq/lib/*" TopologyTest.java 2>&1 | grep -av "^Note:" ; true'
for EXTRA in "" "&useTopologyForLoadBalancing=false"; do
  echo "== URL options: ${EXTRA:-(client defaults)}"
  oc $OC_ARGS exec -n amq-client $POD -- sh -c 'cd /tmp/topo && timeout -s KILL 240 java -cp "/tmp/topo/classes:/opt/amq/lib/*" TopologyTest "'"$URL$EXTRA"'" '"$N"' 2>&1 | grep -aE "^connection|^RESULT|Exception in" | cut -c1-200'
done
