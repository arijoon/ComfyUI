---
name: voice-cleanup
description: Clean up a character voice clip (remove reverb, music, background noise; normalize) so it can be fed to MiniMax H3 / LTX as reference audio, and cut clips out of videos. Trigger when the user asks to clean, de-reverb, denoise, isolate, normalize or cut audio / a voice / an mp3 for a character.
user-invocable: true
---

# voice-cleanup

Three flake packages, run with `nix run` from the repo root (they are deliberately NOT in the
dev shell, so `nix develop` never builds them). Defined in `flake.nix`, pipeline in
`nix/audio/voice_clean.py`. They use their own Nix Python env (`audioEnv`: nixpkgs python3 +
torch-bin CUDA + `audio-separator` 0.48.0) built from a separate pinned input, `nixpkgs-audio`,
so bumping the main `nixpkgs` never rebuilds them. Do not use uv, pip or throwaway venvs.

| Command | What it does |
|---|---|
| `nix run .#voice-cut -- <input> <start> <end> [out.mp3]` | Cut a time range out of any video/audio to MP3 (default `<input>_cut.mp3`). |
| `nix run .#voice-clean -- <input> [options]` | Full cleanup: ML stages, then the ffmpeg tidy. |
| `nix run .#voice-tidy -- <input> [options]` | ffmpeg tidy only (same as `voice-clean --tidy-only`). No models, instant. |

Paths (override base with `COMFY_BASE_DIR`):
- Source clips: `/storage/industry/comfyui-base/audio_cleanup/`
- Default output: `/storage/industry/comfyui-base/input/<name>_clean.wav` (ready for LoadAudio); use `-o` to put it elsewhere, e.g. next to the source
- Stage files: `/storage/industry/comfyui-base/audio_cleanup/work/<name>/` (deleted unless `--keep-work`)
- Models (auto-downloaded on first use): `/storage/industry/comfyui-base/models/audio_separator/`

## voice-clean pipeline

1. Decode (optionally cut with `--start` / `--end`) to 44.1 kHz stereo WAV.
2. `01_voice` — voice/music separation, `model_bs_roformer_ep_317_sdr_12.9755.ckpt`. Skip with `--no-isolate` for plain speech with no music.
3. `02_dereverb` — `dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt`. Skip with `--no-dereverb`.
4. `03_denoise` — only with `--denoise`, `denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt`.
5. ffmpeg tidy: downmix to mono, highpass 80 Hz, light `afftdn` (8 dB), trim leading/trailing silence, then plain gain toward -16 LUFS measured by `loudnorm`, capped so true peaks stay under `--peak-ceiling` (-1 dBTP). No limiter or compressor: `loudnorm`'s dynamic mode (which it falls back to when plain gain would clip) lifts quiet reverb tails and limits consonant peaks, the likely cause of extra reverb and a harsh K reported on lazel.mp3, so a quiet-but-peaky clip may end below -16 LUFS (a `note:` says so). Writes 48 kHz 16-bit WAV as dual-mono stereo at -3 dB per channel so it measures the same as mono (H3's audio VAE is stereo). `--mono` writes 1 channel.

Each ML stage keeps the model's target stem automatically (vocals / noreverb / dry).
Silence guard: if a stage's output is more than 30 dB quieter than its input, the stage is skipped
with a warning and its input is used, so a broken or mismatched model can never silently turn a clip
into silence. If you see that warning, suspect the env first (see below), then try `--no-isolate`.

`rotary-embedding-torch` is pinned to 0.6.5 in `flake.nix` on purpose. audio-separator's Roformer code
reads that library's internals and is only validated on 0.6.x; with nixpkgs' 0.8.9 the vocal models
returned silence and the de-reverb model returned near-garbage, without any error. Do not unpin it or
relax other audio-separator pins without re-testing a clip that has music under the voice.

Useful options: `-o out.wav`, `--keep-work` (compare stages), `--autocast` (fp16, faster on GPU),
`--dereverb-model <file>` / `--isolate-model` / `--denoise-model`, `--highpass 0`, `--lowpass 8000`,
`--no-fft-denoise`, `--fft-denoise-amount 12`, `--no-trim-silence`, `--loudness -18`, `--peak-ceiling -1`.

Alternative models (from audio-separator's list; only Roformer `.ckpt` (MDXC) and VR `.pth` models work —
MDX `.onnx` and Demucs models need `onnx2torch` / `diffq`, which are intentionally not packaged):
- Gentler de-reverb: `dereverb_mel_band_roformer_less_aggressive_anvuew_sdr_18.8050.ckpt`
- Reverb + echo: `dereverb-echo_mel_band_roformer_sdr_13.4843_v2.ckpt`, `UVR-DeEcho-DeReverb.pth`
- Mono-source de-reverb: `dereverb_mel_band_roformer_mono_anvuew.ckpt`
- Other vocal model: `vocals_mel_band_roformer.ckpt`
- Crowd noise: `mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt`
- List usable models: `nix run .#voice-clean -- --list-models` (all) or `-- --list-models reverb` (filtered).
  Some `.ckpt` models in the list are Demucs/MDX23C and may not load; Roformer names are safe.

## Running as an agent

- Nix builds and `nix run` work inside the sandbox. CUDA only works if the session was launched with
  `./run-claude.sh` (it grants `/dev/nvidia*`, `/run/opengl-driver`, `/var/lib/nix-host-gpu`, `/sys`).
  Without it the tools fall back to CPU, which is fine for short clips (~5 s per model on a 4 s clip).
- The wrappers set `NUMBA_CACHE_DIR` (librosa's numba JIT cannot cache into the read-only store); they
  fall back to `$TMPDIR` when `~/.cache` is not writable, as in the sandbox.
- De-reverb models were checked against synthetic room reverb (tail -10 dB, 0.6 s decay): `anvuew` removed ~60% of it, `dereverb_big_mbr` and `UVR-DeEcho-DeReverb` less, `dereverb-echo_..._v2` made it worse. If a stage reports removing almost nothing, the clip is probably already dry to the model.
- Start with the defaults. If speech sounds watery or chopped, re-run with `--no-isolate` or the less
  aggressive de-reverb model, with `--keep-work` to find which stage hurt it. Change one thing per run.
- A good voice reference is 5–15 s of a single speaker, no music, no other voices. Warn if under 3 s.
- Check each stage with `ffmpeg -i f.wav -af ebur128=framelog=quiet:peak=true -f null -` (final file ≤ -16 LUFS).
- New files under `nix/` must be `git add`ed or the flake will not see them.

## Bumping `nixpkgs-audio`

Only bump it on purpose. torch-bin pulls CUDA libraries; `libnvshmem` is compiled from source
unless the exact revision is in `cache.nixos-cuda.org` (cache.nixos.org has no unfree CUDA).
Pick a revision the nixos-cuda Hydra has built:

```
curl -s -H 'Accept: application/json' https://hydra.nixos-cuda.org/jobset/nixos-cuda/channel-unstable/evals \
  | python3 -c "import json,sys;[print(e['id'],e['jobsetevalinputs']['nixpkgs']['revision']) for e in json.load(sys.stdin)['evals'][:5]]"
```

Then check nothing CUDA-related would build:
`nix build --dry-run --override-input nixpkgs-audio github:NixOS/nixpkgs/<rev> .#voice-clean` — only
einops, julius, rotary-embedding-torch, audio-separator, the python env and the wrappers should be in
"will be built". If so, set `nixpkgs-audio.url = "github:NixOS/nixpkgs/<rev>"` and run
`nix flake update nixpkgs-audio`.
