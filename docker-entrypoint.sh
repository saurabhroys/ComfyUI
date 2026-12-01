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

# ComfyUI-Manager runs because the CMD passes --enable-manager. Create its
# config on first boot so the advanced options are usable from the browser:
# install/update/uninstall of custom nodes, model downloads, and git-url and
# pip installs. Written once — edit or delete this file to change it. Lives in
# the user volume, so the setting survives image updates.
manager_config=/opt/ComfyUI/user/__manager/config.ini
if [ ! -f "$manager_config" ]; then
  cat > "$manager_config" <<'EOF'
[default]
security_level = normal
allow_git_url_install = True
allow_pip_install = True
EOF
fi

# Resource monitor (ComfyUI-Crystools): shows CPU, RAM, GPU, VRAM, GPU model,
# GPU temperature and disk usage in the browser menu bar. custom_nodes is a bind
# mount on the VPS, so the copy baked into the image is hidden there — seed it
# on first boot. Delete the folder to let a newer image replace it.
monitor_node=/opt/ComfyUI/custom_nodes/ComfyUI-Crystools
if [ ! -d "$monitor_node" ] && [ -d /opt/ComfyUI/preinstalled_nodes/ComfyUI-Crystools ]; then
  cp -r /opt/ComfyUI/preinstalled_nodes/ComfyUI-Crystools "$monitor_node"
fi

# Extra ComfyUI flags from the environment, space-separated
# (e.g. COMFYUI_EXTRA_ARGS="--lowvram --disable-auto-launch").
if [ -n "$COMFYUI_EXTRA_ARGS" ]; then
  # shellcheck disable=SC2086
  set -- "$@" $COMFYUI_EXTRA_ARGS
fi

exec "$@"
