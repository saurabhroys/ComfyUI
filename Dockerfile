# syntax=docker/dockerfile:1
# ComfyUI (NVIDIA CUDA 13.0 / cu130) — run on Ubuntu VPS with NVIDIA Container Toolkit
# Image: ghcr.io/saurabhroys/comfyui:latest

ARG CUDA_VERSION=13.0.1
FROM nvidia/cuda:${CUDA_VERSION}-cudnn-devel-ubuntu24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VENV=/opt/venv \
    HF_HUB_DISABLE_TELEMETRY=1 \
    DO_NOT_TRACK=1

# Python 3.12 (Ubuntu 24.04 default) + system libs ComfyUI / OpenCV need at runtime.
# Docs: 3.12 and 3.13 both work; 3.12 avoids a deadsnakes PPA on this base.
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv python3-pip \
    build-essential git curl ca-certificates ffmpeg \
    libgl1 libglib2.0-0 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv ${VENV}

ENV PATH="${VENV}/bin:${PATH}"

WORKDIR /opt/ComfyUI

# Layer cache: install PyTorch (CUDA) + Python deps before copying the app.
# torch is ~5 GB of CUDA wheels and changes rarely, so it gets its own layer;
# editing requirements.txt then only rebuilds the layers below it.
COPY requirements.txt manager_requirements.txt ./
RUN pip install torch torchvision torchaudio --extra-index-url https://download.pytorch.org/whl/cu130
RUN pip install -r requirements.txt \
    && pip install -r manager_requirements.txt

# Nodes bundled in the image go to preinstalled_nodes, not custom_nodes: that
# folder is a bind mount on the VPS and would hide them. ComfyUI loads
# preinstalled_nodes through docker/preinstalled_model_paths.yaml (copied below).

# Resource monitor for the browser UI (CPU, RAM, GPU, VRAM, GPU temp and disk).
RUN git clone --depth 1 https://github.com/crystian/ComfyUI-Crystools.git /opt/ComfyUI/preinstalled_nodes/ComfyUI-Crystools \
    && pip install --no-cache-dir -r /opt/ComfyUI/preinstalled_nodes/ComfyUI-Crystools/requirements.txt

# In-browser model downloads: adds "To models/" to ComfyUI's own missing-models
# panel plus a sidebar with pause/resume/cancel, streaming into models/ on the
# server instead of handing the URL to the browser. No Python dependencies.
RUN git clone --depth 1 https://github.com/XmYx/comfyui-model-downloader.git /opt/ComfyUI/preinstalled_nodes/comfyui-model-downloader

# Rewrites the stock missing-models Download click into one of those jobs, so
# the panel's own button downloads on the server with progress in the page.
COPY docker/download-on-click /opt/ComfyUI/preinstalled_nodes/comfyui-download-on-click

# Adds the in-image node folder to ComfyUI's custom_nodes search paths.
COPY docker/preinstalled_model_paths.yaml /opt/ComfyUI/extra_model_paths.yaml

# App code. Runtime dirs (models, input, output, user) are volumes on the VPS.
COPY . .

COPY docker-entrypoint.sh /opt/ComfyUI/docker-entrypoint.sh
RUN chmod +x /opt/ComfyUI/docker-entrypoint.sh
RUN python -m pip install accelerate

EXPOSE 8188
# Data dirs only. Declaring /opt/venv as a volume made Docker copy the 7 GB
# virtualenv into an anonymous volume on first start.
VOLUME ["/opt/ComfyUI/models", "/opt/ComfyUI/input", "/opt/ComfyUI/output", "/opt/ComfyUI/user", "/opt/ComfyUI/custom_nodes"]

HEALTHCHECK --start-period=120s --interval=30s --timeout=10s --retries=3 \
    CMD curl -sf http://localhost:8188/system_stats || exit 1

# Manager enabled: Manager's own Model Manager downloads via the backend
# (/manager/* API) with progress in-page, no new-window external links.
# NOTE: the template "Workflow Overview -> Missing Models" panel's Download
# buttons are frontend code (comfyui_frontend, separate repo) and always
# open a direct huggingface.co link in a new browser tab — they do NOT
# call this backend. Use Manager -> Model Manager to download that same
# file into /opt/ComfyUI/models on the VPS instead.
# Downloads only happen when the user clicks (no background fetching).
# --enable-compress-response-body: gzips JSON/text replies, which is what
# makes /api/object_info (several MB of node definitions) load fast over
# Tailscale. The gateway in front re-frames the chunked reply for the browser.
# --enable-assets: keeps the generated-media catalog in user/comfyui.db and
# previews in previews/, so generated media stays listed after a redeploy
# instead of living only in the in-memory history.
ENTRYPOINT ["/opt/ComfyUI/docker-entrypoint.sh"]
CMD ["python", "main.py", "--listen", "0.0.0.0", "--port", "8188", "--enable-manager", "--enable-assets", "--enable-compress-response-body", "--disable-auto-launch"]
