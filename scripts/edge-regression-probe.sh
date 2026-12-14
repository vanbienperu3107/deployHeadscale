#!/usr/bin/env bash
# Public, read-only probes. Do not enable shell tracing: the key is sensitive.
set -uo pipefail
set +x
failed=0
header_file=$(mktemp) || exit 1
chmod 600 "$header_file"
trap 'rm -f "$header_file"' EXIT
if [[ -n "${CLIPROXY_PROBE_KEY:-}" && "$CLIPROXY_PROBE_KEY" != *$'\n'* && "$CLIPROXY_PROBE_KEY" != *$'\r'* ]]; then
  printf 'Authorization: Bearer %s\n' "$CLIPROXY_PROBE_KEY" > "$header_file"
else
  echo "::error::CLIProxy probe key missing or invalid"
  failed=1
fi
check() {
  local name="$1" expected="$2" url="$3" auth="${4:-no}"
  local attempt rc metrics http
  if [[ "$auth" == yes && ! -s "$header_file" ]]; then return; fi
  for attempt in 1 2 3; do
    local -a args=(-sS -o /dev/null --connect-timeout 10 --max-time 20
      -w 'http=%{http_code} dns=%{time_namelookup} tcp=%{time_connect} tls=%{time_appconnect} ttfb=%{time_starttransfer} total=%{time_total}')
    if [[ "$auth" == yes ]]; then args+=(-H "@$header_file"); fi
    rc=0
    metrics=$(curl "${args[@]}" "$url" 2>/dev/null) || rc=$?
    http="${metrics%% *}"
    echo "$name attempt=$attempt curl_rc=$rc $metrics"
    if [[ "$rc" == 0 && "$http" == "http=$expected" ]]; then return 0; fi
    if (( attempt < 3 )); then sleep 2; fi
  done
  echo "::error::$name failed after 3 attempts (expected HTTP $expected)"
  failed=1
}
check "DERP probe" 200 https://vpn4.hangocthanh.io.vn/derp/probe
check "CLIProxy without key" 401 https://cliproxy.hangocthanh.io.vn/v1/models
check "CLIProxy with key" 200 https://cliproxy.hangocthanh.io.vn/v1/models yes
check "OpenCode v1 without auth" 401 https://opencode.hangocthanh.io.vn/global/health
check "OpenCode v2 without auth" 401 https://opencode2.hangocthanh.io.vn/api/info
exit "$failed"
