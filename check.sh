#!/bin/bash
# Prints every connect/disconnect the test clients have logged.
# Run while logged in to the cluster; extra oc flags go in OC_ARGS.
#   ./check.sh [lines per client]
echo "now: $(date -u +%FT%TZ)"
for d in consumer-core producer-amqp consumer-silent; do
  oc $OC_ARGS logs deploy/$d -n amq-client --tail=400 2>/dev/null \
    | grep -E 'CONNECT|ENDED' | tail -${1:-4} | sed "s/^/  $d: /"
done
