"""Lab: can our free Modal credit make a realistic look? Run by the modal-lab workflow, never by the studio.

1. Paints a realistic place, a realistic person and that person in that place with the deployed Qwen-Image-2.1
   painter (reference editing keeps the same face).
2. Animates the person-in-place picture with FastWan2.2-TI2V-5B (4-step distilled image-to-video).

Stops before spending if the workspace's metered cost this cycle is already high (the free credit is $30).
"""
from __future__ import annotations

import io
import json
import os
import time

import modal

CEILING_USD = 20.0
VIDEO_REPO, VIDEO_DIR = "FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers", "/models/fastwan2.2-ti2v-5b"
DIFFUSERS_COMMIT = "c09288269fc9aa6902686dc29c38ef6af77c8d65"

app = modal.App("stickframe-lab-realistic")
weights = modal.Volume.from_name("stickframe-models", create_if_missing=True)
cpu_image = modal.Image.debian_slim(python_version="3.12").pip_install("huggingface_hub", "hf_transfer").env(
    {"HF_HUB_ENABLE_HF_TRANSFER": "1"})
gpu_image = (modal.Image.debian_slim(python_version="3.12").apt_install("git", "ffmpeg")
             .pip_install("torch", "torchvision", "transformers>=4.51", "accelerate", "sentencepiece", "protobuf",
                          "ftfy", "imageio", "imageio-ffmpeg", "pillow", "safetensors", "huggingface_hub")
             .pip_install(f"git+https://github.com/huggingface/diffusers@{DIFFUSERS_COMMIT}")
             .env({"PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"}))


@app.function(image=cpu_image, volumes={"/models": weights}, timeout=3600, cpu=4, memory=8192)
def fetch() -> float:
    from huggingface_hub import snapshot_download
    t = time.time()
    if not os.path.exists(os.path.join(VIDEO_DIR, "model_index.json")):
        snapshot_download(VIDEO_REPO, local_dir=VIDEO_DIR, max_workers=16)
        weights.commit()
    return round(time.time() - t, 1)


@app.function(gpu="L40S", image=gpu_image, volumes={"/models": weights}, timeout=1800, memory=65536)
def animate(png: bytes, prompt: str, width: int = 704, height: int = 1280, frames: int = 121, steps: int = 4) -> dict:
    import torch
    from diffusers import AutoencoderKLWan, UniPCMultistepScheduler, WanImageToVideoPipeline
    from diffusers.utils import export_to_video
    from PIL import Image
    t0 = time.time()
    vae = AutoencoderKLWan.from_pretrained(VIDEO_DIR, subfolder="vae", torch_dtype=torch.float32)
    pipe = WanImageToVideoPipeline.from_pretrained(VIDEO_DIR, vae=vae, torch_dtype=torch.bfloat16)
    pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config, flow_shift=8.0)
    # 121 frames at 704x1280 ran a 48 GB L40S out of memory in the VAE: decode in tiles, keep idle parts on the CPU
    pipe.enable_model_cpu_offload()
    for fn in ("enable_tiling", "enable_slicing"):
        if hasattr(pipe.vae, fn):
            getattr(pipe.vae, fn)()
    load_s = time.time() - t0
    img = Image.open(io.BytesIO(png)).convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    t1 = time.time()
    out = pipe(image=img, prompt=prompt, height=height, width=width, num_frames=frames,
               num_inference_steps=steps, guidance_scale=0.0,
               generator=torch.Generator("cuda").manual_seed(7)).frames[0]
    gen_s = time.time() - t1
    export_to_video(out, "/tmp/clip.mp4", fps=24)
    with open("/tmp/clip.mp4", "rb") as f:
        data = f.read()
    return {"mp4": data, "load_s": round(load_s, 1), "gen_s": round(gen_s, 1)}


LOOK = ("Cinematic photograph, 35mm film still, natural soft light, realistic skin and fabric, shallow depth of "
        "field, subtle film grain, true-to-life colours. ")
PLACE = (LOOK + "A small modern apartment living room at night, warm table lamp beside a grey sofa, a wooden desk "
         "with a laptop by the window, city lights outside, plants, books on a shelf. No people. Vertical frame.")
PERSON = (LOOK + "Full-body photo of a woman in her late twenties with shoulder-length dark hair, wearing an olive "
          "green knit sweater, dark jeans and white sneakers, standing relaxed, facing the camera, plain light grey "
          "studio background.")
TOGETHER = (LOOK + "The woman from Picture 2, same face, hair and clothes, sits on the grey sofa in the living room "
            "from Picture 1, holding her phone and looking at it with a worried expression, lit by the warm lamp. "
            "Vertical frame, medium-wide shot.")
MOTION = ("A woman sits on a sofa at night scrolling her phone, she sighs, looks up thoughtfully and puts the phone "
          "down on her lap; the camera slowly pushes in. Realistic, natural motion, cinematic.")


@app.local_entrypoint()
def main(outdir: str = "lab_out"):
    os.makedirs(outdir, exist_ok=True)
    report: dict = {}

    def metered() -> float:
        return float(modal.Workspace.from_context().billing.summary().metered_cost)

    before = metered()
    report["metered_before_usd"] = round(before, 2)
    print("metered this cycle before:", round(before, 2))
    if before > CEILING_USD:
        raise SystemExit(f"Workspace already at ${before:.2f} this cycle; the lab does not run above ${CEILING_USD}.")

    painter = modal.Cls.from_name("stickframe-painter-v4", "Painter")()
    t = time.time()
    r = painter.paint.remote([{"prompt": PLACE, "width": 768, "height": 1344, "seed": 11},
                              {"prompt": PERSON, "width": 768, "height": 1344, "seed": 12}])
    place, person = r["images"][0]["png"], r["images"][1]["png"]
    r2 = painter.paint.remote([{"prompt": TOGETHER, "width": 768, "height": 1344, "seed": 13, "refs": [place, person]}])
    together = r2["images"][0]["png"]
    report["paint_s"] = round(time.time() - t, 1)
    for name, data in (("place", place), ("person", person), ("together", together)):
        with open(f"{outdir}/{name}.png", "wb") as f:
            f.write(data)

    report["fetch_s"] = fetch.remote()
    v = animate.remote(together, MOTION)
    with open(f"{outdir}/clip.mp4", "wb") as f:
        f.write(v["mp4"])
    report.update(load_s=v["load_s"], gen_s=v["gen_s"])
    report["metered_after_usd"] = round(metered(), 2)
    print(json.dumps(report))
    with open(f"{outdir}/report.json", "w") as f:
        json.dump(report, f)
