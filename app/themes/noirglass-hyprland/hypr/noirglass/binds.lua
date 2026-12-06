-- Noir Glass keys: your Omarchy/Hyprland layout on top of the CachyOS dots.
-- CachyOS's own Noctalia keys stay as they are (Super+Space launcher, Super+X control center, Super+L lock,
-- Super+V clipboard, Super+Z settings, Super+Tab window switcher, Print capture).
local M = "SUPER"
local B, X = NG.bind, NG.exec

-- windows
B(M .. " + Q",          function() return hl.dsp.window.close() end)
B(M .. " + Escape",     function() return hl.dsp.exec_cmd("hyprctl kill") end)
B(M .. " + ALT + Space", function() return hl.dsp.window.float({ action = "toggle" }) end)
B(M .. " + D",          function() return hl.dsp.window.fullscreen({ mode = 1 }) end)   -- maximize
B(M .. " + F",          function() return hl.dsp.window.fullscreen() end)
B(M .. " + J",          function() return hl.dsp.layout("togglesplit") end)

-- focus / move with the arrow keys
for key, dir in pairs({ Left = "left", Right = "right", Up = "up", Down = "down" }) do
  B(M .. " + " .. key,             function() return hl.dsp.focus({ direction = dir }) end, { description = "Focus " .. dir })
  B(M .. " + SHIFT + " .. key,     function() return hl.dsp.window.move({ direction = dir }) end, { description = "Move window " .. dir })
end

-- mouse: drag with Super+left button, step through workspaces with Super+wheel
B(M .. " + mouse:272", function() return hl.dsp.window.drag() end, { mouse = true, description = "Drag window" })
B(M .. " + mouse_up",   function() return hl.dsp.focus({ workspace = "m-1" }) end, { description = "Previous workspace" })
B(M .. " + mouse_down", function() return hl.dsp.focus({ workspace = "m+1" }) end, { description = "Next workspace" })

-- Super+1..0 moves the active window there and follows it (your binds); Super+Shift+1..0 only switches.
-- Super+G / Super+Shift+G: the gaming workspace.
for slot = 1, 10 do
  local ws = slot
  local code = "code:" .. tostring(slot + 9)
  -- quiet move, then go there: a plain follow-move swaps with a workspace showing on the other monitor
  B(M .. " + " .. code,           function()
    return function()  -- runs when the key is pressed, not when the config loads
      hl.dispatch(hl.dsp.window.move({ workspace = ws, follow = false }))
      hl.dispatch(hl.dsp.focus({ workspace = ws }))
    end
  end, { description = "Move window to workspace " .. ws .. " and go there" })
  B(M .. " + SHIFT + " .. code,   function() return hl.dsp.focus({ workspace = ws }) end, { description = "Go to workspace " .. ws })
end
B(M .. " + G",         function() return hl.dsp.focus({ workspace = "name:gaming" }) end, { description = "Go to the gaming workspace" })
B(M .. " + SHIFT + G", function() return hl.dsp.window.move({ workspace = "name:gaming" }) end, { description = "Move window to the gaming workspace" })

-- apps
B(M .. " + Return", X("kitty"))
B(M .. " + T",      X("kitty"))
B(M .. " + E",      X("luciole"))
B(M .. " + W",      X("firefox"))
B(M .. " + C",      X("kcalc"))
B("XF86Calculator", X("kcalc"))

-- screenshots through Noctalia
B(M .. " + SHIFT + S", NG.shell("noctalia msg screenshot-region"))
B(M .. " + SHIFT + A", NG.shell("noctalia msg screenshot-annotate"))

-- volume, media, brightness through Noctalia (shows its OSD), also on the lock screen
local L = { locked = true }
B("XF86AudioRaiseVolume",  NG.shell("noctalia msg volume-up"), L)
B("XF86AudioLowerVolume",  NG.shell("noctalia msg volume-down"), L)
B("XF86AudioMute",         NG.shell("noctalia msg volume-mute"), L)
B("XF86AudioPlay",         NG.shell("noctalia msg media toggle"), L)
B("XF86AudioNext",         NG.shell("noctalia msg media next"), L)
B("XF86AudioPrev",         NG.shell("noctalia msg media previous"), L)
B("XF86MonBrightnessUp",   NG.shell("noctalia msg brightness-up"), L)
B("XF86MonBrightnessDown", NG.shell("noctalia msg brightness-down"), L)
