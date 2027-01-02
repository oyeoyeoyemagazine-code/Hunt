import fnmatch
import os
import pathlib
import urllib.parse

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


def normalize_target(value):
    value = value.strip()
    if "://" not in value:
        value = "//" + value
    try:
        parsed = urllib.parse.urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        path = "/" + parsed.path.lstrip("/") if parsed.path else ""
    except (UnicodeError, ValueError):
        host, path = "", ""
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


def triage(host):
    h = normalize_target(host)[0]
    labels = h.split(".")

    priority_terms = (
        "auth", "login", "sso", "account", "accounts",
        "kyc", "statement", "statements", "otp", "payment",
    )
    high_terms = ("api", "gateway", "mobile", "app", "actuator")

    if any(term in h for term in priority_terms):
        return {
            "host": host,
            "why": "Host name suggests authentication, account, or sensitive workflow surfaces",
            "check": "Review exposed authentication and account flows within the published bounty scope",
            "tier": "high",
        }
    if any(term in h for term in high_terms):
        return {
            "host": host,
            "why": "Host name suggests an API or application boundary",
            "check": "Review public API behavior and configuration exposure within the published bounty scope",
            "tier": "medium",
        }
    if len(labels) <= 3:
        tier = "medium"
        why = "Top-level or concise branded host"
    else:
        tier = "low"
        why = "Subdomain name has no strong sensitive-workflow indicator"
    return {
        "host": host,
        "why": why,
        "check": "Confirm ownership and scope, then perform passive/manual review",
        "tier": tier,
    }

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

leads = [triage(h) for h in hosts]
print(f"rule-based triage complete: {len(leads)} leads")

out.write_text(f"scope-checked {len(hosts)} hosts\n")
for l in leads:
    out.write_text(out.read_text() + f"\n## {l.get('host')}\n- why: {l.get('why')}\n- check: {l.get('check')}\n- tier: {l.get('tier')}\n- [ ] verified\n")
