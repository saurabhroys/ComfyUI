#!/bin/sh
# ComfyUI container entrypoint: ensure runtime dirs exist, pass extra flags.
set -e

mkdir -p \
  /opt/ComfyUI/models \
  /opt/ComfyUI/input \
  /opt/ComfyUI/output \
  /opt/ComfyUI/user \
  /opt/ComfyUI/custom_nodes \
  /opt/ComfyUI/temp

# Extra ComfyUI flags from the environment, space-separated
# (e.g. COMFYUI_EXTRA_ARGS="--lowvram --disable-auto-launch").
if [ -n "$COMFYUI_EXTRA_ARGS" ]; then
  # shellcheck disable=SC2086
  set -- "$@" $COMFYUI_EXTRA_ARGS
fi

exec "$@"
