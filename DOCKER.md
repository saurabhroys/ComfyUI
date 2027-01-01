# ComfyUI in Docker (GHCR)

Self-built NVIDIA CUDA image, published by the `Docker (GHCR)` workflow to `ghcr.io/saurabhroys/comfyui` on every push to `master` as `latest`, `<version>.<run number>` (e.g. `0.47.0.12`) and `<version>.<run number>-cu130`.

The compose file names one exact `<version>.<run number>` build, and the workflow rewrites that line and commits it after each successful build. Dokploy and Docker skip pulling when a tag is already in the local store, so a moving tag would keep running the old image; a tag that has never been pulled always does.

## Requirements

- Ubuntu VPS, x86-64, NVIDIA GPU with driver ≥ 580 (CUDA 13.0)
- Docker + NVIDIA Container Toolkit installed

## Quick start (direct port)

```bash
docker compose pull
docker compose up -d
```

Open `http://<vps-ip>:8188` in your browser. Canvas, live previews, file browser, uploads, and ffmpeg-backed video nodes work from the browser.

## In-UI model downloads (use Manager, not the template panel)

The image runs with `--enable-manager`, so **Manager → Model Manager** (left sidebar) downloads via the backend (`/manager/*` API) with progress in-page into `/opt/ComfyUI/models` on the VPS — no new window. The missing-models panel's own **Download** button is handled by the extension described below. Downloads only happen when you click, never in the background.

## In-browser model downloads (missing models)

The image bundles `comfyui-model-downloader` plus a small extension that rewrites ComfyUI's own **Download** button, so clicking it in the missing-models panel starts a server-side transfer instead of opening huggingface.co. A progress strip appears in the bottom-right corner with a Cancel button, and the file lands in the correct `models/` subfolder. **Download all** does the same for every missing model. If the downloader cannot resolve a model, the click falls back to the stock browser download.

The panel also gets a **To models/** button per row (and **All to models/**), which does the same thing without the rewrite. The **Models** sidebar (cloud-download icon) lists every missing model with Download / Pause / Resume / Cancel, and resumable transfers land as `<file>.part` until complete.

This requires Manager `security_level = middle`; the entrypoint writes that value and corrects older configs that still say `normal`. It is a deliberate relaxation — Manager's stricter levels block server-side transfers. The downloader still restricts itself to huggingface.co, civitai.com and civitai.red and to `.safetensors`/`.sft`/`.ckpt`/`.pth`/`.pt`/`.gguf`/`.bin`/`.onnx`, and keeps destinations inside `models/`.

For gated repositories set `HF_TOKEN` (or `HUGGING_FACE_HUB_TOKEN`) and `CIVITAI_TOKEN` in the container environment. Auto-fetch on queue is off by default.

## Server stats in the browser

The image bundles `ComfyUI-Crystools`, whose resource monitor shows CPU, RAM, GPU utilisation, VRAM, GPU model, GPU temperature and disk usage in the ComfyUI menu bar. It is loaded from `/opt/ComfyUI/preinstalled_nodes` inside the image (through the image's `extra_model_paths.yaml`), not from the `custom_nodes` volume, so the host folder cannot hide it or keep an old copy. Adjust refresh rate and which resources are shown in Settings → Crystools; set the refresh rate to `0` to disable it. A new image brings the current copy; old copies in `custom_nodes` are removed at startup.

## Manager advanced options

Manager runs because the image CMD includes `--enable-manager`. On first boot the entrypoint writes `user/__manager/config.ini` once:

```ini
[default]
security_level = normal
allow_git_url_install = True
allow_pip_install = True
```

That makes the advanced options usable from the browser: install / update / uninstall of custom nodes, model downloads, and git-url and pip installs. Edit or delete the file to change it — it lives in the `user` volume, so it survives image updates.

`allow_git_url_install` and `allow_pip_install` let anyone with browser access run code in the container (these installs are separate from `security_level`, which only governs registry installs and model downloads). Keep them `False` unless you trust everyone who can reach the port. Manager also refuses those two installs when ComfyUI listens on a non-loopback address, which this image does (`--listen 0.0.0.0`), so they may still be rejected — that gate is inside the Manager package, not this repo.

## HTTPS + password (recommended for internet access)

Plain HTTP lacks the browser "secure context", which disables a few UI features (e.g. some file pickers / clipboard). The bundled Caddy proxy fixes that and adds password protection:

```bash
cp .env.example .env   # set COMFYUI_DOMAIN=your-domain.com
# optional: generate a password hash and set COMFYUI_BASICAUTH_*
docker compose --profile proxy up -d
```

Then open `https://your-domain.com`. Open firewall ports 80/443 (`sudo ufw allow 80,443/tcp`); you can then close 8188 to the public.

## Password gate (Dokploy compose)

`docker-compose-dokploy-ghcr.yml` does not publish ComfyUI at all. A `gateway` service (a small stdlib-only Python proxy with a login page, running from the same image as ComfyUI) owns the only published port; ComfyUI stays reachable only inside `dokploy-network`. Opening the URL shows a sign-in form — after login an HttpOnly cookie covers the UI, uploads and the `/ws` progress socket, and a **Log out** button appears in the corner of the UI (or visit `/logout`).

Set two values in the Dokploy environment, then redeploy:

- `COMFYUI_AUTH_USER` — optional, defaults to `comfy`
- `COMFYUI_AUTH_PASSWORD` — required, plain text

The gateway never takes or stores a hash. That is deliberate: a bcrypt hash contains `$`, and variables reaching Compose through Dokploy's `.env` are interpolated, so `$2a$14$…` arrives truncated and every login fails. For the same reason keep `$` out of the password (write `$$` if one is unavoidable).

It fails closed: with no password the container exits rather than serving the UI, so a mistake locks you out instead of leaving it open. Sessions last 7 days and are invalidated when the password changes. ComfyUI's own port is no longer published — the gateway is the only way in.

The gateway is built for a busy box: it reuses one keep-alive connection to ComfyUI per browser connection, streams uploads and downloads in 256 KB chunks, and gives up slow sockets after an hour. ComfyUI itself starts with `--enable-compress-response-body`, so the multi-megabyte `/api/object_info` payload is gzipped on the wire.

## What persists (like the desktop install)

| Data | Location |
| --- | --- |
| Models, input, output, user settings | `./models`, `./input`, `./output`, `./user` |
| Generated-media catalog and previews | `./user/comfyui.db`, `./previews` |
| Custom nodes installed via Manager | `./custom_nodes` |
| Pip packages installed via Manager | Docker volume `comfyui_venv` |

The image runs with `--enable-assets`, so generated media is listed from a database (`user/comfyui.db`) instead of the in-memory history. `output/`, `previews/` and `user/` are mounted from the host, so images and videos stay listed in the browser after a redeploy; the startup scan picks up files already in `output/`.

On a major image update, wipe the venv volume so packages match the new image:

```bash
docker compose pull && docker compose down -v
docker compose up -d
```

## Extra flags

`COMFYUI_EXTRA_ARGS` in `.env` (space-separated), e.g. `--lowvram --disable-auto-launch`. The Dokploy compose defaults it to `--vram-headroom 1 --disable-fast-disk`; setting the variable in the Dokploy environment replaces that default, so repeat both flags when adding your own.

### 24 GB cards (3090 Ti)

A model that does not fit next to the activations cannot stay resident, so DynamicVRAM streams modules in as the sampler walks the network: that is the per-step weight reload, and it repeats `prepared for dynamic VRAM loading` during sampling when you run with `--verbose debug`. The defaults cover what can be set outside a workflow:

- `--vram-headroom 1` keeps 1 GB free for the CUDA context and cuBLAS/cuDNN workspaces, where OOM sits at the VRAM edge. Use `--reserve-vram 1` instead if DynamicVRAM is off (`--disable-dynamic-vram`).
- `--disable-fast-disk` keeps offloaded weights pinned in host RAM. `comfy/storage.py` picks the file-backed path when the models folder is an NVMe disk, which re-reads each module from the model file on every step; on this box's 96 GB of RAM, pinned weights plus async offload are the faster source. The startup log prints the choice as `Model storage policy: fast_disk=...`.

If one model still reloads every step, it does not fit: use its fp8 checkpoint, or start ComfyUI with `--fp8_e4m3fn-unet` to store diffusion weights in fp8 (about half the DiT footprint, small quality cost, per-module cast on Ampere). Lower resolution, shorter clips, and fewer frames reduce the activation side of the same budget.

## Verify GPU

```bash
docker compose exec comfyui python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```
