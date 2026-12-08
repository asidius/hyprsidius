// Noir Glass panel layout (all monitors): thin top bar (launcher | clock | media + tray) and a floating centred dock.
// Run via: qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript "$(cat panel-layout.js)"
panels().forEach(function (p) { p.remove(); });

// one top bar + one dock on EVERY monitor
for (var scr = 0; scr < screenCount; scr++) {
  // ---------- top bar ----------
  var top = new Panel;
  top.screen = scr;
  top.location = "top";
  top.height = 30;
  top.floating = false;
  top.lengthMode = "fill";
  top.hiding = "none";
  top.opacity = "translucent";

  var kick = top.addWidget("org.kde.plasma.kickoff");
  kick.currentConfigGroup = ["General"];
  kick.writeConfig("icon", "KICKOFF_ICON");

  top.addWidget("org.kde.plasma.panelspacer");

  var clock = top.addWidget("org.kde.plasma.digitalclock");
  clock.currentConfigGroup = ["Appearance"];
  clock.writeConfig("showDate", "true");
  clock.writeConfig("dateDisplayFormat", "BesideTime");
  clock.writeConfig("dateFormat", "custom");
  clock.writeConfig("customDateFormat", "MMM d ddd");
  clock.writeConfig("use24hFormat", "0");
  clock.writeConfig("showSeconds", "Never");
  clock.writeConfig("autoFontAndSize", "true");

  top.addWidget("org.kde.plasma.panelspacer");
  top.addWidget("org.kde.plasma.mediacontroller");
  top.addWidget("org.kde.plasma.systemtray");

  // ---------- dock ----------
  var dock = new Panel;
  dock.screen = scr;
  dock.location = "bottom";
  dock.height = 52;
  dock.floating = true;
  dock.alignment = "center";
  dock.lengthMode = "fit";
  dock.hiding = "dodgewindows";
  dock.opacity = "translucent";

  var tasks = dock.addWidget("org.kde.plasma.icontasks");
  tasks.currentConfigGroup = ["General"];
  tasks.writeConfig("launchers", "PINNED_LAUNCHERS");
  tasks.writeConfig("iconSpacing", "2");
  tasks.writeConfig("maxStripes", "1");
  tasks.writeConfig("showOnlyCurrentDesktop", "false");
  tasks.writeConfig("indicateAudioStreams", "false");
  tasks.writeConfig("showOnlyCurrentScreen", "false");
}

// ---------- wallpaper ----------
var wp = "WALLPAPER_PATH";
desktops().forEach(function (d) {
  d.wallpaperPlugin = "org.kde.image";
  d.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
  d.writeConfig("Image", "file://" + wp);
  d.writeConfig("FillMode", "2");
});
