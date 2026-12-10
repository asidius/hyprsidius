import sys, subprocess, difflib, os
sys.path.insert(0,'/home/claude/hyprsidius/app'); import newpc, osdetect
bad=0
for o in newpc.PLAN:
    keys=newpc.PLAN[o]
    py=newpc.build_script(o, keys)
    rs=subprocess.run(["env","HYPRSIDIUS_APP_DIR=/home/claude/hyprsidius/app","./target/debug/hyprsidius","--dump-script","newpc",o,*keys],capture_output=True,text=True).stdout
    py=py.replace("python3 /home/claude/hyprsidius/app/main.py","X").replace("/root/.local/bin/hyprsidius","X")
    rs=rs.replace("/root/.local/bin/hyprsidius","X")
    if py!=rs:
        bad+=1; print(o); print("\n".join(list(difflib.unified_diff(py.split("\n"),rs.split("\n"),lineterm=""))[:40]))
print("bad",bad)
