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
mkdir -p /opt/ComfyUI/user/__manager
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

# Nodes bundled in the image (ComfyUI-Crystools, comfyui-model-downloader,
# comfyui-download-on-click) are loaded from preinstalled_nodes through the
# image's extra_model_paths.yaml. Earlier images copied them into the
# custom_nodes volume; remove those copies so each node is loaded once.
for node in ComfyUI-Crystools comfyui-model-downloader comfyui-download-on-click; do
  rm -rf "/opt/ComfyUI/custom_nodes/$node"
done

# Extra ComfyUI flags from the environment, space-separated
# (e.g. COMFYUI_EXTRA_ARGS="--lowvram --disable-auto-launch").
if [ -n "$COMFYUI_EXTRA_ARGS" ]; then
  # shellcheck disable=SC2086
  set -- "$@" $COMFYUI_EXTRA_ARGS
fi

exec "$@"
