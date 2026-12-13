#!/usr/bin/env python3
"""Reset cooldown CLIProxy (claude + codex) qua loopback cua container cliproxy.

Thay cho 2 buoc management trong .github/workflows/reset-cliproxy-cooldowns.yml
sau khi tat management.allow-remote (2026-12-12). Chay trong network namespace
cua container (wrapper dung nsenter) nen 127.0.0.1:8317 la loopback cua cliproxy.
--dry-run: chi GET, khong PUT/POST.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8317/v0/management"
KEY_FILE = "/etc/cliproxy-reset/mgmt.key"
PLUGIN = "/plugins/model-fallback-router/config"
# Giu nguyen noi dung workflow GitHub cu.
PLUGIN_CFG = {"enabled": True, "priority": 100, "rules": [{"name": "claude_rate_limit_fallback", "source_formats": ["claude", "anthropic", "openai", "chat-completions"], "models": ["claude-*"], "primary_model": "$requested", "fallback_models": ["gpt-5.6-terra"]}], "fallback": {"enabled": True, "cooldown_seconds": 300, "fallback_on_status": [401, 403, 408, 409, 429, 500, 502, 503, 504], "no_fallback_on_status": [400, 404, 422]}}


def call(key, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + key)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def show(files):
    for x in files:
        if str(x.get("provider", "")).lower() in ("claude", "codex"):
            print("%-10s %-14s %s" % (x.get("provider"), x.get("status", ""), x.get("label", "")))


def main():
    dry = "--dry-run" in sys.argv
    key = open(KEY_FILE).read().strip()
    if not key:
        sys.exit("FAIL: %s rong" % KEY_FILE)

    code, _ = call(key, "GET", PLUGIN)
    print("GET plugin model-fallback-router config -> HTTP %d" % code)
    if code == 200 and not dry:
        code, body = call(key, "PUT", PLUGIN, PLUGIN_CFG)
        print("PUT plugin config -> HTTP %d" % code)
        if code != 200:  # khong fatal, giong workflow cu
            print("WARN: PUT plugin config HTTP %d: %s" % (code, body[:600].decode(errors="replace")))

    code, body = call(key, "GET", "/auth-files")
    if code != 200:
        sys.exit("FAIL: GET auth-files HTTP %d" % code)
    files = json.loads(body).get("files", [])
    targets = [(x["provider"], x["auth_index"]) for x in files
               if str(x.get("provider", "")).lower() in ("claude", "codex") and x.get("auth_index")]
    print("Claude+Codex credentials: %d" % len(targets))
    if not targets:
        sys.exit("FAIL: khong co credential claude/codex")
    print("--- truoc reset ---")
    show(files)
    if dry:
        print("DRY-RUN: khong reset")
        return
    failed = 0
    for provider, idx in targets:
        code, body = call(key, "POST", "/reset-quota", {"auth_index": idx})
        print("[%s] reset %s -> HTTP %d %s" % (provider, idx, code, body[:200].decode(errors="replace")))
        failed += code != 200
    code, body = call(key, "GET", "/auth-files")
    print("--- sau reset ---")
    if code == 200:
        show(json.loads(body).get("files", []))
    if failed:
        sys.exit("FAIL: %d reset loi" % failed)


if __name__ == "__main__":
    main()
