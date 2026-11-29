#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$repo"

gpu=()
for dev in /dev/nvidiactl /dev/nvidia-uvm /dev/nvidia-uvm-tools /dev/nvidia-modeset /dev/nvidia[0-9]* /dev/nvidia-caps /dev/dri; do
  [[ -e "$dev" ]] && gpu+=(--rw "$dev")
done
for dir in /run/opengl-driver /run/opengl-driver-32; do
  [[ -e "$dir" ]] && gpu+=(--rox "$dir" --rox "$(dirname "$(readlink -f "$dir")")")
done
for dir in /sys /etc/nix; do
  [[ -e "$dir" ]] && gpu+=(--ro "$dir")
done

exec sandbox-ai -l \
  --ro "$HOME/.dotfiles" \
  --rw "$repo/../comfyui-base" \
  --rw "$HOME/.cache/nix/" \
  "${gpu[@]}" \
  -- claude --dangerously-skip-permissions "$@"
