import json, os, subprocess, sys, random
exec(open("/tmp/audit/rs/parity.py").read().split("fails = 0")[0])
PYC = ["/usr/bin/python3.12", "-c", "import sys,json; sys.path.insert(0,'/home/claude/hyprsidius/app'); import core; print(json.dumps(core.load_config()))"]
def strip(c):
    for r in c.get("rules", []) + [c.get("default", {})]:
        if str(r.get("id", "")).startswith("r"): continue
        r.pop("id", None)
    return c
cases = [cfg() for _ in range(80)]
cases += [{"apps": {"kitty": {"width": 900, "center": False}, "steam": {"position": "saved"}}},   # v1
          {}, {"version": 2, "rules": [{"class": "a"}]}, {"version": 9, "future": {"x": 1}}, [1, 2], "garbage"]
bad = 0
for c in cases:
    os.makedirs(H + "/.config/hyprsidius", exist_ok=True)
    open(H + "/.config/hyprsidius/sizes.json", "w").write(json.dumps(c) if c != "garbage" else "{nope")
    a = json.loads(subprocess.run(PYC, env=env, capture_output=True, text=True).stdout)
    open(H + "/.config/hyprsidius/sizes.json", "w").write(json.dumps(c) if c != "garbage" else "{nope")
    b = json.loads(subprocess.run([RUST, "--dump-config"], env=env, capture_output=True, text=True).stdout)
    if strip(a) != strip(b) or list(a) != list(b):
        bad += 1
        if bad < 3: print("DIFF", json.dumps(c)[:200]); print(" py", json.dumps(a)[:400]); print(" rs", json.dumps(b)[:400])
print(len(cases) - bad, "/", len(cases), "configs identical (values and key order)")
