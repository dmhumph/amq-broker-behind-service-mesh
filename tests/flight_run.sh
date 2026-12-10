#!/bin/sh
# Runs inside the flight-client pod. Starts one FlightTest process in the
# background with the connection URL for the chosen variant.
#   flight_run.sh <produce|consume> <core-app|core-lib|amqp-app|amqp-lib> <queue> <run> <seconds> <rate>
# or one ReconnectTest process:
#   flight_run.sh watch <core-lib|core-lib-ct|core-lib-ri|core-lib-pt|amqp-lib> <connections> <run> <seconds> <label>
H=amq.apps.example.com
HPT=amq-pt.apps.example.com   # the passthrough way in (10-passthrough.yaml)
CORE="tcp://$H:443?sslEnabled=true&sniHost=$H&trustStoreType=PEM&trustStorePath=/certs/gateway-cert.pem&verifyHost=true&useTopologyForLoadBalancing=false"
AMQP="amqps://$H:443?transport.trustStoreLocation=/tmp/trust.p12&transport.trustStorePassword=changeit&transport.verifyHost=true"
case "$2" in
  core-app) PROTO=core; STYLE=app; URL="$CORE" ;;
  core-lib) PROTO=core; STYLE=lib; URL="$CORE&reconnectAttempts=-1&retryInterval=500&retryIntervalMultiplier=1" ;;
  # as core-lib, with the client's wait for a broker reply cut from 30 s to 5 s
  core-lib-ct) PROTO=core; STYLE=lib; URL="$CORE&reconnectAttempts=-1&retryInterval=500&retryIntervalMultiplier=1&callTimeout=5000" ;;
  # as core-lib, but the first retry comes 2 s after the failure, not 0.5 s
  core-lib-ri) PROTO=core; STYLE=lib; URL="$CORE&reconnectAttempts=-1&retryInterval=2000&retryIntervalMultiplier=1" ;;
  # as core-lib, through the gateway listener that passes TLS through to the broker
  core-lib-pt) PROTO=core; STYLE=lib; URL="tcp://$HPT:443?sslEnabled=true&sniHost=$HPT&trustStoreType=PEM&trustStorePath=/certs-pt/broker-cert.pem&verifyHost=true&useTopologyForLoadBalancing=false&reconnectAttempts=-1&retryInterval=500&retryIntervalMultiplier=1" ;;
  amqp-app) PROTO=amqp; STYLE=app; URL="$AMQP" ;;
  amqp-lib) PROTO=amqp; STYLE=lib; URL="failover:($AMQP)?failover.maxReconnectAttempts=-1&failover.reconnectDelay=500&failover.useReconnectBackOff=false&failover.amqpOpenServerListAction=IGNORE" ;;
  *) echo "unknown variant $2"; exit 1 ;;
esac
cd /tmp/flight
if [ "$1" = watch ]; then
  java -Xmx160m -cp "/tmp/flight/classes:/opt/amq/lib/*" ReconnectTest "$PROTO" "$URL" "$3" "$6" "$4" "$5" > "/tmp/flight/$4-watch-$6.out" 2>&1 < /dev/null &
  echo "started watch $2 run=$4"; exit 0
fi
# no setsid or nohup in the image: with all three streams redirected the
# process simply outlives the exec session that started it
java -Xmx160m -cp "/tmp/flight/classes:/opt/amq/lib/*" FlightTest "$1" "$PROTO" "$URL" "$3" "$4" "$5" "$6" "$STYLE" > "/tmp/flight/$4-$1.out" 2>&1 < /dev/null &
echo "started $1 $2 run=$4"
