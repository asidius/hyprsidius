"""Apps, Gaming, Terminal, ArtCraft and KDE apps pages."""

import subprocess
from pathlib import Path

from qt.base import (Page, act, buttons, check, choice, commit, image, info, mono, note, option, pick,
                     pango_to_html, res, sec, spin, switch, term_msg)


def spawn_cmd(cmd):
    subprocess.Popen(["bash", "-c", cmd], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _icons(a):
    return "|".join(a.get("icons", [])) or a.get("icon") or "application-x-executable"


class _Picks(Page):
    """Pages with tick-to-install lists."""

    def picks(self):
        return [k.split(":", 1)[1] for k, v in self.d.items() if k.startswith("pick:") and v]

    def simple_row(self, a):
        from core import app_source, app_status
        st = app_status(a)
        if st:
            how = {"pacman": f"package {st['name']} {st['version'] or ''}".strip(),
                   "flatpak": f"Flatpak {st['name']}", "other": st["name"]}[st["via"]]
            acts = [act(f"remove:{a['id']}", icon="user-trash-symbolic", tip="Remove")] * (st["via"] == "pacman")
            return info(f"app:{a['id']}", a["name"], f"{a['summary']} · Installed ({how})", icon=_icons(a),
                        badge="Installed", actions=acts)
        where = "official repos" if app_source(a) == "repo" else "AUR"
        return check(f"pick:{a['id']}", a["name"], self.v(f"pick:{a['id']}", False),
                     f"{a['summary']} · {a['pkg']} from the {where}", icon=_icons(a),
                     actions=[act(f"install:{a['id']}", "Install")])

    def _app(self, aid):
        from core import APPS, GAMING_APPS
        return next(a for a in APPS + GAMING_APPS if a["id"] == aid)

    def _go(self, aid, action):
        from core import app_job
        a = self._app(aid)
        term = app_job(a, action)
        self.ctx.job()
        return res(term_msg(term, f"{a['name']}: follow the steps"), reload=False)

    def on_install(self, rid, _v):
        return self._go(rid.split(":", 1)[1], "install")

    def on_remove(self, rid, _v):
        return self._go(rid.split(":", 1)[1], "remove")


class Apps(_Picks):
    key = "apps"

    def sections(self):
        from core import APPS, app_installed, app_source, app_version, load_config
        cfg = load_config()
        out = [sec("", [note("intro", "One-click installs", "Packages come from the official repos with pacman "
                                                            "whenever they're there; the AUR is only used for "
                                                            "packages the repos don't have.")])]
        for a in APPS:
            if a.get("simple"):
                continue
            inst = app_installed(a)
            where = "official repos (pacman)" if app_source(a) == "repo" else "AUR"
            rows = [info(f"head:{a['id']}", a["pkg"], f"Installed, version {app_version(a) or '?'}" if inst
                         else f"Not installed · will install from the {where}", icon=a.get("icon", "application-x-executable"))]
            if inst and a["id"] == "cachy-update":
                from core import cachy_update_tray_ok
                if not cachy_update_tray_ok():
                    rows.append(note("cuwarn", "Clicking its tray icon won't open a terminal",
                                     "It needs xdg-terminal-exec and a terminal set for it (kitty).", warn=True,
                                     actions=[act("cufix", "Fix", style="primary")]))
            if a.get("autostart"):
                rows.append(switch(f"auto:{a['id']}", a.get("autostart_label", "Start with Hyprland"),
                                   cfg["programs"].get(a["id"], {}).get("autostart", True)))
            if inst:
                bar = [(f"remove:{a['id']}", "Remove", "danger")]
                if a.get("run"):
                    bar.append((f"open:{a['id']}", "Open"))
            else:
                bar = [(f"install:{a['id']}", "Install", "primary")]
            rows.append(buttons(f"b:{a['id']}", bar))
            out.append(sec(a["name"], rows, desc=a["summary"]))
        n = len(self.picks())
        out.append(sec("More apps", [self.simple_row(a) for a in APPS if a.get("simple") and not a.get("gaming")],
                       desc="Install only. Apps you already have, from pacman, the AUR or Flatpak, are marked as "
                            "installed. Tick several to install them together with one password prompt.",
                       actions=[act("installsel", f"Install selected ({n})" if n else "Install selected",
                                    style="primary", enabled=n > 0)]))
        out += self.defaults_sections()
        return out

    def on_installsel(self, *_):
        from core import APPS, apps_job
        ids = self.picks()
        apps = [a for a in APPS if a["id"] in ids]
        if not apps:
            return res(reload=False)
        term = apps_job(apps, "install")
        self.ctx.job()
        for k in [k for k in self.d if k.startswith("pick:")]:
            self.d.pop(k)
        return res(term_msg(term, f"Installing {len(apps)} app{'s' if len(apps) > 1 else ''}"))

    def on_open(self, rid, _v):
        spawn_cmd(self._app(rid.split(":", 1)[1])["run"])
        return res(reload=False)

    def on_auto(self, rid, v):
        from core import load_config
        c = load_config()
        c["programs"].setdefault(rid.split(":", 1)[1], {})["autostart"] = bool(v)
        return res(commit(c, "Saved"), reload=False)

    def on_cufix(self, *_):
        from core import cachy_update_fix_job
        ok = cachy_update_fix_job()
        self.ctx.job()
        return res("Fixing in a terminal window" if ok else "No terminal found. Install kitty or foot.", reload=False)

    # ---- default apps
    def defaults_sections(self):
        try:
            import defaults as D
        except Exception:  # needs Gio (python-gobject)
            return [sec("Default apps", [note("nogio", "Needs python-gobject", "Install python-gobject to set "
                                                                              "default apps here.", warn=True)])]
        rows = []
        self._dp = []
        for key, label, icon, mimes in D.CATEGORIES:
            apps = D.candidates(mimes)
            cur, mixed = D.current(mimes)
            names = [D._label(a) for a in apps]
            ids = [a.get_id() for a in apps]
            extra = []
            if apps and not cur:
                extra = ["Not set: choose an app"]
            elif apps and mixed:
                extra = ["Mixed: choose one app for all"]
            elif cur and cur not in ids:
                extra = [f"{cur.removesuffix('.desktop')} (not found)"]
            sub = ""
            if not apps:
                sub = "No installed app can open these"
            elif mixed == "different":
                sub = "Different apps open some of these file types; saving sets this one for all of them"
            elif mixed == "unset":
                sub = "Some of these file types have no default yet; saving sets this one for all of them"
            start = (ids.index(cur) + len(extra)) if (cur in ids and not extra) else 0
            self._dp.append((key, apps, len(extra), start, mimes, label))
            rows.append(choice(f"def:{key}", label, extra + names if (extra or names) else ["None"],
                               self.v(f"def:{key}", start), sub, enabled=bool(apps), icon=icon))
        return [sec("Default apps", rows + [note("defnote", "Where this is stored",
                                                 "~/.config/mimeapps.list (and ~/.config/xdg-terminals.list for the "
                                                 "terminal), the same files other desktops use. Keybinds that start "
                                                 "a specific app, like Super+W, are changed on the Keybinds page.")],
                    desc="Which app opens links, folders and files. Each list shows the apps installed that can open "
                         "that kind of file. Applies on Save.",
                    actions=[act("defsave", "Save", style="primary")])]

    def on_defsave(self, *_):
        import defaults as D
        changed = []
        for key, apps, off, start, mimes, label in self._dp:
            i = int(self.v(f"def:{key}", start))
            if not apps or i == start or i < off:
                continue
            app = apps[i - off]
            D.set_default(app, mimes)
            now, _ = D.current(mimes)
            changed.append(f"{label}: {D._label(app)}" + ("" if now == app.get_id() else " (another setting overrides it)"))
        for k in [k for k in self.d if k.startswith("def:")]:
            self.d.pop(k)
        return res("Saved " + "; ".join(changed) if changed else "Nothing changed")


class Gaming(_Picks):
    key = "gaming"

    def sections(self):
        import gaming as G
        import osdetect as O
        from core import GAMING_APPS, MANGOHUD_CONF, gpu_vendor, mangohud_conf_text, multilib_enabled
        os_key = O.current()
        pacman_os = os_key != O.BAZZITE
        gpu = gpu_vendor()
        out = []
        if pacman_os:
            if not multilib_enabled():
                out.append(sec("", [note("multilib", "The multilib repository is off",
                                         "Steam and 32-bit libraries come from it. Uncomment [multilib] and its "
                                         "Include line in /etc/pacman.conf, then run sudo pacman -Syu.", warn=True)]))
            n = len(self.picks())
            out.append(sec("Gaming packages", [self.simple_row(a) for a in GAMING_APPS],
                           desc="Tick what you want and install it with one password prompt. Official repos first; "
                                "the AUR only for what the repos don't have. Detected graphics card: "
                                + {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel"}.get(gpu, "not detected"),
                           actions=[act("installsel", f"Install selected ({n})" if n else "Install selected",
                                        style="primary", enabled=n > 0)]))
        have = G.proton_installed(os_key)
        cmd = G.proton_script(os_key)
        acts = []
        if cmd:
            acts.append(act("proton", "Reinstall" if have else "Install", style=None if have else "primary"))
        if os_key == O.BAZZITE and have:
            acts.append(act("protonplus", "Open ProtonPlus"))
        out.append(sec("Proton-CachyOS", [info("proton_st", ("ProtonPlus installed" if os_key == O.BAZZITE
                                                              else "Installed") if have else "Not installed",
                                               "In Steam: game > Properties > Compatibility > proton-cachyos"
                                               if have and os_key != O.BAZZITE
                                               else "Open ProtonPlus to add or update Proton-CachyOS" if have
                                               else "Needs the CachyOS repos: run the Tweaks first" if not cmd else "",
                                               icon="input-gaming-symbolic", actions=acts)],
                       desc="CachyOS's Proton build (FSR 4 upgrade, extra fixes). " +
                            ("Installed with ProtonPlus from Flathub." if os_key == O.BAZZITE
                             else "proton-cachyos-slr from the CachyOS repo, plus ProtonPlus for other versions.")))
        rows = []
        self._opts = G.launch_options(os_key, gpu)
        for i, (title, why, opt) in enumerate(self._opts):
            rows.append(info(f"lo:{i}", title, why, value=opt, mono=True,
                             actions=[act(f"copy:{i}", icon="edit-copy-symbolic", tip="Copy")]))
        if gpu != "amd":
            rows.append(note("nofsr", "No FSR 4 here", "FSR 4 needs an AMD Radeon card, so it's left out"))
        import shutil
        if os_key == O.OMARCHY and not shutil.which("game-performance"):
            rows.append(note("nogp", "game-performance isn't installed yet",
                             "It comes with cachyos-settings: run the Tweaks first"))
        if os_key == O.BAZZITE:
            rows.append(note("bzgp", "No game-performance or gamemoderun on Bazzite",
                             "Bazzite doesn't ship GameMode, and gamemoderun stops games launching there"))
        out.append(sec("Steam launch options", rows,
                       desc="Click to copy, then paste into Steam: game > Properties > Launch Options. Use them with "
                            "proton-cachyos as the game's compatibility tool."))
        if not MANGOHUD_CONF.exists():
            sub, lab, en = "Not found in ~/.config/MangoHud yet", "Create config", True
        else:
            try:
                same = MANGOHUD_CONF.read_text() == mangohud_conf_text()
            except OSError:
                same = False
            sub, lab, en = (("Already there, and it matches this layout", "Already in place", False) if same else
                            ("Already there, with different settings. Replacing it keeps a backup copy",
                             "Replace with this", True))
        out.append(sec("MangoHud settings", [info("mh", "MangoHud.conf", sub, icon="text-x-generic-symbolic",
                                                  actions=[act("mangohud", lab, style="primary", enabled=en)])],
                       desc="Creates ~/.config/MangoHud/MangoHud.conf with your overlay layout: FPS and frametime, "
                            "CPU and GPU load and temperature, top centre, 180 FPS limit. It targets your discrete GPU."))
        return out

    def on_lo(self, rid, _v):
        return self.on_copy(rid, _v)

    def on_copy(self, rid, _v):
        o = self._opts[int(rid.split(":")[1])][2]
        return res(f"Copied: {o}", reload=False, copy=o)

    def on_installsel(self, *_):
        from core import GAMING_APPS, apps_job, multilib_enabled
        ids = self.picks()
        chosen = [a for a in GAMING_APPS if a["id"] in ids]
        if not chosen:
            return res(reload=False)
        if not multilib_enabled():
            return res("Enable [multilib] in /etc/pacman.conf first, then run: sudo pacman -Syu", reload=False)
        term = apps_job(chosen, "install")
        self.ctx.job()
        for k in [k for k in self.d if k.startswith("pick:")]:
            self.d.pop(k)
        return res(term_msg(term, f"Installing {len(chosen)} package group{'s' if len(chosen) > 1 else ''}"))

    def on_proton(self, *_):
        import gaming as G
        import osdetect as O
        from core import run_in_terminal
        t = run_in_terminal(f"{G.proton_script(O.current())}; echo; read -r -p 'Press Enter to close. ' _")
        self.ctx.job()
        return res(f"Installing in {t}" if t else "No terminal found", reload=False)

    def on_protonplus(self, *_):
        subprocess.Popen(["flatpak", "run", "com.vysp3r.ProtonPlus"], start_new_session=True)
        return res(reload=False)

    def on_mangohud(self, *_):
        from core import write_mangohud_conf
        _ok, msg = write_mangohud_conf()
        return res(msg)


# ================================================================ Terminal
SOURCES = ["Ones I already have", "Built-in logo", "A new ASCII or text file", "A new image"]
PROTOCOLS = [("auto", "Automatic"), ("kitty", "Kitty graphics (kitty, ghostty, WezTerm)"),
             ("kitty-direct", "Kitty graphics, direct"), ("sixel", "Sixel (foot, xterm)"),
             ("chafa", "Text blocks, any terminal"), ("iterm", "iTerm2 graphics")]


class Terminal(Page):
    key = "terminal"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.previews = {}   # Starship style: preview (made in the background, once)
        self.loading = False
        self.preset = None
        self.chosen = {"ascii": "", "image": ""}
        self.busy = False

    def left(self):
        super().left()
        self.chosen = {"ascii": "", "image": ""}

    def sections(self):
        import terminal as T
        return [self.colours(), self.myterm(), self.fastfetch(T), self.starship(T)]

    def _install(self, pkg, name, why):
        return note(f"need:{pkg}", f"{name} isn't installed", why, warn=True,
                    actions=[act(f"inst:{pkg}|{name}", "Install", style="primary")])

    def on_inst(self, rid, _v):
        from core import apps_job
        pkg, name = rid.split(":", 1)[1].split("|")
        term = apps_job([{"id": pkg, "name": name, "pkg": pkg}], "install")
        self.ctx.job()
        return res(term_msg(term, f"Installing {name}"), reload=False)

    def on_try(self, rid, _v):
        from core import run_in_terminal
        cmd = "fastfetch" if rid == "try:ff" else "$SHELL -i"
        ok = run_in_terminal(f"{cmd}; echo; read -r -p 'Press Enter to close. ' _")
        return res(None if ok else "No terminal found. Install kitty or foot.", reload=False)

    # ---- colours follow the wallpaper
    def colours(self):
        from core import load_config
        return sec("Colours", [
            switch("follow", "Follow the wallpaper", bool(load_config().get("term_colours")),
                   "Recolours fastfetch's keys and logo text, and Starship's prompt segments", enabled=not self.busy),
            info("now", "Recolour now", "Uses the current wallpaper once", actions=[act("recolour", "Recolour")])],
            desc="Fastfetch and Starship take their colours from your wallpaper and change when the wallpaper "
                 "does. Turning it off puts Starship back as it was.")

    def on_follow(self, _rid, v):
        import terminal as T
        want = bool(v)
        self.busy = True

        def done(r):
            self.busy = False
            self.ctx.toast(r[1])
            self.ctx.dirty(self.key)
        self.ctx.bg(lambda: T.set_follow_colours(want), done)
        return res()

    def on_recolour(self, *_):
        import terminal as T
        return res(T.sync_colours()[1], reload=False)

    # ---- my terminal setup
    def myterm(self):
        import myterm as M
        return sec("My terminal setup", [
            info("mt", "Setup", M.describe()),
            buttons("mt1", [("mt_save", "Save this PC's setup"), ("mt_export", "Export…"), ("mt_import", "Import…")]),
            buttons("mt2", [("mt_undo", "Put my old files back"), ("mt_apply", "Apply to this PC", "primary")])],
            desc="Your kitty, fish, Starship, fastfetch and btop look, on any PC: SpaceMono Nerd Font, 80% blurred "
                 "kitty, Catppuccin powerline prompt, fastfetch boxes. Your current files are backed up before "
                 "anything changes.")

    def on_mt_save(self, *_):
        import myterm as M
        return res(M.save_from_this_pc()[1])

    def on_mt_export(self, rid, v):
        if not isinstance(v, str) or not v:
            return pick("mt_export", "Export terminal setup", ["Terminal setup (*.tgz)"], save=True,
                        name="hyprsidius-terminal.tgz")
        import myterm as M
        return res(M.export(v)[1], reload=False)

    def on_mt_import(self, rid, v):
        if not isinstance(v, str) or not v:
            return pick("mt_import", "Choose a terminal setup file", ["Terminal setup (*.tgz *.tar.gz)"])
        import myterm as M
        return res(M.import_file(v)[1])

    def on_mt_undo(self, *_):
        import myterm as M
        ok, msg = M.restore_backup()
        return res(msg + (". Open a new terminal" if ok else ""), reload=False)

    def on_mt_apply(self, *_):
        import myterm as M
        from osdetect import current
        t = M.apply(current())
        return res(f"Applying in {t}" if t else "No terminal found", reload=False)

    # ---- fastfetch logo
    def fastfetch(self, T):
        rows = []
        if not T.have("fastfetch"):
            rows.append(self._install("fastfetch", "fastfetch", "Needed to show a logo in the terminal."))
        rows.append(info("ffcur", "In use now", T.ff_current_logo()))
        kind, src_now, logo = T.ff_current_parts()
        if kind == "builtin":
            rows.append(mono("ffcurprev", T.ff_preview_builtin(src_now) or "(install fastfetch to preview)"))
        existing = T.ff_existing()
        self._existing = existing
        k = int(self.v("ff_src", 0 if existing else 1))
        rows.append(choice("ff_src", "Logo from", SOURCES, k))
        ex_img = False
        if k == 0:
            ei = int(self.v("ff_ex", 0))
            rows.append(choice("ff_ex", "Your logos and images", [l for l, _p, _k in existing] or ["None found"], ei))
            if existing:
                _l, path, ekind = existing[min(ei, len(existing) - 1)]
                ex_img = ekind == "image"
                rows.append(image("ffexpic", path, 110) if ex_img else mono("ffexprev", T.ff_preview_file(path) or "(empty file)"))
        elif k == 1:
            names = T.ff_builtin_logos()
            self._names = names
            bi = int(self.v("ff_b", 0))
            rows.append(choice("ff_b", "Logo", names or ["None"], bi))
            rows.append(mono("ffbprev", (T.ff_preview_builtin(names[bi]) if names else "") or "(no preview)"
                             if T.have("fastfetch") else "Install fastfetch to preview"))
        elif k == 2:
            a = self.chosen["ascii"]
            rows.append(info("ffa", "ASCII or text file", Path(a).name if a else "Choose a .txt file with your artwork",
                             actions=[act("ff_pick_a", "Choose…")]))
            if a:
                rows.append(mono("ffaprev", T.ff_preview_file(a) or "(empty file)"))
        else:
            i = self.chosen["image"]
            rows.append(info("ffi", "Image", Path(i).name if i else "PNG, JPG, WebP or GIF. Needs a terminal that "
                                                                    "shows pictures", actions=[act("ff_pick_i", "Choose…")]))
            if i:
                rows.append(image("ffipic", i, 140))
        if k == 3 or (k == 0 and ex_img):
            pk = [p for p, _ in PROTOCOLS]
            rows.append(choice("ff_proto", "Show it with", [l for _, l in PROTOCOLS],
                               self.v("ff_proto", pk.index(logo.get("type")) if logo.get("type") in pk else 0)))
            rows.append(spin("ff_w", "Width", self.v("ff_w", float(logo.get("width") or 28)), 8, 120, 2,
                             subtitle="Characters"))
        ok = k == 1 or (k == 0 and bool(existing)) or (k == 2 and bool(self.chosen["ascii"])) or (
            k == 3 and bool(self.chosen["image"]))
        rows.append(buttons("ffb", [("ff_default", "Default logo"), ("try:ff", "Try it in a terminal"),
                                    ("ff_apply", "Use this logo", "primary", ok)]))
        return sec("fastfetch logo", rows, desc="The picture beside your system info when you run fastfetch.")

    def on_ff_pick_a(self, rid, v):
        if not isinstance(v, str) or not v:
            return pick("ff_pick_a", "Choose an ASCII art file", ["Text (*.txt *.ascii)", "All files (*)"])
        self.chosen["ascii"] = v
        return res()

    def on_ff_pick_i(self, rid, v):
        if not isinstance(v, str) or not v:
            return pick("ff_pick_i", "Choose an image", ["Images (*.png *.jpg *.jpeg *.webp *.gif)"],
                        folder=str(Path.home() / "Pictures"))
        self.chosen["image"] = v
        return res()

    def on_ff_apply(self, *_):
        import terminal as T
        k = int(self.v("ff_src", 0 if self._existing else 1))
        proto = PROTOCOLS[int(self.v("ff_proto", 0))][0]
        w = int(self.v("ff_w", 28))
        try:
            if k == 0:
                _l, path, kind = self._existing[int(self.v("ff_ex", 0))]
                if kind == "image":
                    T.ff_logo_image(path, proto, w)
                else:
                    T.ff_logo_existing(path)
            elif k == 1:
                T.ff_logo_builtin(self._names[int(self.v("ff_b", 0))])
            elif k == 2:
                T.ff_logo_ascii(self.chosen["ascii"])
            else:
                T.ff_logo_image(self.chosen["image"], proto, w)
        except (OSError, ValueError) as e:
            return res(f"Couldn't apply: {e}", reload=False)
        return res("fastfetch logo saved")

    def on_ff_default(self, *_):
        import terminal as T
        try:
            T.ff_write_logo(None)
        except OSError as e:
            return res(f"Couldn't apply: {e}", reload=False)
        return res("fastfetch uses its default logo")

    # ---- Starship
    def starship(self, T):
        rows = []
        if not T.have("starship"):
            rows.append(self._install("starship", "Starship", "Needed for the prompt styles."))
        rows.append(info("stcur", "In use now", T.starship_current()))
        if T.have("starship"):
            for sh, rc in T.starship_missing_shells():
                rows.append(note(f"sh:{sh}", f"{sh} doesn't start Starship",
                                 f"Only needed if you use {sh}. Adds the start-up line to {rc}",
                                 actions=[act(f"st_add:{sh}", f"Add to {sh}", style="primary")]))
        presets = T.starship_presets()
        if self.preset not in presets:
            self.preset = presets[0] if presets else None
        if presets and not self.previews and not self.loading:
            self.loading = True

            def work():
                return {n: T.starship_preview(n) for n in presets}

            def done(p):
                self.previews = {n: (pango_to_html(m) if m else "(preview needs Starship installed)")
                                 for n, m in p.items()}
                self.loading = False
                self.ctx.dirty(self.key)
            self.ctx.bg(work, done)
        for n in presets:
            rows.append(option(f"st:{n}", n, n == self.preset, self.previews.get(n, "…"), T.STARSHIP_NOTES.get(n)))
        rows.append(buttons("stb", [("st_file", "Use my own file…"), ("try:sh", "Try it in a terminal"),
                                    ("st_use", "Use this style", "primary", bool(presets))]))
        return sec("Starship prompt", rows, desc="Pick a ready-made style, or use your own starship.toml. A copy of "
                                                 "your current file is kept before anything changes.")

    def on_st(self, rid, _v):
        self.preset = rid.split(":", 1)[1]
        return res()

    def on_st_add(self, rid, _v):
        import terminal as T
        return res(T.starship_add_to_shell(rid.split(":", 1)[1])[1])

    def on_st_use(self, *_):
        import terminal as T
        return res(T.starship_apply_preset(self.preset)[1])

    def on_st_file(self, rid, v):
        if not isinstance(v, str) or not v:
            return pick("st_file", "Choose a starship.toml", ["Starship config (*.toml)"])
        import terminal as T
        return res(T.starship_apply_file(v)[1])


class ArtCraft(Page):
    key = "artcraft"

    def sections(self):
        import artcraft as A
        have = A.installed_ids()
        rows = [info(f"ac:{fid}", name, why + (" · installed" if fid in have else ""),
                     icon="applications-graphics-symbolic", badge="Installed" if fid in have else None,
                     actions=[act(f"acinst:{fid}", "Reinstall" if fid in have else "Install",
                                  style=None if fid in have else "primary")]) for fid, name, why in A.APPS]
        more = []
        if have & {a[0] for a in A.APPS}:
            more.append(info("acupd", "Update ArtCraft apps", actions=[act("acupdate", "Update")]))
        more.append(info("acurl", "ArtCraft on Linux", A.URL, actions=[act("acopen", "Open")]))
        return [sec("ArtCraft", rows, desc="Open-source creative apps (image, vector, video, PDF and more). The "
                                           "launcher installs and updates the rest. Installed from ArtCraft's own "
                                           "Flatpak repository, for your user only."),
                sec("", more)]

    def on_acinst(self, rid, _v):
        import artcraft as A
        ok = A.install([rid.split(":", 1)[1]])
        self.ctx.job()
        return res("Installing in a terminal" if ok else "No terminal found", reload=False)

    def on_acupdate(self, *_):
        import artcraft as A
        A.update()
        self.ctx.job()
        return res(reload=False)

    def on_acopen(self, *_):
        import artcraft as A
        return res(reload=False, open_url=A.URL)


class KdeApps(Page):
    key = "kdeapps"

    def sections(self):
        import kde as K
        import osdetect as O
        cur = O.current()
        how = ("Flathub for Discord and Spotify, Homebrew for Starship and fastfetch, rpm-ostree for kitty and Helium "
               "(those two need a reboot)" if cur == O.BAZZITE else "Official repos first, the AUR only for Helium")
        rows = []
        for a in K.KDE_APPS:
            aid, name, summary, _b, _f = a
            have = K.app_installed(a)
            blocked = aid == "luciole" and cur == O.BAZZITE
            rows.append(check(f"k:{aid}", name, self.v(f"k:{aid}", not have and not blocked),
                              ("Installed · " if have else "") + summary, enabled=not blocked))
        return [sec("Your apps", rows, desc=how, actions=[act("kinstall", "Install selected", style="primary")])]

    def on_kinstall(self, *_):
        import kde as K
        import osdetect as O
        cur = O.current()
        ids = []
        for a in K.KDE_APPS:
            aid = a[0]
            default = not K.app_installed(a) and not (aid == "luciole" and cur == O.BAZZITE)
            if self.v(f"k:{aid}", default):
                ids.append(aid)
        if not ids:
            return res("Nothing ticked", reload=False)
        t = K.install_apps(ids, cur)
        self.ctx.job()
        return res(f"Installing in {t}" if t else "No terminal found", reload=False)
