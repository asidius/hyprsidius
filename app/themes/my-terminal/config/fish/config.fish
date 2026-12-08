if status is-interactive
    # Commands to run in interactive sessions can go here
end
if status is-interactive; and test "$TERM" = xterm-kitty; fastfetch; end

# Starship prompt (added by Hyprsidius)
if status is-interactive
    starship init fish | source
end
