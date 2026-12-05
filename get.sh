#!/usr/bin/env bash
# Install or update Hyprsidius from GitHub (your settings are always kept).
#   curl -fsSL https://raw.githubusercontent.com/asidius/hyprsidius/main/get.sh | bash
set -e
REPO="asidius/hyprsidius"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo ":: Downloading Hyprsidius from github.com/$REPO"
curl -fsSL "https://github.com/$REPO/archive/refs/heads/main.tar.gz" | tar -xz -C "$TMP"
cd "$TMP"/hyprsidius-main
bash ./install.sh
