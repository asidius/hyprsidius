"""Keybinds and Mouse pages."""

import copy
import os
import re

from qt.base import Page, act, choice, commit, entry, info, note, res, sec, spin, switch

KINDS_EXISTING = [("original", "Keep what it does, use new keys"), ("action", "A Hyprland action"),
                  ("command", "Run a command instead"), ("off", "Turn this keybind off")]
KINDS_NEW = [("command", "Run a command"), ("action", "A Hyprland action")]


class Keybinds(Page):
    key = "keybinds"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.q = ""

    # ---------------------------------------------------------------- list
    def sections(self):
        if self.view:
            return self.editor_sections()
        from core import config_errors, load_config
        from keybinds import current_binds, norm, pretty, same
        entries = load_config()["keybinds"]
        binds = current_binds()
        self._binds = binds
        out = []
        errs = config_errors()
        if errs:
            out.append(sec("Hyprland reports config problems",
                           [note(f"err{i}", l, warn=True) for i, l in enumerate(errs[:8])],
                           desc="These can stop keybinds and other settings from applying."))
        rows = []
        for e in entries:
            if e["kind"] == "off":
                title, sub = f"{e['replaces']}  (off)", e["label"] or "Turned off"
            elif e["replaces"] and not same(e["replaces"], e["keys"]):
                title, sub = e["keys"], f"{e['label'] or e['command']} · moved from {e['replaces']}"
            else:
                title, sub = e["keys"], e["label"] or e["command"]
            rows.append(info(f"mine:{e['id']}", title, sub, icon="starred-symbolic", mono=True,
                             actions=[act(f"edit:{e['id']}", icon="document-edit-symbolic", tip="Edit"),
                                      act(f"undo:{e['id']}", icon="edit-undo-symbolic", tip="Undo this change")]))
        out.append(sec("Your changes", rows or [info("none", "No changes yet",
                                                     "Pick any keybind below to change it, or add a new one.")],
                       desc="Yours always win: Hyprsidius loads last and frees each key before binding it.",
                       actions=[act("addbind", "Add keybind", style="primary")]))
        rows = [entry("q", "Search keys or actions", self.q, "For example screenshot")]
        q = self.q.lower().split()
        for i, b in enumerate(sorted(binds, key=lambda b: (b["submap"], norm(b["combo"])))):
            title = pretty(norm(b["combo"])) + (f"  ({b['submap']} submap)" if b["submap"] else "")
            if q and not all(w in (title + " " + b["desc"]).lower() for w in q):
                continue
            mine = any(e["kind"] != "off" and e["keys"] and same(e["keys"], b["combo"]) for e in entries)
            rows.append(info(f"bind:{b['combo']}|{b['submap']}", title, b["desc"], nav=True, mono=True,
                             icon="starred-symbolic" if mine else None))
        if not binds:
            rows.append(info("nobinds", "Couldn't read Hyprland's keybinds"))
        out.append(sec("All keybinds", rows, desc="Everything Hyprland has bound right now, from your config, the "
                                                  "theme and CachyOS. Click one to change it."))
        return out

    def search_rows(self):
        q, self.q = self.q, ""
        try:
            return self.sections()
        finally:
            self.q = q

    def on_q(self, _rid, v):
        self.q = str(v)
        return res()

    def on_undo(self, rid, _v):
        from core import load_config
        i = rid.split(":", 1)[1]
        c = load_config()
        c["keybinds"] = [x for x in c["keybinds"] if x["id"] != i]
        return res(commit(c, "Change removed. The original keybind is back."))

    def on_edit(self, rid, _v):
        from core import load_config
        i = rid.split(":", 1)[1]
        e = next((x for x in load_config()["keybinds"] if x["id"] == i), None)
        if e:
            self.open(e)
        return res()

    on_mine = on_edit

    def on_addbind(self, *_):
        from keybinds import new_entry
        self.open(new_entry())
        return res()

    def on_bind(self, rid, _v):
        from core import load_config
        from keybinds import new_entry, same
        combo, sub = rid.split(":", 1)[1].rsplit("|", 1)
        b = next((b for b in self._binds if b["combo"] == combo and b["submap"] == sub), None)
        if not b:
            return res("That keybind is gone")
        mine = next((e for e in load_config()["keybinds"]
                     if e["kind"] != "off" and e["keys"] and same(e["keys"], b["combo"])), None)
        if mine:
            self.open(mine)
        else:
            self.open(new_entry(replaces=b["combo"], keys=b["combo"], kind="original", dispatcher=b["dispatcher"],
                                arg=b["arg"], label=b["desc"]), b)
        return res()

    # ---------------------------------------------------------------- editor
    def open(self, e, bind=None):
        from keybinds import guess_action, lua_action, source_command
        e = copy.deepcopy(e)
        guess = None
        if e["replaces"] and lua_action(e["dispatcher"], e["arg"]) is None:
            guess = guess_action((bind or {}).get("desc") or e["label"])
            if guess:  # Hyprland only says "hl.dispatcher(x)" for Lua binds; the description tells what it does
                e["dispatcher"], e["arg"] = guess
        movable = bool(e["replaces"]) and lua_action(e["dispatcher"], e["arg"]) is not None
        if e["replaces"] and not movable and not guess and not e["command"]:
            run = re.match(r"Run: (.+)", str((bind or {}).get("desc") or e["label"] or ""))
            cmd = source_command(e["replaces"], (bind or {}).get("desc")) or (run[1].strip() if run else "")
            if cmd:  # the Lua source says which command it runs (a screenshot tool, say): reuse it
                e["command"], e["kind"] = cmd, "command"
        kinds = [k for k in (KINDS_EXISTING if e["replaces"] else KINDS_NEW) if k[0] != "original" or movable]
        keys_kind = [k for k, _ in kinds]
        kind = (keys_kind.index(e["kind"]) if e["kind"] in keys_kind
                else keys_kind.index("command") if "command" in keys_kind else 0)
        from keybinds import ACTIONS
        ai = 0
        for i, (_l, d, hint) in enumerate(ACTIONS):
            if d == e["dispatcher"] and (hint is None or d != "fullscreen" or str(e["arg"]) == hint):
                ai = i
                break
        self.view = {"e": e, "bind": bind, "movable": movable, "kinds": kinds, "kind": kind, "act": ai,
                     "arg": str(e["arg"]) if e["arg"] and e["dispatcher"] in {x[1] for x in ACTIONS} else "",
                     "keys": e["keys"] or e["replaces"], "cmd": e["command"], "off": []}

    def editor_sections(self):
        from core import load_config
        from keybinds import ACTIONS, conflicts, current_binds, norm, pretty, same
        from procinfo import launchers
        vw = self.view
        e = vw["e"]
        kind = vw["kinds"][vw["kind"]][0]
        spec = ACTIONS[vw["act"]]
        if e["replaces"]:
            title = (vw["bind"] or {}).get("desc") or e["label"] or "Hyprland keybind"
            desc = f"Currently {pretty(norm(e['replaces']))}"
        else:
            title, desc = "New keybind", ""
        rows = [entry("k_keys", "Keys", vw["keys"], "For example SUPER + SHIFT + T", keys=True,
                      enabled=kind != "off"),
                choice("k_kind", "What it does", [l for _, l in vw["kinds"]], vw["kind"])]
        if e["replaces"] and not vw["movable"]:
            rows.append(note("cant", "Hyprsidius can't read this action",
                             "Pick A Hyprland action and set it again, run a command, or turn it off."))
        if kind == "action":
            rows.append(choice("k_act", "Action", [a[0] for a in ACTIONS], vw["act"]))
            if spec[2] is not None and spec[1] != "fullscreen":
                rows.append(entry("k_arg", spec[2], vw["arg"]))
        if kind == "command":
            rows.append(entry("k_cmd", "Command to run", vw["cmd"], "For example kitty"))
            rows.append(choice("k_app", "Or pick an app to open", ["Choose…"] + [a["name"] for a in launchers()], 0,
                               "Fills in the exact command its launcher uses"))
        out = [sec(title, rows, desc=desc,
                   actions=[act("k_cancel", "Cancel"), act("k_save", "Save", style="primary")])]
        combo = vw["keys"].strip()
        if kind != "off" and combo:
            found = [f for f in conflicts(combo, current_binds(), load_config()["keybinds"],
                                          ignore_combo=e["replaces"], ignore_id=e["id"])
                     if not any(same(f["combo"], o) for o in vw["off"])]
            self._found = found
            if found:
                out.append(sec("These keys are already used", [
                    note(f"cf:{i}", pretty(norm(f["combo"])), f["desc"], warn=True,
                         actions=[act(f"k_turnoff:{i}", "Turn it off"), act(f"k_other:{i}", "Change that one")])
                    for i, f in enumerate(found)],
                    desc="Saving makes yours win and the other stops working, unless you move it."))
        return out

    def on_k_keys(self, _rid, v):
        self.view["keys"] = str(v)
        return res()

    def on_k_kind(self, _rid, v):
        self.view["kind"] = int(v)
        return res()

    def on_k_act(self, _rid, v):
        self.view["act"] = int(v)
        return res()

    def on_k_arg(self, _rid, v):
        self.view["arg"] = str(v)
        return res(reload=False)

    def on_k_cmd(self, _rid, v):
        self.view["cmd"] = str(v)
        return res(reload=False)

    def on_k_app(self, _rid, v):
        from procinfo import launchers
        i = int(v)
        if i > 0:
            self.view["cmd"] = launchers()[i - 1]["exec"]
        return res()

    def on_k_turnoff(self, rid, _v):
        self.view["off"].append(self._found[int(rid.split(":")[1])]["combo"])
        return res()

    def on_k_other(self, rid, _v):
        from keybinds import new_entry
        f = self._found[int(rid.split(":")[1])]
        if f.get("entry"):
            self.open(f["entry"])
        else:
            b = f["bind"]
            self.open(new_entry(replaces=b["combo"], keys=b["combo"], kind="original", dispatcher=b["dispatcher"],
                                arg=b["arg"], label=b["desc"]), b)
        return res()

    def on_k_cancel(self, *_):
        self.view = None
        return res()

    def on_k_save(self, *_):
        from core import load_config
        from keybinds import ACTIONS, current_binds, new_entry, norm, same
        vw = self.view
        e = vw["e"]
        kind = vw["kinds"][vw["kind"]][0]
        combo = norm(vw["keys"].strip())
        if kind != "off" and not combo:
            return res("Enter the keys first", reload=False)
        if kind == "command" and not vw["cmd"].strip():
            return res("Enter a command to run", reload=False)
        if kind == "action":
            _l, d, hint = ACTIONS[vw["act"]]
            a = hint if d == "fullscreen" else (vw["arg"].strip() if hint else "")
            if hint and not a:
                return res("Fill in the " + ("workspace" if "orkspace" in hint else "direction"), reload=False)
            e.update(dispatcher=d, arg=a)
            kind = "original"
        e.update(kind=kind, keys=combo if kind != "off" else "", command=vw["cmd"].strip())
        if not e["label"]:
            e["label"] = e["command"] if kind == "command" else ""
        cfg = load_config()
        entries = [x for x in cfg["keybinds"] if x["id"] != e["id"]]
        if not (kind == "original" and e["replaces"] and same(e["replaces"], combo)):
            entries.append(e)
        binds = current_binds()
        for c in vw["off"]:
            mine = next((x for x in entries if x is not e and x["kind"] != "off" and x["keys"]
                         and same(x["keys"], c)), None)
            if mine:
                entries.remove(mine)
            else:
                b = next((b for b in binds if same(b["combo"], c)), {})
                entries.append(new_entry(replaces=norm(c), kind="off", label=b.get("desc", "")))
        cfg["keybinds"] = entries
        msg = commit(cfg, "Keybinds applied")
        self.view = None
        done = dict(e)
        self.ctx.later(1500, lambda: self.verify(done))
        return res(msg)

    def verify(self, e):
        """After Hyprland reloads, check its keybind list matches what was set; say what's wrong if not."""
        from core import config_errors
        from keybinds import current_binds, pretty, same
        binds = [b for b in current_binds() if not b["submap"]]
        errs = config_errors()
        tail = (" · Hyprland reports: " + errs[0]) if errs else ""
        if e["kind"] == "off":
            left = [b for b in binds if same(b["combo"], e["replaces"])]
            msg = None if not left else f"{pretty(e['replaces'])} still runs {left[0]['desc']}"
        else:
            mine = [b for b in binds if same(b["combo"], e["keys"])]
            msg = None if mine else f"Hyprland doesn't list {e['keys']} yet"
            if mine and e["kind"] == "command" and e["command"]:
                want = os.path.basename(e["command"].split()[0])
                others = [b["desc"] for b in mine if want not in str(b["arg"])]
                if len(others) == len(mine):
                    msg = f"{e['keys']} still runs {others[0]}"
                elif others:
                    msg = f"{e['keys']} runs yours but also still {others[0]}"
        self.ctx.toast((msg + tail) if msg else f"Checked: Hyprland now uses {e['keys'] or e['replaces']} as you set it")
        if msg:
            self.ctx.dirty(self.key)


class Mouse(Page):
    key = "mouse"

    def sections(self):
        from core import load_config
        from mouse import OPTIONS, current
        m = load_config()["mouse"]
        vals = {**current(), **({k: v for k, v in m.items() if k != "managed"} if m.get("managed") else {})}
        rows = []
        for key, _s, _o, kind, dflt, label, sub, choices in OPTIONS:
            v = self.v(key, vals.get(key, dflt))
            if kind == "bool":
                rows.append(switch(key, label, v, sub or ""))
            elif kind == "choice":
                rows.append(choice(key, label, choices, int(v) if int(v) < len(choices) else 0, sub or ""))
            elif kind == "int":
                rows.append(spin(key, label, v, choices[0], choices[1], 1, subtitle=sub or ""))
            else:
                rows.append(spin(key, label, v, choices[0], choices[1], 0.05, 2, sub or ""))
        acts = [act("reset", "Use Hyprland's", tip="Stop overriding; your Hyprland config decides")] * bool(
            m.get("managed")) + [act("save", "Save", style="primary")]
        return [sec("Mouse and focus", rows, actions=acts,
                    desc=("Your Hyprsidius settings are in use. " if m.get("managed") else
                          "These are Hyprland's current settings. ") + "Applies on Save.")]

    def on_save(self, *_):
        from core import load_config
        from mouse import OPTIONS, current
        c = load_config()
        m = c["mouse"]
        vals = {**current(), **({k: v for k, v in m.items() if k != "managed"} if m.get("managed") else {})}
        out = {"managed": True}
        for key, _s, _o, kind, dflt, *_ in OPTIONS:
            v = self.v(key, vals.get(key, dflt))
            out[key] = (bool(v) if kind == "bool" else int(v) if kind in ("choice", "int") else round(float(v), 2))
        c["mouse"] = out
        self.d.clear()
        return res(commit(c, "Mouse and focus applied"))

    def on_reset(self, *_):
        from core import load_config
        c = load_config()
        c["mouse"] = {"managed": False}
        self.d.clear()
        return res(commit(c, "Back to your Hyprland config's mouse settings"))
