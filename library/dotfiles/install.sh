#!/usr/bin/env bash
# Optional Agent-OS configuration copier. It never replaces an existing file.

set -eu

DOTFILES="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

usage() {
  echo "Usage: $0 --list | --copy-ghostty | --copy-claude-example"
  echo "Agent-OS setup itself never installs global configuration."
}

copy_if_absent() {
  source_path="$1"
  destination="$2"
  if [ -e "$destination" ] || [ -L "$destination" ]; then
    echo "Refusing to replace existing path: $destination" >&2
    echo "Compare it manually with: $source_path" >&2
    exit 2
  fi
  mkdir -p "$(dirname -- "$destination")"
  cp "$source_path" "$destination"
  echo "Copied: $destination"
}

case "${1:---list}" in
  --list)
    echo "Available examples:"
    echo "- $DOTFILES/ghostty/config"
    echo "- $DOTFILES/claude/settings.json"
    ;;
  --copy-ghostty)
    copy_if_absent "$DOTFILES/ghostty/config" "$HOME/.config/ghostty/config"
    ;;
  --copy-claude-example)
    copy_if_absent "$DOTFILES/claude/settings.json" "$HOME/.claude/settings.agent-os-example.json"
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
