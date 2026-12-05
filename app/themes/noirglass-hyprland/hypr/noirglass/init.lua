-- Noir Glass for Hyprland (Lua config, Hyprland 0.55+).
-- Loaded LAST from ~/.config/hypr/hyprland.lua, so it overrides the CachyOS defaults it touches.
-- Every section runs in its own pcall: if one API call does not exist in your Hyprland version,
-- you get a notification and the rest still loads.
local dir = (os.getenv("XDG_CONFIG_HOME") or (os.getenv("HOME") .. "/.config")) .. "/hypr/noirglass/"

NG = NG or {}
NG.launch = ""

function NG.warn(msg)
  local m = tostring(msg):gsub('["`$\\]', "'")
  pcall(hl.exec_cmd, 'notify-send -u low "Noir Glass" "' .. m .. '"')
end

-- bind(keys, function() return hl.dsp... end, opts): unbinds the key first so it replaces any default
function NG.bind(keys, make, opts)
  pcall(hl.unbind, keys)
  local ok, err = pcall(function() hl.bind(keys, make(), opts) end)
  if not ok then NG.warn("bind " .. keys .. ": " .. tostring(err)) end
end

function NG.exec(cmd) return function() return hl.dsp.exec_cmd(NG.launch .. cmd) end end
function NG.shell(cmd) return function() return hl.dsp.exec_cmd(cmd) end end

for _, name in ipairs({ "generated", "look", "binds", "rules" }) do
  local ok, err = pcall(dofile, dir .. name .. ".lua")
  if not ok then NG.warn(name .. ".lua: " .. tostring(err)) end
end
