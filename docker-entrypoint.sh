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
# pip installs. Lives in the user volume, so the setting survives image updates.
# security_level is middle, not normal: model-downloader refuses server-side
# transfers at a stricter level, and it is what makes in-browser downloads work.
manager_config=/opt/ComfyUI/user/__manager/config.ini
if [ ! -f "$manager_config" ]; then
  cat > "$manager_config" <<'EOF'
[default]
security_level = middle
allow_git_url_install = True
allow_pip_install = True
EOF
fi
# Existing configs from older images were written with security_level = normal.
if grep -q '^security_level' "$manager_config"; then
  sed -i 's/^security_level *=.*/security_level = middle/' "$manager_config"
fi

# Custom nodes baked into the image: ComfyUI-Crystools (CPU/RAM/GPU/VRAM/disk
# monitor in the menu bar) and comfyui-model-downloader (server-side missing
# model downloads with pause/resume). custom_nodes is a bind mount on the VPS,
# so a copy baked there would be hidden — seed it on first boot instead.
# Delete a folder to let a newer image replace it.
for node in ComfyUI-Crystools comfyui-model-downloader comfyui-download-on-click; do
  if [ ! -d "/opt/ComfyUI/custom_nodes/$node" ] && [ -d "/opt/ComfyUI/preinstalled_nodes/$node" ]; then
    cp -r "/opt/ComfyUI/preinstalled_nodes/$node" /opt/ComfyUI/custom_nodes/
  fi
done

# Extra ComfyUI flags from the environment, space-separated
# (e.g. COMFYUI_EXTRA_ARGS="--lowvram --disable-auto-launch").
if [ -n "$COMFYUI_EXTRA_ARGS" ]; then
  # shellcheck disable=SC2086
  set -- "$@" $COMFYUI_EXTRA_ARGS
fi

exec "$@"
