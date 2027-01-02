import fnmatch
import json
import os
import pathlib
import urllib.error
import urllib.parse
import urllib.request

import yaml

scope_path = pathlib.Path("scope.yaml")
if not scope_path.exists():
    program = os.environ.get("PROGRAM", "capitalone")
    scope_path = pathlib.Path(f"scope-{program}.yaml")
if not scope_path.exists():
    scope_path = pathlib.Path("scope-capitalone.yaml")

with scope_path.open() as scope_file:
    S = yaml.safe_load(scope_file) or {}

OOS, INS, CAP = S.get("out_of_scope", []), S.get("in_scope", []), 30
URL = "https://models.github.ai/inference/chat/completions"
MODELS = [os.environ.get("MODEL") or "openai/gpt-4o", "openai/gpt-4o-mini"]


def normalize_target(value):
    value = value.strip()
    if "://" not in value:
        value = "//" + value
    parsed = urllib.parse.urlsplit(value)
    host = (parsed.hostname or "").lower().rstrip(".")
    path = "/" + parsed.path.lstrip("/") if parsed.path else ""
    return host, path, host + path


def ok(host):
    h, path, full = normalize_target(host)
    if not h:
        return False

    for pattern in OOS:
        normalized = str(pattern).strip().lower().rstrip("/")
        if "://" in normalized:
            normalized = normalize_target(normalized)[2]
        elif "/" in normalized:
            normalized_host, normalized_path, _ = normalize_target(normalized)
            normalized = normalized_host + normalized_path
        if (
            fnmatch.fnmatch(full, normalized)
            or fnmatch.fnmatch(h, normalized)
            or ("*" not in normalized and full.startswith(normalized))
        ):
            return False

    return any(fnmatch.fnmatch(h, str(pattern).lower().rstrip("/")) for pattern in INS)


def ask(prompt, model):
    body = json.dumps({
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read()[:200]!r}")
    if not raw:
        raise RuntimeError("empty response body")
    return raw


def parse_leads(raw):
    payload = json.loads(raw)
    if isinstance(payload, dict) and "choices" in payload:
        content = payload["choices"][0]["message"]["content"]
        payload = json.loads(content) if isinstance(content, str) else content
    if not isinstance(payload, dict):
        return []
    leads = payload.get("leads", [])
    if not isinstance(leads, list):
        return []
    return [
        lead for lead in leads
        if isinstance(lead, dict) and isinstance(lead.get("host"), str)
    ]

live_path = pathlib.Path("out/live.txt")
raw_hosts = live_path.read_text().splitlines() if live_path.exists() else []
hosts = []
for h in raw_hosts:
    h = h.strip()
    if h and ok(h) and h not in hosts:
        hosts.append(h)
hosts = hosts[:CAP]
print(f"in-scope hosts: {len(hosts)}")

out = pathlib.Path("out/issue.md")
if not hosts:
    out.write_text("No in-scope live hosts survived filtering.\n")
    raise SystemExit(0)

prompt = f"""Rank these hosts for a bank bounty by likely payout.
Prefer exposed Spring actuator, IDOR on account/resource IDs, auth/OTP logic, KYC and statement endpoints.
Return JSON: {{"leads":[{{"host":...,"why":...,"check":...,"tier":...}}]}}
Hosts: {hosts}"""

leads = []
allowed_hosts = {normalize_target(host)[0] for host in hosts}
for m in MODELS:
    try:
        leads = parse_leads(ask(prompt, m))
        leads = [
            lead for lead in leads
            if normalize_target(lead["host"])[0] in allowed_hosts
            and ok(lead["host"])
        ]
        if leads:
            print(f"triage ok via {m}")
            break
    except Exception as e:
        print(f"{m} failed: {e!r}")

if not leads:
    print("all models failed, falling back to raw host list")
    leads = [{"host": h, "why": "llm unavailable", "check": "manual review", "tier": "?"} for h in hosts]

out.write_text(f"scope-checked {len(hosts)} hosts\n")
for l in leads:
    out.write_text(out.read_text() + f"\n## {l.get('host')}\n- why: {l.get('why')}\n- check: {l.get('check')}\n- tier: {l.get('tier')}\n- [ ] verified\n")
