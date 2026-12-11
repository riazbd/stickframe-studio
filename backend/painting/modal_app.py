"""Remote painters on the owner's Modal account.

- PainterH3 (first choice): MiniMax-H3-Image, 33 B, 6 steps, on an H200. Best at following each style's look in the
  2026-12-11 bake-off (flat cartoon, true pixel art, clean voxels). About 4 s per picture once loaded.
- Painter (second choice): Qwen-Image-2.1 with the 4-step Lightning v2-RL transformer, on an L40S.

Chosen 2026-12-11 by a bake-off on our own prompts against FLUX.3 image klein and FLUX.2 klein 4B (see
docs/AGENCY_PLAN.md): the richest light and composition of the three and the fastest (about 2 s per 768x1344 picture
on an L40S). Reference editing (up to 10 pictures) keeps a place consistent across times of day.

This module is deployed as its own Modal app. It imports only `modal` and the standard library at module level,
because it is executed inside Modal's container as well as on the StickFrame host. StickFrame never runs model code
locally.

Changing anything that affects output must bump APP_VERSION. The app name carries the version, so a new version is
deployed beside the old one instead of silently changing old paintings.
"""
from __future__ import annotations

import io
import json
import time

import modal

APP_VERSION = "4"
APP_NAME = f"stickframe-painter-v{APP_VERSION}"
MODEL_ID = "Qwen/Qwen-Image-2.1 + lightx2v/Qwen-Image-2.1-Lightning-v2-RL"
BASE_REPO, BASE_DIR = "Qwen/Qwen-Image-2.1", "/models/qwen-image-2.1"
FAST_REPO, FAST_DIR = "lightx2v/Qwen-Image-2.1-Lightning-v2-RL", "/models/qwen-image-2.1-lightning"
DIFFUSERS_COMMIT = "c09288269fc9aa6902686dc29c38ef6af77c8d65"  # QwenImage21Pipeline, pinned for repeatable pictures
GPU = "L40S"
# Seconds a warm container waits for the next batch before shutting down (idle time is billed).
SCALEDOWN_S = 20

app = modal.App(APP_NAME)
image = (modal.Image.debian_slim(python_version="3.12").apt_install("git")
         .pip_install("torch", "torchvision", "transformers>=5.17", "accelerate", "sentencepiece", "protobuf",
                      "pillow", "safetensors", "huggingface_hub")
         .pip_install(f"git+https://github.com/huggingface/diffusers@{DIFFUSERS_COMMIT}"))
image = image.env({"PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"})
weights = modal.Volume.from_name("stickframe-models", create_if_missing=True)

MAX_SIDE = 2048
MAX_JOBS = 48
MAX_REFS = 4


@app.cls(gpu=GPU, image=image, volumes={"/models": weights}, scaledown_window=SCALEDOWN_S, timeout=1200,
         memory=65536)
class Painter:
    @modal.enter()
    def load(self) -> None:
        import os
        import torch
        from diffusers import FlowMatchEulerDiscreteScheduler, QwenImage21Pipeline, QwenImage21Transformer2DModel
        from huggingface_hub import snapshot_download
        t0 = time.time()
        if not os.path.exists(os.path.join(BASE_DIR, "model_index.json")):
            snapshot_download(BASE_REPO, local_dir=BASE_DIR, allow_patterns=[
                "model_index.json", "processor/*", "scheduler/*", "text_encoder/*", "vae/*"])
            weights.commit()
        if not os.path.exists(os.path.join(FAST_DIR, "inference_config.json")):
            snapshot_download(FAST_REPO, local_dir=FAST_DIR, allow_patterns=[
                "config.json", "inference_config.json", "diffusion_pytorch_model.safetensors"])
            weights.commit()
        with open(os.path.join(FAST_DIR, "inference_config.json")) as f:
            cfg = json.load(f)
        self.sigmas = cfg["sample_sigmas"]
        tr = QwenImage21Transformer2DModel.from_pretrained(FAST_DIR, torch_dtype=torch.bfloat16)
        self.pipe = QwenImage21Pipeline.from_pretrained(BASE_DIR, transformer=tr, torch_dtype=torch.bfloat16)
        self.pipe.scheduler = FlowMatchEulerDiscreteScheduler(**cfg["scheduler"])
        self.pipe.to("cuda")
        # Full-size Shorts frames (1152x2048) run out of L40S memory in the VAE decode; tiled decoding fixes it.
        for fn in ("enable_tiling", "enable_slicing"):
            if hasattr(self.pipe.vae, fn):
                getattr(self.pipe.vae, fn)()
        self.load_s = round(time.time() - t0, 1)
        self.fresh = True

    @modal.method()
    def paint(self, jobs: list[dict]) -> dict:
        """jobs: [{prompt, width, height, seed, refs?: [png bytes]}] -> {load_s, images: [{png, seconds}]}"""
        import torch
        from PIL import Image
        out = []
        for j in jobs[:MAX_JOBS]:
            w = max(256, min(MAX_SIDE, int(j["width"]) // 16 * 16))
            h = max(256, min(MAX_SIDE, int(j["height"]) // 16 * 16))
            kw = dict(prompt=str(j["prompt"])[:2000], width=w, height=h, sigmas=self.sigmas,
                      generator=torch.Generator("cuda").manual_seed(int(j.get("seed", 0))))
            refs = [Image.open(io.BytesIO(b)).convert("RGB") for b in (j.get("refs") or [])[:MAX_REFS]]
            if refs:
                kw["image"] = refs if len(refs) > 1 else refs[0]
            t = time.time()
            img = self.pipe(**kw).images[0]
            buf = io.BytesIO()
            img.save(buf, "PNG")
            out.append({"png": buf.getvalue(), "seconds": round(time.time() - t, 2), "width": w, "height": h})
        load = self.load_s if self.fresh else 0.0
        self.fresh = False
        return {"load_s": load, "images": out, "model": MODEL_ID, "gpu": GPU}


H3_REPO, H3_DIR = "MiniMaxAI/MiniMax-H3-Image", "/models/minimax-h3-image"
H3_MODEL_ID = "MiniMaxAI/MiniMax-H3-Image"
H3_GPU = "H200"


@app.cls(gpu=H3_GPU, image=image, volumes={"/models": weights}, scaledown_window=SCALEDOWN_S, timeout=1800,
         memory=262144)
class PainterH3:
    @modal.enter()
    def load(self) -> None:
        import os
        import torch
        from diffusers import ComponentsManager, ModularPipeline
        from huggingface_hub import snapshot_download
        t0 = time.time()
        if not os.path.exists(os.path.join(H3_DIR, "modular_model_index.json")):
            snapshot_download(H3_REPO, local_dir=H3_DIR, ignore_patterns=["assets/*", "examples/*", "*.jpg"],
                              max_workers=16)
            weights.commit()
        for name in ("modular_model_index.json", "model_index.json"):  # load every part from the volume copy
            idx = os.path.join(H3_DIR, name)
            if os.path.exists(idx):
                with open(idx) as f:
                    txt = f.read()
                new = txt.replace('"MiniMaxAI/MiniMax-H3-Image"', json.dumps(H3_DIR)).replace(
                    '"MiniMaxAI/MiniMax-H3"', json.dumps(H3_DIR))
                if new != txt:
                    with open(idx, "w") as f:
                        f.write(new)
        self.manager = ComponentsManager()
        self.manager.enable_auto_cpu_offload(device="cuda")
        self.pipe = ModularPipeline.from_pretrained(H3_DIR, components_manager=self.manager)
        self.pipe.load_components(dtype=torch.bfloat16)
        self.load_s = round(time.time() - t0, 1)
        self.fresh = True

    @modal.method()
    def paint(self, jobs: list[dict]) -> dict:
        import torch
        from PIL import Image
        out = []
        for j in jobs[:MAX_JOBS]:
            w = max(256, min(MAX_SIDE, int(j["width"]) // 16 * 16))
            h = max(256, min(MAX_SIDE, int(j["height"]) // 16 * 16))
            refs = [Image.open(io.BytesIO(b)).convert("RGB") for b in (j.get("refs") or [])[:MAX_REFS]]
            prompt = str(j["prompt"])[:2000]
            kw = dict(height=h, width=w, generator=torch.Generator().manual_seed(int(j.get("seed", 0))), output="images")
            if refs:  # H3 names reference pictures in the prompt
                prompt = "Use <Picture 1> as the reference. " + prompt
                kw["image"] = refs if len(refs) > 1 else refs[0]
            t = time.time()
            img = self.pipe(prompt=prompt, **kw)[0]
            buf = io.BytesIO()
            img.save(buf, "PNG")
            out.append({"png": buf.getvalue(), "seconds": round(time.time() - t, 2), "width": w, "height": h})
        load = self.load_s if self.fresh else 0.0
        self.fresh = False
        return {"load_s": load, "images": out, "model": H3_MODEL_ID, "gpu": H3_GPU}
