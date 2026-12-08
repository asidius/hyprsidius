#!/usr/bin/env bash
# Noir Glass v1.6.6 (Bazzite edition) - monochrome frosted-glass rice for Bazzite KDE (Plasma 6, Wayland)
# Bazzite is image-based: system packages are layered with rpm-ostree and need ONE reboot.
# Run ./install.sh, reboot, run ./install.sh again (second run finds the KWin effects and switches them on).
# Usage:  ./install.sh            full install (packages + theme + panels)
#         ./install.sh --no-pkgs  skip package install
#         ./install.sh --no-panels keep your current panels/widgets
#         ./install.sh --no-login   leave the boot login screen alone
#         ./install.sh --stock-lock keep KDE's own lock screen (skip the smooth Noir Glass one)
set -uo pipefail
# no "set -e": one failed optional step (missing folder, no match, AUR hiccup) must never stop
# the rest of the install. Failures are reported instead.
trap 'warn "step failed (line $LINENO): $BASH_COMMAND - continuing"' ERR

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${XDG_CONFIG_HOME:-$HOME/.config}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
BACKUP="$CFG/noirglass-backup-$(date +%Y%m%d-%H%M%S)"
UI_FONT="${UI_FONT:-JetBrainsMono Nerd Font}"
DO_PKGS=1; DO_PANELS=1; DO_LOCK=1; DO_LOGIN=1
for a in "$@"; do case "$a" in --no-pkgs) DO_PKGS=0;; --no-panels) DO_PANELS=0;; --stock-lock) DO_LOCK=0;; --no-login) DO_LOGIN=0;; esac; done

say(){ printf '\033[1;97m::\033[0m %s\n' "$*"; }
warn(){ printf '\033[1;33m!!\033[0m %s\n' "$*"; }
kw(){ kwriteconfig6 "$@"; }
backup(){ for p in "$@"; do [ -e "$p" ] && { mkdir -p "$BACKUP"; cp -a "$p" "$BACKUP/" ; } ; done; return 0; }

# qdbus is called qdbus-qt6 on Fedora/Bazzite
QDBUS="$(command -v qdbus6 || command -v qdbus-qt6 || command -v qdbus || echo qdbus6)"
qdbus6(){ "$QDBUS" "$@"; }
[ -f /run/ostree-booted ] || warn "This is the Bazzite edition; on CachyOS/Arch use the normal Noir Glass zip."

# ---------------------------------------------------------------- packages
if [ "$DO_PKGS" = 1 ]; then
  FV="$(rpm -E %fedora 2>/dev/null || echo 0)"
  say "System packages (rpm-ostree, Fedora $FV): Kvantum, kitty, Better Blur DX, Rounded Corners"
  # COPR repos for the two KWin effects (dropped into /etc/yum.repos.d, the Bazzite-documented way)
  addcopr(){ local o="$1" p="$2" f="/etc/yum.repos.d/_copr_$1-$2.repo"
    [ -f "$f" ] && return 0
    curl -fsSL "https://copr.fedorainfracloud.org/coprs/$o/$p/repo/fedora-$FV/$o-$p-fedora-$FV.repo" -o /tmp/ng.repo \
      && sudo install -m644 /tmp/ng.repo "$f" || warn "could not add COPR $o/$p"; rm -f /tmp/ng.repo; }
  addcopr infinality kwin-effects-better-blur-dx
  addcopr matinlotfali KDE-Rounded-Corners
  LAYER=()
  for p in kvantum kitty kwin-effects-better-blur-dx kwin-effect-roundcorners; do
    rpm -q "$p" >/dev/null 2>&1 || LAYER+=("$p")
  done
  if [ ${#LAYER[@]} -gt 0 ]; then
    # all at once (one new deployment); if the effects clash with Bazzite's KWin build, retry without them
    if sudo rpm-ostree install --idempotent --allow-inactive "${LAYER[@]}"; then NEED_REBOOT=1
    else
      warn "layering failed - retrying with only Kvantum + kitty (KWin effects may not match Bazzite's KWin yet)"
      sudo rpm-ostree install --idempotent --allow-inactive kvantum kitty && NEED_REBOOT=1
    fi
  fi

  say "User packages (Homebrew, no reboot): starship, btop, imagemagick"
  BREW="$(command -v brew || echo /home/linuxbrew/.linuxbrew/bin/brew)"
  if [ -x "$BREW" ]; then "$BREW" install starship btop imagemagick || warn "brew: some packages failed"
  else warn "Homebrew not found - install starship/btop/imagemagick yourself"; fi
  export PATH="/home/linuxbrew/.linuxbrew/bin:$PATH"

  say "Fonts: JetBrainsMono Nerd Font + Nerd Font symbols (~/.local/share/fonts)"
  FD="$DATA/fonts/NerdFonts"; mkdir -p "$FD"
  for z in JetBrainsMono NerdFontsSymbolsOnly; do
    ls "$FD"/${z}* >/dev/null 2>&1 && continue
    curl -fsSL "https://github.com/ryanoasis/nerd-fonts/releases/latest/download/$z.tar.xz" -o "/tmp/$z.tar.xz" \
      && mkdir -p "$FD/$z" && tar -xJf "/tmp/$z.tar.xz" -C "$FD/$z" && rm -f "/tmp/$z.tar.xz" || warn "font $z failed"
  done
  fc-cache -f "$DATA/fonts" >/dev/null 2>&1 || true

  say "Cursor: WhiteSur (~/.local/share/icons)"
  if [ ! -d "$DATA/icons/WhiteSur-cursors" ]; then
    tmp="$(mktemp -d)"
    git clone --depth 1 https://github.com/vinceliuice/WhiteSur-cursors "$tmp/c" >/dev/null 2>&1 \
      && mkdir -p "$DATA/icons" && cp -r "$tmp/c/dist" "$DATA/icons/WhiteSur-cursors" || warn "cursor download failed"
    rm -rf "$tmp"
  fi
fi

# ---------------------------------------------------------------- backups
say "Backing up current configs -> $BACKUP"
backup "$CFG/kdeglobals" "$CFG/kwinrc" "$CFG/plasmashellrc" "$CFG/plasma-org.kde.plasma.desktop-appletsrc" "$CFG/plasma-org.noirglass.desktop-appletsrc" \
       "$CFG/Kvantum/kvantum.kvconfig" "$CFG/kscreenlockerrc" "$CFG/plasmarc" "$CFG/kitty" "$CFG/fastfetch" "$CFG/starship.toml" "$CFG/fish/conf.d" "$CFG/btop/btop.conf"

# ---------------------------------------------------------------- files
say "Copying theme files"
mkdir -p "$DATA/color-schemes" "$DATA/aurorae/themes" "$CFG/Kvantum" "$CFG/kitty" "$CFG/fastfetch" \
         "$CFG/fish/conf.d" "$CFG/btop/themes" "$DATA/wallpapers" "$HOME/.local/bin" "$CFG/panel-colorizer/presets"
cp "$HERE/kde/color-schemes/NoirGlass.colors" "$DATA/color-schemes/"
rm -rf "$DATA/aurorae/themes/NoirGlass";  cp -r "$HERE/kde/aurorae/NoirGlass" "$DATA/aurorae/themes/"
rm -rf "$CFG/Kvantum/NoirGlass";          cp -r "$HERE/kde/Kvantum/NoirGlass" "$CFG/Kvantum/"
mkdir -p "$DATA/plasma/desktoptheme"
rm -rf "$DATA/plasma/desktoptheme/NoirGlass"; cp -r "$HERE/kde/plasma/NoirGlass" "$DATA/plasma/desktoptheme/"
cp "$HERE/kitty/"*.conf "$CFG/kitty/"
cp "$HERE/fastfetch/config.jsonc" "$CFG/fastfetch/"
cp "$HERE/fastfetch/logo.png" "$CFG/fastfetch/logo.png"
cp "$HERE/fish/conf.d/noirglass.fish" "$CFG/fish/conf.d/"
mkdir -p "$HOME/.bashrc.d"; cp "$HERE/bash/noirglass.sh" "$HOME/.bashrc.d/noirglass.sh"
# kitty starts fish when you have it, otherwise bash (Bazzite default)
command -v fish >/dev/null || sed -i 's/^shell fish -C noirglass_greet$/shell bash/' "$CFG/kitty/kitty.conf"
rm -f "$CFG/fish/conf.d/jinx.fish"   # only one theme's shell colours at a time
cp "$HERE/starship/starship.toml" "$CFG/starship.toml"
cp "$HERE/btop/themes/noirglass.theme" "$CFG/btop/themes/"
cp "$HERE/wallpaper/noirglass-ridge.png" "$HERE/wallpaper/noirglass-lock.png" "$DATA/wallpapers/"
install -m755 "$HERE/bin/noirglass-dither" "$HOME/.local/bin/"
[ -d "$HERE/panel-colorizer/Noir Glass" ] && cp -r "$HERE/panel-colorizer/Noir Glass" "$CFG/panel-colorizer/presets/"
[ -f "$CFG/btop/btop.conf" ] && sed -i 's/^color_theme = .*/color_theme = "noirglass"/; s/^theme_background = .*/theme_background = false/' "$CFG/btop/btop.conf"

# ---------------------------------------------------------------- KDE look
say "Applying colours, style, fonts, cursor"
plasma-apply-colorscheme NoirGlass >/dev/null || true
plasma-apply-desktoptheme NoirGlass >/dev/null || true
printf '[General]\ntheme=NoirGlass\n' > "$CFG/Kvantum/kvantum.kvconfig"
kw --file kdeglobals --group KDE --key widgetStyle kvantum
kw --file kdeglobals --group KDE --key AnimationDurationFactor 0.7
F="$UI_FONT"
kw --file kdeglobals --group General --key font                 "$F,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
kw --file kdeglobals --group General --key menuFont             "$F,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
kw --file kdeglobals --group General --key toolBarFont          "$F,9,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
kw --file kdeglobals --group General --key smallestReadableFont "$F,8,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
kw --file kdeglobals --group General --key fixed                "$F,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
kw --file kdeglobals --group WM      --key activeFont           "$F,10,-1,5,500,0,0,0,0,0,0,0,0,0,0,1"
command -v plasma-apply-cursortheme >/dev/null && { plasma-apply-cursortheme WhiteSur-cursors >/dev/null 2>&1 || true; }
kw --file kcminputrc --group Mouse --key cursorSize 24

# ---------------------------------------------------------------- window decoration
say "Window decoration: Noir Glass (aurorae)"
kw --file kwinrc --group org.kde.kdecoration2 --key library   org.kde.kwin.aurorae
kw --file kwinrc --group org.kde.kdecoration2 --key theme     __aurorae__svg__NoirGlass
kw --file kwinrc --group org.kde.kdecoration2 --key BorderSize None
kw --file kwinrc --group org.kde.kdecoration2 --key BorderSizeAuto false
kw --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnLeft  M
kw --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnRight IAX
kw --file auroraerc --group NoirGlass --key ButtonSize 1

# ---------------------------------------------------------------- KWin effects
say "KWin: Better Blur DX + rounded corners"
CLASSES="$(printf '%s\n' kitty org.kde.dolphin dolphin org.kde.konsole systemsettings org.kde.systemsettings \
  org.kde.kate kate org.kde.ark ark org.kde.gwenview org.kde.discover plasma-discover org.kde.kcalc kcalc \
  org.kde.spectacle zen zen-browser org.kde.plasma-systemmonitor org.kde.partitionmanager)"
if find /usr/lib*/qt6/plugins -name 'better_blur_dx.so' 2>/dev/null | grep -q .; then
  kw --file kwinrc --group Plugins --key blurEnabled false
  kw --file kwinrc --group Plugins --key better_blur_dxEnabled true
  HAVE_BB=1
else
  warn "Better Blur DX not installed - using KDE's stock blur for now (re-run after installing it)"
  kw --file kwinrc --group Plugins --key blurEnabled true
  kw --file kwinrc --group Plugins --key better_blur_dxEnabled false
  kw --file kwinrc --group Effect-blur --key BlurStrength 10
  kw --file kwinrc --group Effect-blur --key NoiseStrength 4
  HAVE_BB=0
fi
kw --file kwinrc --group Plugins --key kwin4_effect_shapecornersEnabled true
kw --file kwinrc --group Plugins --key contrastEnabled false

G=Effect-better-blur-dx
kw --file kwinrc --group $G --key BlurStrength 9
kw --file kwinrc --group $G --key NoiseStrength 3
kw --file kwinrc --group $G --key Brightness 55
kw --file kwinrc --group $G --key Saturation 0
kw --file kwinrc --group $G --key Contrast 110
kw --file kwinrc --group $G --key ForceContrastParams true
kw --file kwinrc --group $G --key CornerRadius 12
kw --file kwinrc --group $G --key WindowClasses "$CLASSES"
kw --file kwinrc --group $G --key BlurMatching true
kw --file kwinrc --group $G --key BlurNonMatching false
kw --file kwinrc --group $G --key BlurDecorations true
kw --file kwinrc --group $G --key BlurMenus true
kw --file kwinrc --group $G --key BlurDocks true
kw --file kwinrc --group $G --key RefractionStrength 6
kw --file kwinrc --group $G --key RefractionEdgeSize 14
kw --file kwinrc --group $G --key RefractionCornerRadius 12
kw --file kwinrc --group $G --key RefractionRGBFringing 0

R=Round-Corners
kw --file kwinrc --group $R --key Size 12
kw --file kwinrc --group $R --key InactiveCornerRadius 12
kw --file kwinrc --group $R --key UseSquircleShape true
kw --file kwinrc --group $R --key AnimationDuration 60
kw --file kwinrc --group $R --key OutlineThickness 2
kw --file kwinrc --group $R --key InactiveOutlineThickness 1
kw --file kwinrc --group $R --key ActiveOutlineUseCustom true
kw --file kwinrc --group $R --key InactiveOutlineUseCustom true
kw --file kwinrc --group $R --key OutlineColor 160,160,166
kw --file kwinrc --group $R --key ActiveOutlineAlpha 230
kw --file kwinrc --group $R --key InactiveOutlineColor 255,255,255
kw --file kwinrc --group $R --key InactiveOutlineAlpha 28
kw --file kwinrc --group $R --key SecondOutlineThickness 0
kw --file kwinrc --group $R --key InactiveSecondOutlineThickness 0
kw --file kwinrc --group $R --key UseNativeDecorationShadows false
kw --file kwinrc --group $R --key ShadowSize 50
kw --file kwinrc --group $R --key InactiveShadowSize 30
kw --file kwinrc --group $R --key ActiveShadowAlpha 160
kw --file kwinrc --group $R --key DisableRoundMaximize true
kw --file kwinrc --group $R --key DisableOutlineMaximize true
kw --file kwinrc --group $R --key DisableRoundFullScreen true
kw --file kwinrc --group $R --key DisableOutlineFullScreen true

# ---------------------------------------------------------------- unfocused windows
# focused window pops via dimmed text, fainter outline and smaller shadow.
# KWin's translucency effect stays OFF (made videos see-through and stacked windows messy)
kw --file kwinrc --group Plugins --key translucencyEnabled false
kw --file kwinrc --group $R --key InactiveShadowSize 22
kw --file kwinrc --group $R --key InactiveShadowAlpha 70

# ---------------------------------------------------------------- lock screen
say "Lock screen: frosted wallpaper + Noir Glass style"
LOCK="$DATA/wallpapers/noirglass-lock.png"
kw --file kscreenlockerrc --group Greeter --key WallpaperPlugin org.kde.image
kw --file kscreenlockerrc --group Greeter --group Wallpaper --group org.kde.image --group General --key Image "file://$LOCK"
kw --file kscreenlockerrc --group Greeter --group Wallpaper --group org.kde.image --group General --key PreviewImage "file://$LOCK"
kw --file kscreenlockerrc --group Greeter --group Wallpaper --group org.kde.image --group General --key FillMode 2
kw --file kscreenlockerrc --group Greeter --group LnF --group General --key showMediaControls true
kw --file kscreenlockerrc --group Greeter --group LnF --group General --key alwaysShowClock true

# ---------------------------------------------------------------- Dolphin
kw --file dolphinrc --group General --key ShowFullPath false
kw --file dolphinrc --group General --key ShowStatusBar true
kw --file dolphinrc --group IconsMode --key IconSize 80

# ---------------------------------------------------------------- panels + wallpaper
WP="$DATA/wallpapers/noirglass-ridge.png"
SHELLPKG="$(kreadconfig6 --file plasmashellrc --group Shell --key ShellPackage --default org.kde.plasma.desktop 2>/dev/null || echo org.kde.plasma.desktop)"
APPLETSRC="$CFG/plasma-$SHELLPKG-appletsrc"
# dock pins: keep whatever you have pinned now; first-time default is Dolphin, kitty, Claude, Discord, Steam
PINNED="applications:org.kde.dolphin.desktop,applications:kitty.desktop,applications:helium.desktop,applications:discord.desktop,applications:steam.desktop"
if [ -f "$APPLETSRC" ]; then
  cur="$(grep -m1 '^launchers=' "$APPLETSRC" 2>/dev/null | cut -d= -f2- || true)"
  [ -n "$cur" ] && PINNED="$cur"
fi
# launcher icon: full path to the first Bazzite/Fedora logo found (plain/symbolic SVG first).
# A full path works even when that icon lives in a theme you are not using.
KICON=start-here-kde-symbolic
for pat in 'bazzite-logo*symbolic*.svg' '*bazzite*symbolic*.svg' 'bazzite*.svg' '*bazzite*.svg' 'fedora-logo-icon.svg' '*fedora*symbolic*.svg' '*bazzite*.png'; do
  f="$(find /usr/share/icons "$DATA/icons" "$HOME/.icons" /usr/share/pixmaps -iname "$pat" 2>/dev/null | sort | head -1 || true)"
  [ -n "$f" ] && { KICON="$f"; break; }
done
say "Launcher icon: $KICON"
# apply to launchers on existing panels too
qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript \
  "panels().forEach(function(p){p.widgets('org.kde.plasma.kickoff').forEach(function(w){w.currentConfigGroup=['General'];w.writeConfig('icon','$KICON');w.reloadConfig();});});" >/dev/null 2>&1 || true
if [ "$DO_PANELS" = 1 ]; then
  say "Rebuilding panels (top bar + floating dock)"
  qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript \
    "$(sed -e "s|WALLPAPER_PATH|$WP|" -e "s|KICKOFF_ICON|$KICON|" -e "s|PINNED_LAUNCHERS|$PINNED|" "$HERE/kde/panel-layout.js")" >/dev/null
  sleep 2
else
  plasma-apply-wallpaperimage "$WP" >/dev/null || true
fi
# translucent panels so the blur shows through (new or existing panels)
if [ -f "$APPLETSRC" ]; then
  for id in $(awk '/^\[Containments\]\[[0-9]+\]$/{gsub(/[^0-9]/,"");c=$0} /^plugin=org\.kde\.panel$/{print c}' \
              "$APPLETSRC" | sort -u); do
    kw --file plasmashellrc --group PlasmaViews --group "Panel $id" --key panelOpacity 2
  done
fi

# smooth Noir Glass lock screen (on by default; --stock-lock skips it)
if [ "$SHELLPKG" = org.noirglass.desktop ]; then
  mkdir -p "$DATA/plasma/shells"
  rm -rf "$DATA/plasma/shells/org.noirglass.desktop"; cp -r "$HERE/kde/shell/org.noirglass.desktop" "$DATA/plasma/shells/"
elif [ "$DO_LOCK" = 1 ]; then
  say "Enabling the smooth Noir Glass lock screen"
  sleep 2   # let plasmashell finish writing the new panel layout first
  bash "$HERE/lockscreen-enable.sh" || warn "lock screen step failed - run ./lockscreen-enable.sh later"
fi

# ---------------------------------------------------------------- boot login screen (Plasma Login Manager)
if [ "$DO_LOGIN" = 1 ]; then
  say "Login screen (asks for your password)"
  bash "$HERE/login-apply.sh" || warn "login screen step failed - run ./login-apply.sh later"
fi

# ---------------------------------------------------------------- reload
say "Reloading KWin + Plasma"
rm -rf "$HOME/.cache/plasma_theme_NoirGlass"* "$HOME/.cache/ksvg-elements"* "$HOME/.cache/plasmashell/qmlcache" 2>/dev/null || true
qdbus6 org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true
for e in better_blur_dx kwin4_effect_shapecorners; do
  qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.unloadEffect $e >/dev/null 2>&1 || true
  qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.loadEffect   $e >/dev/null 2>&1 || true
done
qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.unloadEffect translucency >/dev/null 2>&1 || true
if [ "${HAVE_BB:-0}" = 1 ]; then
  qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.unloadEffect blur >/dev/null 2>&1 || true
else
  qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.loadEffect blur >/dev/null 2>&1 || true
fi
# force the decoration to re-read the new SVG
kw --file kwinrc --group org.kde.kdecoration2 --key theme __aurorae__svg__NoirGlass
qdbus6 org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true
(kquitapp6 plasmashell >/dev/null 2>&1 || true; sleep 1; kstart plasmashell >/dev/null 2>&1 &)

if [ "${NEED_REBOOT:-0}" = 1 ]; then
  say "Packages were layered: REBOOT, then run ./install.sh --no-pkgs once more (turns on Kvantum, Better Blur DX, Rounded Corners)."
else
  say "Done. Log out/in once so every app picks up Kvantum + fonts."
fi
echo "   Icons: System Settings > Colors & Themes > Icons > Get New > 'Yet Another Monochrome Icon Set'"
echo "   Lock screen preview: /usr/libexec/kscreenlocker_greet --testing   (undo custom lock: ./lockscreen-disable.sh)"
echo "   Custom logo: noirglass-dither ~/Pictures/some-image.png"
echo "   Backup: $BACKUP"
