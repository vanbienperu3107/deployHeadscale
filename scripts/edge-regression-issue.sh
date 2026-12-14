#!/usr/bin/env bash
set -euo pipefail
title='Edge regression on vpn4 detected'
# Fail closed if inventory cannot be read; never create an unverified duplicate.
existing=$(gh issue list --repo "$GITHUB_REPOSITORY" --state open --limit 1000 \
  --json number,title --jq '.[] | select(.title == "Edge regression on vpn4 detected") | .number')
if [[ -n "$existing" ]]; then
  echo "Existing open issue(s): $existing; see run $RUN_URL"
else
  gh issue create --repo "$GITHUB_REPOSITORY" --title "$title" \
    --body "The 6-hourly edge probe failed. Run: $RUN_URL. Check DERP, CLIProxy and OpenCode routes through 443 before changing anything."
fi
