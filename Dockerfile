# syntax=docker/dockerfile:1
# ComfyUI (NVIDIA CUDA 13.0 / cu130) — run on Ubuntu VPS with NVIDIA Container Toolkit
# Image: ghcr.io/saurabhroys/comfyui:latest

ARG CUDA_VERSION=13.0.1
FROM nvidia/cuda:${CUDA_VERSION}-cudnn-devel-ubuntu24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VENV=/opt/venv

# Python 3.12 (Ubuntu 24.04 default) + system libs ComfyUI / OpenCV need at runtime.
# Docs: 3.12 and 3.13 both work; 3.12 avoids a deadsnakes PPA on this base.
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv python3-pip \
    build-essential git curl ca-certificates \
    libgl1 libglib2.0-0 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv ${VENV}

ENV PATH="${VENV}/bin:${PATH}"

WORKDIR /opt/ComfyUI

# Layer cache: install PyTorch (CUDA) + Python deps before copying the app.
# Install torch first from the CUDA index, then the rest of requirements.txt.
COPY requirements.txt ./
RUN pip install --upgrade pip \
    && pip install torch torchvision torchaudio --extra-index-url https://download.pytorch.org/whl/cu130 \
    && pip install -r requirements.txt

# App code. Runtime dirs (models, input, output, user) are volumes on the VPS.
COPY . .

EXPOSE 8188
VOLUME ["/opt/ComfyUI/models", "/opt/ComfyUI/input", "/opt/ComfyUI/output", "/opt/ComfyUI/user"]

CMD ["python", "main.py", "--listen", "0.0.0.0", "--port", "8188", "--enable-manager"]
