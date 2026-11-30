# Local setup

ComfyUI runs via the `run` script in `flake.nix`:
`python main.py --base-directory /storage/industry/comfyui-base --output-directory ~/mnt/comfy/ --high-ram --enable-triton-backend --use-ck-attention --offline`.
User data lives in `/storage/industry/comfyui-base`, not in this repo:

- Models: `/storage/industry/comfyui-base/models/`
- Custom nodes: `/storage/industry/comfyui-base/custom_nodes/`
- Saved workflows: `/storage/industry/comfyui-base/user/default/workflows/`
- Inputs: `/storage/industry/comfyui-base/input/`
- Logs: `/storage/industry/comfyui-base/user/comfyui.log`
- Outputs: `~/mnt/comfy/`

Hardware: one NVIDIA GPU with 32 GB VRAM, 190 GB system RAM, PyTorch 2.12 cu130.

Video with sound: `LTX25_Uncensored_I2V.json` / `LTX25_Uncensored_T2V.json`, prompting notes in
`LTX25_Prompting_Guide.md` (all in the workflows dir). Official templates live in `blueprints/`
(e.g. `Image to Video (MiniMax H3).json`).
