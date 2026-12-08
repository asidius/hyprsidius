# Noir Glass - bash: brew on PATH, starship prompt, fastfetch greeting in kitty.
# Installed to ~/.bashrc.d/noirglass.sh (Bazzite's ~/.bashrc loads that folder).
[ -d /home/linuxbrew/.linuxbrew/bin ] && case ":$PATH:" in *:/home/linuxbrew/.linuxbrew/bin:*) ;; *) PATH="/home/linuxbrew/.linuxbrew/bin:$PATH";; esac
case $- in *i*) ;; *) return;; esac
command -v starship >/dev/null && eval "$(starship init bash)"
[ "${NOIRGLASS_FASTFETCH:-1}" != 0 ] && [ "$TERM" = xterm-kitty ] && [ -z "${NOIRGLASS_GREETED:-}" ] && command -v fastfetch >/dev/null && { export NOIRGLASS_GREETED=1; fastfetch; }
