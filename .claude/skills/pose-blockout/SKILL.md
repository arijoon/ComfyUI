---
name: pose-blockout
description: Turn an image of people into a grey mannequin / 3D blockout of the same poses on plain white (no faces, hair or costumes), or crop it down to a contact point, for use as a pose reference. Trigger when the user asks for a mannequin, blockout, grey dummy, pose-only reference, or to strip identity/costume from a pose image.
user-invocable: true
---

# pose-blockout

Two ways to get a pose-only reference from an image, best first. Everything needed is already
installed; nothing to download.

## 1. Grey mannequin on white (best)

Use the saved workflow `qwenimg2img.json` (Qwen Image Edit) in
`/storage/industry/comfyui-base/user/default/workflows/`:

- Load Image (node 4): the source image, placed in `/storage/industry/comfyui-base/input/`.
- Edit Instruction (Positive) (node 6): the prompt below, adapted to the number of people and the contact that matters.
- Negative (node 7): add `face, eyes, hair, clothing, skin texture, background, props, text`.
- Models: `qwen_image_edit_fp8_e4m3fn.safetensors`, clip `qwen_2.5_vl_7b_fp8_scaled.safetensors` (type `qwen_image`), vae `qwen_image_vae.safetensors`.
- KSampler: 20 steps, cfg 2.5. With the Lightning 8-step LoRA (node 13, bypassed by default): 8 steps, cfg 1.0.
- Keep denoise at 1.0. Pose consistency comes from the reference latents, not a lower denoise.

Prompt:

```
Replace both people with plain smooth matte grey mannequins in exactly the same poses, positions and camera angle. Keep every contact point identical, especially the head resting against the hip. Featureless egg-shaped heads with no faces, no hair, no clothing, no accessories. Pure plain white background, soft even studio lighting, no shadows on the floor, no props.
```

Change "both people" and "the head resting against the hip" to fit the image. Name the one contact
or overlap the user cares about explicitly; that is what the edit model most often drifts.

Check the result against the source: limb angles, which body part touches which, and the camera
angle. If the pose drifted, move "Keep the exact pose and every contact point" to the start of the
prompt, describe the pose in one plain sentence, and re-run with a new seed. Change one thing per run.

Fallback when the edit keeps breaking the pose: `comfyui_controlnet_aux` preprocessors (Depth
Anything v2 depth, DSINE normals) keep the pose exactly, but give a grey depth/normal map rather than a
clean mannequin on white.

## 2. Crop to the contact (second best)

Crop the real image down to only the contact area (e.g. head against hip), cutting faces, hair and
costume detail out of frame where possible. Any of:

- ComfyUI's built-in `ImageCrop` node (width, height, x, y).
- ImageMagick through nix, run from the repo or base dir, never `/tmp`:
  `nix run nixpkgs#imagemagick -- input.png -crop 600x600+400+300 +repage crop.png`
  (`WxH+X+Y`: crop size, then offset from the top-left).

Get the source size first with `nix run nixpkgs#imagemagick -- identify input.png` to pick the offsets.

## Running as an agent

- Only queue the workflow in ComfyUI (e.g. with the prompt-comfy skill) when the user explicitly asks;
  otherwise hand them the prompt and settings.
- Outputs land in `~/mnt/comfy/` with the `qwenimg2img` prefix. Put the chosen result into
  `/storage/industry/comfyui-base/input/` to use it as a reference image in another workflow.
