#!/bin/bash
# iptest.sh: stage-1 service on a fresh folder, then stage-2 in place on that folder, twice
D=/root/df-ops/oficial10/run/seats/builder/work/s2; F=$D/ip3; mkdir -p $F
DATA_DIR=$F/data PORT=18105 python3 /root/df-ops/oficial10/run/product/stage-1/app/server.py > $D/ip-s1.log 2>&1 &
P1=$!; sleep 1
python3 /root/df-ops/oficial10/run/product/plan/stage-2-inplace.py make http://localhost:18105 $D/ip-a.json
kill $P1; wait $P1 2>/dev/null
for r in b c; do
  DATA_DIR=$F/data PORT=18106 python3 /root/df-ops/oficial10/run/product/stage-2/app/server.py > $D/ip-s2$r.log 2>&1 &
  P2=$!; sleep 1.5; head -1 $D/ip-s2$r.log
  python3 /root/df-ops/oficial10/run/product/plan/stage-2-inplace.py check http://localhost:18106 $D/ip-$r.json
  kill -9 $P2; wait $P2 2>/dev/null
done
python3 -c "
import json;a,b,c=[json.load(open('$D/ip-%s.json'%x)) for x in 'abc']
print('repeats same', a[:10]==b[:10]==c[:10], 'summary same', a[10]==b[10]==c[10], 'later', b[12:], c[12:])"
