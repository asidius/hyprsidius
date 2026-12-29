-- Dossier: paper hairlines, 3px corners, no glow
local active, inactive = "rgb(e4e0d8)", "rgba(e4e0d824)"
hl.config({
  general = { border_size = 1, col = { active_border = active, inactive_border = inactive } },
  group = { col = { border_active = active, border_inactive = inactive } },
  decoration = { rounding = 3, shadow = { enabled = false }, blur = { enabled = false } },
})
if hl.plugin and hl.plugin.hyprbars then
  pcall(hl.config, { plugin = { hyprbars = { bar_color = "rgb(171717)", bar_blur = false } } })
end
if o and o.transparent_window then o.transparent_window({ tag = "terminal" }, "1.0 1.0") end
