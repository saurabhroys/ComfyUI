# ComfyUI in Docker (GHCR)

Self-built NVIDIA CUDA image, published to `ghcr.io/saurabhroys/comfyui:latest` by the `Docker (GHCR)` workflow on every push to `master`.

## Requirements

- Ubuntu VPS, x86-64, NVIDIA GPU with driver ≥ 580 (CUDA 13.0)
- Docker + NVIDIA Container Toolkit installed

## Quick start (direct port)

```bash
docker compose pull
docker compose up -d
```

Open `http://<vps-ip>:8188` in your browser. Canvas, live previews, file browser, uploads, and ffmpeg-backed video nodes work from the browser.

## In-UI model downloads (no new window)

The image runs with `--enable-manager`. Clicking **Download** in the browser calls the backend (`/manager/*` API) with progress in-page — the browser never opens a new external window. Downloads only happen when you click, never in the background. To use a model immediately, you can also copy it into the matching folder, e.g. `./models/checkpoints/foo.safetensors`, and it appears in the dropdown automatically.

## HTTPS + password (recommended for internet access)

Plain HTTP lacks the browser "secure context", which disables a few UI features (e.g. some file pickers / clipboard). The bundled Caddy proxy fixes that and adds password protection:

```bash
cp .env.example .env   # set COMFYUI_DOMAIN=your-domain.com
# optional: generate a password hash and set COMFYUI_BASICAUTH_*
docker compose --profile proxy up -d
```

Then open `https://your-domain.com`. Open firewall ports 80/443 (`sudo ufw allow 80,443/tcp`); you can then close 8188 to the public.

## What persists (like the desktop install)

| Data | Location |
| --- | --- |
| Models, input, output, user settings | `./models`, `./input`, `./output`, `./user` |
| Custom nodes installed via Manager | `./custom_nodes` |
| Pip packages installed via Manager | Docker volume `comfyui_venv` |

On a major image update, wipe the venv volume so packages match the new image:

```bash
docker compose pull && docker compose down -v
docker compose up -d
```

## Extra flags

`COMFYUI_EXTRA_ARGS` in `.env` (space-separated), e.g. `--lowvram --disable-auto-launch`.

## Verify GPU

```bash
docker compose exec comfyui python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```
