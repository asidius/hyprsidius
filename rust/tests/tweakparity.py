import sys, subprocess, itertools
sys.path.insert(0,'/home/claude/hyprsidius/app'); import tweaks
keys=[k for k,*_ in tweaks.TWEAKS]
bad=0
for r in range(0,len(keys)+1):
    for sel in itertools.combinations(keys,r):
        for sched in ("none","lavd"):
            py=tweaks.build_script(list(sel),sched)
            rs=subprocess.run(["env","HYPRSIDIUS_APP_DIR=/home/claude/hyprsidius/app","./target/debug/hyprsidius","--dump-script","tweaks",sched,*sel],capture_output=True,text=True).stdout
            rs="\n".join(l for l in rs.split("\n") if not l.startswith("HS_BIN="))
            rs=rs.replace('sudo "$HS_BIN" --pacman-order /etc/pacman.conf','X').replace('"$HS_BIN" --strip-vrr "$f"','Y')
            import re
            py2=re.sub(r'sudo python3 "\$HS_APP/pacman_order.py" /etc/pacman.conf','X',py)
            if rs.rstrip("\n")!=py.rstrip("\n") and rs.rstrip("\n")!=py2.rstrip("\n"):
                bad+=1
                if bad==1:
                    import difflib; print("\n".join(list(difflib.unified_diff(py2.split("\n"),rs.split("\n"),lineterm=""))[:30]))
print("bad",bad)
