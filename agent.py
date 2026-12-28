import fnmatch, json, os, urllib.request, pathlib
import yaml

S = yaml.safe_load(open("scope.yaml"))
OOS, INS, CAP = S.get("out_of_scope", []), S.get("in_scope", []), 30
MODEL = os.environ.get("MODEL", "openai/gpt-4o")

def ok(host):
    h = host.split("//")[-1].strip("/")
    if any(h.startswith(p) or fnmatch.fnmatch(h, p) for p in OOS):
        return False
    return any(fnmatch.fnmatch(h, p) for p in INS)

def ask(p):
    req = urllib.request.Request(
        "https://models.github.ai/inference/chat/completions",
        data=json.dumps({"model": MODEL,
                         "response_format": {"type": "json_object"},
                         "messages": [{"role": "user", "content": p}]}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                 "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=120))["choices"][0]["message"]["content"]

hosts = [h for h in pathlib.Path("out/live.txt").read_text().split() if ok(h)][:CAP]
if not hosts:
    raise SystemExit("nothing in scope survived filtering")
pathlib.Path("out/issue.md").write_text("")

prompt = f"""Rank these hosts for a bank bounty by likely payout.
Prefer exposed Spring actuator, IDOR on account/resource IDs, auth/OTP logic, KYC and statement endpoints.
Return JSON: {{"leads":[{{"host":...,"why":...,"check":...,"tier":...}}]}}
Hosts: {hosts}"""

for l in json.loads(ask(prompt))["leads"]:
    pathlib.Path("out/issue.md").write_text(
        pathlib.Path("out/issue.md").read_text() +
        f"\n## {l['host']}\n- why: {l['why']}\n- check: {l['check']}\n- tier: {l['tier']}\n- [ ] verified\n")
