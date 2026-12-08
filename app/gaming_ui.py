"""Gaming page parts for every setup: Proton-CachyOS installer and one-click Steam launch options."""

import shlex
import shutil
import subprocess

from gi.repository import Adw, Gdk, GLib, Gtk

import osdetect as O

esc = GLib.markup_escape_text


def _btn(label, cb, style=None):
    b = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
    if style:
        b.add_css_class(style)
    b.connect("clicked", lambda *_: cb())
    return b


def _pkg(name):
    return subprocess.run(["pacman", "-Qq", name], capture_output=True).returncode == 0 if shutil.which("pacman") else False


def _flatpak(app):
    if not shutil.which("flatpak"):
        return False
    try:
        return app in subprocess.run(["flatpak", "list", "--app", "--columns=application"], capture_output=True,
                                     text=True, timeout=10).stdout.split()
    except Exception:
        return False


def _cachy_repos():
    try:
        return any(l.startswith("[cachyos") for l in open("/etc/pacman.conf").read().splitlines())
    except OSError:
        return False


def proton_installed(os_key):
    if os_key == O.BAZZITE:
        return _flatpak("com.vysp3r.ProtonPlus")
    return _pkg("proton-cachyos-slr") or _pkg("proton-cachyos")


def proton_script(os_key):
    """Shell commands that install Proton-CachyOS (and ProtonPlus to manage versions). '' if it can't here."""
    if os_key == O.BAZZITE:
        return ("flatpak install -y --user flathub com.vysp3r.ProtonPlus && echo && "
                "echo 'Open ProtonPlus, pick Steam, add Proton-CachyOS, then restart Steam.'")
    if os_key == O.OMARCHY and not _cachy_repos():
        return ""
    return ("p=proton-cachyos-slr; pacman -Si $p >/dev/null 2>&1 || p=proton-cachyos; "
            "sudo env OMARCHY_ALLOW_DIRECT_PACMAN=1 pacman -S --needed --noconfirm $p protonplus "
            "&& echo && echo 'Restart Steam, then pick proton-cachyos per game (Properties > Compatibility).'")


def launch_options(os_key, gpu):
    """[(title, why, option)] best first."""
    amd = gpu == "amd"
    fsr = "PROTON_FSR4_UPGRADE=1 " if amd else ""
    if os_key == O.BAZZITE:  # GameMode isn't on Bazzite and gamemoderun stops games launching there
        rows = [("Best default", "FSR 4 for games with FSR 3.1 or newer" if amd else "Plain Proton", f"{fsr}%command%"),
                ("With MangoHud", "Same, plus your overlay", f"{fsr}MANGOHUD=1 %command%")]
        lead = f"{fsr}"
    else:
        rows = [("Best default", ("FSR 4 for games with FSR 3.1 or newer, and " if amd else "") +
                 "performance mode while the game runs", f"{fsr}game-performance %command%"),
                ("With MangoHud", "Same, plus your overlay", f"{fsr}game-performance mangohud %command%")]
        lead = f"{fsr}game-performance "
    rows.append(("If a game hangs or the audio drifts", "Turns off NTSYNC for that game",
                 f"PROTON_NO_NTSYNC=1 {lead}%command%"))
    return rows


def build_groups(win, page):
    from core import gpu_vendor, run_in_terminal
    os_key = O.current()

    # Proton-CachyOS
    pg = Adw.PreferencesGroup(title="Proton-CachyOS",
                              description="CachyOS's Proton build (FSR 4 upgrade, extra fixes). " +
                              ("Installed with ProtonPlus from Flathub." if os_key == O.BAZZITE
                               else "proton-cachyos-slr from the CachyOS repo, plus ProtonPlus for other versions."))
    page.add(pg)
    have = proton_installed(os_key)
    cmd = proton_script(os_key)
    r = Adw.ActionRow(title=("ProtonPlus installed" if os_key == O.BAZZITE else "Installed") if have else "Not installed",
                      subtitle=esc("In Steam: game > Properties > Compatibility > proton-cachyos" if have and os_key != O.BAZZITE
                                   else "Open ProtonPlus to add or update Proton-CachyOS" if have
                                   else "Needs the CachyOS repos: run the Tweaks first" if not cmd else ""),
                      subtitle_lines=0)
    pg.add(r)

    def install():
        t = run_in_terminal(f"{cmd}; echo; read -r -p 'Press Enter to close. ' _")
        win._job = True
        win.toast(f"Installing in {t}" if t else "No terminal found")
    if cmd:
        r.add_suffix(_btn("Reinstall" if have else "Install", install, None if have else "suggested-action"))
    if os_key == O.BAZZITE and have:
        r.add_suffix(_btn("Open ProtonPlus", lambda: subprocess.Popen(
            ["flatpak", "run", "com.vysp3r.ProtonPlus"], start_new_session=True)))

    # launch options
    gpu = gpu_vendor()
    lg = Adw.PreferencesGroup(title="Steam launch options",
                              description="Click to copy, then paste into Steam: game > Properties > Launch Options. "
                                          "Use them with proton-cachyos as the game's compatibility tool.")
    page.add(lg)
    for title, why, opt in launch_options(os_key, gpu):
        row = Adw.ActionRow(title=esc(title), subtitle=esc(f"{opt}\n{why}"), subtitle_lines=0)
        row.add_css_class("property")

        def copy(o=opt):
            Gdk.Display.get_default().get_clipboard().set(o)
            win.toast(f"Copied: {o}")
        b = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Copy")
        b.add_css_class("flat")
        b.connect("clicked", lambda *_, c=copy: c())
        row.add_suffix(b)
        row.set_activatable_widget(b)
        lg.add(row)
    if gpu != "amd":
        n = Adw.ActionRow(title="No FSR 4 here", subtitle="FSR 4 needs an AMD Radeon card, so it's left out")
        lg.add(n)
    if os_key == O.OMARCHY and not shutil.which("game-performance"):
        n = Adw.ActionRow(title="game-performance isn't installed yet",
                          subtitle="It comes with cachyos-settings: run the Tweaks first", subtitle_lines=0)
        n.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        lg.add(n)
    if os_key == O.BAZZITE:
        n = Adw.ActionRow(title="No game-performance or gamemoderun on Bazzite",
                          subtitle="Bazzite doesn't ship GameMode, and gamemoderun stops games launching there",
                          subtitle_lines=0)
        n.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        lg.add(n)


def quote(s):
    return shlex.quote(s)
