-- Noir Glass window rules (from your Omarchy rules): app homes, gaming workspace, floats, glass for Electron apps.
local function rule(t) local ok, err = pcall(hl.window_rule, t); if not ok then NG.warn("window rule: " .. tostring(err)) end end
local sec = NG.secondary or NG.primary

-- Electron/CEF apps draw solid windows, so Hyprland makes the whole window see-through (blur needs ignore_opacity)
rule({ match = { class = "^(discord|vesktop|[Ss]potify|spotify-launcher|steam|heroic|net\\.lutris\\.Lutris|faugus.*)$" }, opacity = "0.9 0.8" })

-- app homes: Firefox 2, Discord 3, Steam 4, Spotify / cliamp 5 (silent = no focus steal)
rule({ match = { class = "^(firefox|org\\.mozilla\\.firefox)$" }, workspace = "2" })
rule({ match = { class = "^(discord|vesktop)$" }, workspace = "3 silent" })
rule({ match = { class = "^steam$", title = "^Steam$" }, workspace = "4 silent", tile = true })
rule({ match = { title = "^Friends List$" }, workspace = "4 silent", float = true })
rule({ match = { class = "^[Ss]potify$" }, workspace = "5 silent" })
rule({ match = { title = "cliamp" }, workspace = "5 silent" })

-- games: gaming workspace on the main monitor, fullscreen, tearing-safe
local games = "(?i)^(steam_app.*|gamescope|fortnite.*|.*-win64-shipping\\.exe)$"
rule({ match = { content = "game" }, workspace = "name:gaming" })
rule({ match = { class = games }, workspace = "name:gaming" })
rule({ match = { class = "^steam$", title = "^Launching\\.{3}$" }, float = true, center = true, workspace = "name:gaming" })
rule({ match = { class = games, title = "^(.+)$" }, content = "game", fullscreen_state = 2, sync_fullscreen = true })

-- floating: Luciole, Noctalia settings, calculator, utilities, dialogs
rule({ match = { class = "^dev\\.noctalia\\.luciole$", title = "negative:^(Open|Save|Choose).*$" }, float = true,
       size = { "monitor_w*0.50", "monitor_h*0.55" }, center = true })
rule({ match = { class = "^(dev\\.)?(noctalia\\.Noctalia(\\.Settings)?)$" }, float = true, size = { "monitor_w*0.70", "monitor_h*0.70" } })
rule({ match = { class = "^(.*[Cc]alc.*)$" }, float = true, size = { "max(monitor_w, monitor_h)*0.17", "min(monitor_w, monitor_h)*0.43" } })
rule({ match = { class = "(?i)^org\\.gnome\\.gthumb$" }, float = true, size = { 1200, 780 } })
for _, m in ipairs({
  { class = "^(kvantummanager|qt[56]ct|nwg-look)$" },
  { class = "^(org\\.pulseaudio\\.pavucontrol|pavucontrol|blueman-manager|nm-applet|nm-connection-editor)$" },
  { title = "^(Winetricks.*|Protontricks.*)$" },
  { title = "^(Open|Open File|Authentication Required|Choose Files|Save As|Confirm to replace files|File Operation Progress|File Upload)(.*)$" },
  { class = "^([Xx]dg-desktop-portal-gtk|hyprland-share-picker)$" },
}) do rule({ match = m, float = true }) end

-- Picture-in-Picture
rule({ match = { title = "^([Pp]icture[-\\s]?[Ii]n[-\\s]?[Pp]icture)(.*)$" }, float = true, pin = true, keep_aspect_ratio = true,
       size = { "max(monitor_w, monitor_h)*0.25", "min(monitor_w, monitor_h)*0.25" } })

-- video and pictures stay solid
rule({ match = { class = "^(mpv|org\\.kde\\.haruna|.*vlc.*|.*plex.*|org\\.kde\\.gwenview)$" }, opacity = "1.0 override" })
