# Noir Glass - fish colours + greeting
# Bazzite: Homebrew (starship, btop) lives here
test -d /home/linuxbrew/.linuxbrew/bin; and fish_add_path -g /home/linuxbrew/.linuxbrew/bin
set -g fish_greeting

set -g fish_color_normal         dddddd
set -g fish_color_command        f3f3f3 --bold
set -g fish_color_keyword        d1d1d1
set -g fish_color_quote          ababab
set -g fish_color_redirection    909090
set -g fish_color_end            909090
set -g fish_color_error          c89696
set -g fish_color_param          bfbfbf
set -g fish_color_option         ababab
set -g fish_color_comment        5c5c5c --italics
set -g fish_color_operator       d1d1d1
set -g fish_color_escape         ababab
set -g fish_color_autosuggestion 4c4c4c
set -g fish_color_valid_path     dddddd --underline
set -g fish_color_selection      0f0f0f --background=d1d1d1
set -g fish_color_search_match   --background=2b2b2b
set -g fish_pager_color_progress 909090
set -g fish_pager_color_prefix   f3f3f3 --bold
set -g fish_pager_color_completion bfbfbf
set -g fish_pager_color_description 6f6f6f
set -g fish_pager_color_selected_background --background=2b2b2b

# fastfetch greeting - kitty calls this via `shell fish -C noirglass_greet`
# (runs after config.fish, so nothing can override it). Disable: set -U NOIRGLASS_FASTFETCH 0
function noirglass_greet
    # CachyOS's own fish config also runs fastfetch as its greeting -> drop it here so it only runs once
    functions -q fish_greeting; and functions -e fish_greeting
    set -g fish_greeting
    test "$NOIRGLASS_FASTFETCH" = 0; and return
    type -q fastfetch; and fastfetch
end

if status is-interactive; and type -q starship
    starship init fish | source
end
