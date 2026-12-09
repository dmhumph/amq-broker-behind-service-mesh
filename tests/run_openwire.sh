#!/bin/sh
# Copies the OpenWire test into a client pod, compiles it there and runs it
# through the gateway. Usage: OC_ARGS="..." ./run_openwire.sh [url]
set -e
cd "$(dirname "$0")"
URL="${1:-ssl://amq.apps.example.com:443}"
POD="deploy/producer-amqp"   # already has the gateway certificate in /tmp/trust.p12
COPYFILE_DISABLE=1 tar --no-xattrs -cf - OpenWireTest.java j2ee-stubs | oc $OC_ARGS exec -i -n amq-client $POD -- sh -c 'rm -rf /tmp/ow && mkdir -p /tmp/ow/src && tar xf - -C /tmp/ow/src 2>/dev/null'
oc $OC_ARGS exec -n amq-client $POD -- sh -c '
  cd /tmp/ow && mkdir -p classes &&
  javac -nowarn -d classes -cp "/opt/amq/lib/*" src/OpenWireTest.java $(find src/j2ee-stubs -name "[A-Z]*.java") 2>&1 | grep -av "^Note:" ;
  java --add-opens java.base/sun.security.ssl=ALL-UNNAMED -Djavax.net.ssl.trustStore=/tmp/trust.p12 -Djavax.net.ssl.trustStorePassword=changeit \
       -cp "/tmp/ow/classes:/opt/amq/lib/*" OpenWireTest "'"$URL"'" 2>&1 | grep -av "^SLF4J"'
