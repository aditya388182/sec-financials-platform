#!/usr/bin/env bash
# Phase 4 Check: curl walkthrough against a running API (default http://127.0.0.1:8080).
set -uo pipefail
API="${API:-http://127.0.0.1:8080}"
h() { printf '\n### %s\n$ %s\n' "$1" "$2"; }
h "search" "curl '$API/api/v1/companies?q=app&limit=3'"
curl -s "$API/api/v1/companies?q=app&limit=3"; echo
h "financials with as_of (TSN net income FY2020, before and after the 10-K/A)" "curl '...financials?metrics=net_income&freq=annual&from=2020-10-03&to=2020-10-03&as_of=2020-12-01'"
for d in 2020-12-01 2021-03-01; do
  curl -s "$API/api/v1/companies/TSN/financials?metrics=net_income&freq=annual&from=2020-10-03&to=2020-10-03&as_of=$d" \
    | python3 -c "import sys,json; d=json.load(sys.stdin); p=d['metrics'][0]['points'][0]; print('as_of', d['as_of'], '->', p['value'], p['form'], 'restated', p['restated'])"
done
h "ETag 304" "curl -i '$API/api/v1/companies/AAPL' ; curl -i -H 'If-None-Match: <etag>' ..."
ETAG=$(curl -s -D - -o /dev/null "$API/api/v1/companies/AAPL" | awk -F': ' 'tolower($1)=="etag"{print $2}' | tr -d '\r')
echo "ETag: $ETAG"
curl -s -o /dev/null -D - -H "If-None-Match: $ETAG" "$API/api/v1/companies/AAPL" | grep -iE '^(HTTP|etag|x-data-version|cache-control)'
h "429 with Retry-After (burst of 61 anonymous requests from one IP)" "for i in \$(seq 61); do curl $API/api/v1/metrics; done"
for i in $(seq 1 65); do code=$(curl -s -o /tmp/secfin_last.json -D /tmp/secfin_last.h -w '%{http_code}' "$API/api/v1/metrics"); [ "$code" = 429 ] && break; done
grep -iE '^(HTTP|retry-after|x-ratelimit)' /tmp/secfin_last.h; cat /tmp/secfin_last.json; echo
h "400 Problem for a tampered cursor (with an API key, so the anonymous limit above does not apply)" "curl '$API/api/v1/companies?cursor=AAAAtampered'"
sleep 3  # the anonymous bucket refills one token per second (greedy refill)
KEY=$(curl -s -X POST -H 'Content-Type: application/json' -d '{"label":"walkthrough"}' "$API/api/v1/keys" | python3 -c "import sys,json; print(json.load(sys.stdin).get('key',''))")
curl -s -H "X-API-Key: $KEY" "$API/api/v1/companies?cursor=AAAAtampered"; echo
