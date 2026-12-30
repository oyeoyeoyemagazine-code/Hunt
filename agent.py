import fnmatch, json, os, sys, urllib.error, urllib.request, pathlib
import yaml

S = yaml.safe_load(open("scope.yaml"))
OOS, INS, CAP = S.get("out_of_scope", []), S.get("in_scope", []), 30
URL = "https://models.github.ai/inference/chat/completions"
MODELS = [os.environ.get("MODEL") or "openai/gpt-4o", "openai/gpt-4o-mini"]

def ok(host):
    h = host.split("//")[-1].strip("/")
    if any(h.startswith(p) or fnmatch.fnmatch(h, p) for p in OOS):
        return False
    return any(fnmatch.fnmatch(h, p) for p in INS)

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

hosts = [h for h in pathlib.Path("out/live.txt").read_text().split() if ok(h)][:CAP]
print(f"in-scope hosts: {len(hosts)}")
if not hosts:
    sys.exit("nothing in scope survived filtering")

prompt = f"""Rank these hosts for a bank bounty by likely payout.
Prefer exposed Spring actuator, IDOR on account/resource IDs, auth/OTP logic, KYC and statement endpoints.
Return JSON: {{"leads":[{{"host":...,"why":...,"check":...,"tier":...}}]}}
Hosts: {hosts}"""

leads = []
for m in MODELS:
    try:
        leads = json.loads(ask(prompt, m)).get("leads", [])
        if leads:
            print(f"triage ok via {m}")
            break
    except Exception as e:
        print(f"{m} failed: {e!r}")

if not leads:
    print("all models failed, falling back to raw host list")
    leads = [{"host": h, "why": "llm unavailable", "check": "manual review", "tier": "?"} for h in hosts]

out = pathlib.Path("out/issue.md")
out.write_text(f"scope-checked {len(hosts)} hosts\n")
for l in leads:
    out.write_text(out.read_text() + f"\n## {l.get('host')}\n- why: {l.get('why')}\n- check: {l.get('check')}\n- tier: {l.get('tier')}\n- [ ] verified\n")
