-- Noir Glass look: black frosted glass, thin white-alpha borders, 12 px corners, soft shadows.

local function cfg(t) local ok, err = pcall(hl.config, t); if not ok then NG.warn("config: " .. tostring(err)) end end

cfg({
  general = {
    gaps_in = 4,
    gaps_out = 8,
    border_size = 1,
    layout = "dwindle",
    allow_tearing = false,        -- as in your Omarchy/CachyOS baseline
    col = {
      active_border = "rgba(ffffff40)",
      inactive_border = "rgba(ffffff14)",
    },
  },
})

cfg({
  decoration = {
    rounding = 12,
    active_opacity = 1.0,
    inactive_opacity = 1.0,
    dim_inactive = false,
    shadow = { enabled = true, range = 30, render_power = 3, color = "rgba(00000066)" },
    blur = {
      enabled = true,
      size = 6,
      passes = 3,
      noise = 0.02,
      contrast = 1.0,
      brightness = 0.75,
      vibrancy = 0.0,
      ignore_opacity = true,      -- blur windows that set an opacity rule (Discord, Spotify, Steam)
      new_optimizations = true,
      xray = false,
      popups = true,              -- menus are glass too
      popups_ignorealpha = 0.2,
    },
  },
})

cfg({
  dwindle = { preserve_split = true, force_split = 2 },
  input = {
    sensitivity = 0,
    accel_profile = "flat",       -- no mouse acceleration
    kb_options = "shift:both_capslock_cancel",
    repeat_rate = 30,
    repeat_delay = 300,
    numlock_by_default = true,
  },
  misc = {
    vrr = 3,                      -- adaptive sync for fullscreen games / video only
    disable_hyprland_logo = true,
    disable_splash_rendering = true,
  },
  cursor = { warp_on_change_workspace = 0 },
})

if NG.cursor then
  pcall(hl.env, "XCURSOR_THEME", NG.cursor)
  pcall(hl.env, "XCURSOR_SIZE", tostring(NG.cursor_size or 24))
end
pcall(hl.env, "QT_STYLE_OVERRIDE", "kvantum")

-- Noctalia surfaces: blur behind the bar, dock, panels, notifications and OSD.
-- ignore_alpha 0.25: Noir Glass surfaces are ~40% opaque, so a higher value would skip them.
local ok, err = pcall(function()
  hl.layer_rule({
    name = "noirglass-noctalia-blur",
    match = { namespace = "^noctalia-(bar-.*|notification|dock|panel|attached-panel|osd|desktop-widget-.*)$" },
    blur = true,
    blur_popups = true,
    ignore_alpha = 0.25,
  })
end)
if not ok then NG.warn("layer rule: " .. tostring(err)) end
