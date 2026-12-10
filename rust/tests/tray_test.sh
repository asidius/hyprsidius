set -u
BIN=$1
R=$(mktemp -d); mkdir -p $R/home/.config/hyprsidius $R/run
export HOME=$R/home XDG_CONFIG_HOME=$R/home/.config XDG_RUNTIME_DIR=$R/run HYPRSIDIUS_APP_DIR=/home/claude/hyprsidius/app
echo '{"tray": true, "scenes": {"work": {}}, "profiles": {"desk": {"monitors": ["DP-1"]}}, "tray_commands": [{"name": "Hi", "command": "echo hi"}]}' > $R/home/.config/hyprsidius/sizes.json
/usr/bin/python3.12 /tmp/dt/watcher.py > $R/w.log 2>&1 &
sleep 0.5
echo "present: $($BIN --tray-on)"
sleep 1.5
cat $R/w.log
pid=$(cat $R/run/hyprsidius-tray.pid); echo "tray pid $pid cmd: $(tr '\0' ' ' < /proc/$pid/cmdline)"
name=$(grep REGISTERED $R/w.log | head -1 | awk '{print $2}' | cut -d'|' -f1)
busctl --user get-property $name /StatusNotifierItem org.kde.StatusNotifierItem IconName
busctl --user get-property $name /StatusNotifierItem org.kde.StatusNotifierItem IconPixmap | cut -c1-40
gdbus call --session -d $name -o /MenuBar -m com.canonical.dbusmenu.GetLayout -- 0 -1 '["label","toggle-state"]' | grep -o "'label': <'[^']*'>\|'toggle-state': <[0-9]>" | tr '\n' ' '; echo
# change icon style: should re-register under a new name
sed -i 's/"tray": true/"tray": true, "tray_style": "h-dark"/' $R/home/.config/hyprsidius/sizes.json
sleep 3; grep -c REGISTERED $R/w.log
name2=$(grep REGISTERED $R/w.log | tail -1 | awk '{print $2}' | cut -d'|' -f1)
busctl --user get-property $name2 /StatusNotifierItem org.kde.StatusNotifierItem IconName
# click Hide tray icon
id=$(gdbus call --session -d $name2 -o /MenuBar -m com.canonical.dbusmenu.GetLayout -- 0 -1 '[]' | grep -o "([0-9]*, {[^}]*'Hide tray icon'" | grep -o "^([0-9]*" | tr -d '(')
echo "hide id $id"
gdbus call --session -d $name2 -o /MenuBar -m com.canonical.dbusmenu.Event -- $id "clicked" '<0>' 0 >/dev/null
sleep 4; kill -0 $pid 2>/dev/null && echo "STILL RUNNING" || echo "tray exited"; grep -o '"tray": [a-z]*' $R/home/.config/hyprsidius/sizes.json
kill %1
