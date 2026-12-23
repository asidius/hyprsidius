# Black ICE - bash: brew on PATH, starship prompt, fastfetch greeting in kitty.
# Installed to ~/.bashrc.d/blackice.sh (Bazzite's ~/.bashrc loads that folder).
[ -d /home/linuxbrew/.linuxbrew/bin ] && case ":$PATH:" in *:/home/linuxbrew/.linuxbrew/bin:*) ;; *) PATH="/home/linuxbrew/.linuxbrew/bin:$PATH";; esac
case $- in *i*) ;; *) return;; esac
command -v starship >/dev/null && eval "$(starship init bash)"
[ "${BLACKICE_FASTFETCH:-1}" != 0 ] && [ "$TERM" = xterm-kitty ] && [ -z "${BLACKICE_GREETED:-}" ] && command -v fastfetch >/dev/null && { export BLACKICE_GREETED=1; fastfetch; }
