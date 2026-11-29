import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(os.environ.get("COMFY_BASE_DIR", "/storage/industry/comfyui-base"))
MODEL_DIR = Path(os.environ.get("AUDIO_SEPARATOR_MODEL_DIR", BASE_DIR / "models" / "audio_separator"))
FFMPEG = os.environ.get("VOICE_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("VOICE_FFPROBE", "ffprobe")

ISOLATE_MODEL = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
DEREVERB_MODEL = "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt"
DENOISE_MODEL = "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt"


def run(cmd):
    print("+ " + " ".join(str(c) for c in cmd), file=sys.stderr)
    subprocess.run([str(c) for c in cmd], check=True)


def duration(path):
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return float(json.loads(out)["format"]["duration"])


def decode(src, dst, start, end):
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src]
    if start:
        cmd += ["-ss", start]
    if end:
        cmd += ["-to", end]
    cmd += ["-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s24le", dst]
    run(cmd)


class Stages:
    def __init__(self, work_dir, use_autocast):
        from audio_separator.separator import Separator

        self.work_dir = work_dir
        self.separator = Separator(
            model_file_dir=str(MODEL_DIR),
            output_dir=str(work_dir),
            output_format="WAV",
            sample_rate=44100,
            use_autocast=use_autocast,
        )

    def apply(self, model, src, name):
        self.separator.load_model(model_filename=model)
        instance = self.separator.model_instance
        target = instance.primary_stem_name
        instance.output_single_stem = target
        print(f"[{name}] {model}: keeping stem '{target}'", file=sys.stderr)
        self.separator.separate(str(src), custom_output_names={target: name})
        out = self.work_dir / f"{name}.wav"
        if not out.exists():
            raise SystemExit(f"{model} did not write {out}")
        drop = level_db(src) - level_db(out)
        if drop > MAX_STAGE_DROP_DB:
            print(
                f"warning: [{name}] removed {drop:.0f} dB, the model found almost no '{target}' in this clip; "
                f"skipping this stage and keeping its input",
                file=sys.stderr,
            )
            return src
        return out


MAX_STAGE_DROP_DB = 30


def level_db(path):
    import numpy as np
    import soundfile as sf

    data, _ = sf.read(str(path), dtype="float64")
    rms = float(np.sqrt(np.mean(np.square(data)))) if data.size else 0.0
    return 20 * np.log10(max(rms, 1e-12))


def pre_filters(args):
    filters = ["aformat=channel_layouts=mono"]
    if args.highpass > 0:
        filters.append(f"highpass=f={args.highpass}")
    if args.lowpass > 0:
        filters.append(f"lowpass=f={args.lowpass}")
    if args.fft_denoise:
        filters.append(f"afftdn=nr={args.fft_denoise_amount}:nf=-45:tn=1")
    if args.trim_silence:
        trim = "silenceremove=start_periods=1:start_duration=0:start_threshold=-50dB:start_silence=0.15"
        filters += [trim, "areverse", trim, "areverse"]
    return filters


def measure_loudness(src, filters, target):
    chain = ",".join(filters + [f"loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json"])
    print(f"+ measuring loudness of {src}", file=sys.stderr)
    err = subprocess.run(
        [FFMPEG, "-hide_banner", "-nostats", "-i", str(src), "-af", chain, "-f", "null", "-"],
        check=True,
        capture_output=True,
        text=True,
    ).stderr
    return json.loads(err[err.rindex("{"):err.rindex("}") + 1])


def tidy(src, dst, args):
    dst.parent.mkdir(parents=True, exist_ok=True)
    filters = pre_filters(args)
    m = measure_loudness(src, filters, args.loudness)
    wanted = args.loudness - float(m["input_i"])
    allowed = args.peak_ceiling - float(m["input_tp"])
    gain = min(wanted, allowed)
    if allowed < wanted:
        print(
            f"note: plain gain {gain:+.1f} dB reaches {float(m['input_i']) + gain:.1f} LUFS, not {args.loudness}; "
            f"more would push peaks over {args.peak_ceiling} dBTP, and nothing here limits or compresses",
            file=sys.stderr,
        )
    filters.append(f"volume={gain:.2f}dB")
    if not args.mono:
        filters.append("pan=stereo|c0=0.7071*c0|c1=0.7071*c0")
    run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
        "-af", ",".join(filters), "-ar", "48000", "-c:a", "pcm_s16le", dst,
    ])


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="voice-clean",
        description="Clean a character voice clip for use as MiniMax H3 / LTX reference audio: "
        "isolate the voice, remove reverb, optionally denoise, then tidy with ffmpeg "
        "(rumble cut, light denoise, silence trim, loudness normalize, 48 kHz WAV).",
    )
    p.add_argument("input", type=Path, nargs="?")
    p.add_argument("--list-models", metavar="FILTER", nargs="?", const="",
                   help="list usable models (Roformer .ckpt and VR .pth) whose name contains FILTER, then exit")
    p.add_argument("-o", "--output", type=Path, help="default: <base>/input/<name>_clean.wav")
    p.add_argument("--work-dir", type=Path, help="intermediate stages; default: <base>/audio_cleanup/work/<name>")
    p.add_argument("--start", help="cut start timestamp, e.g. 00:01:05")
    p.add_argument("--end", help="cut end timestamp, e.g. 00:01:11.9")
    p.add_argument("--tidy-only", action="store_true", help="skip all ML stages, ffmpeg tidy only")
    p.add_argument("--no-isolate", action="store_true", help="skip voice/music separation (clean speech, no music)")
    p.add_argument("--no-dereverb", action="store_true")
    p.add_argument("--denoise", action="store_true", help="add the ML denoise stage (for hiss, hum, room noise)")
    p.add_argument("--isolate-model", default=ISOLATE_MODEL)
    p.add_argument("--dereverb-model", default=DEREVERB_MODEL)
    p.add_argument("--denoise-model", default=DENOISE_MODEL)
    p.add_argument("--autocast", action="store_true", help="fp16 autocast on GPU, faster")
    p.add_argument("--highpass", type=int, default=80, help="Hz, 0 disables")
    p.add_argument("--lowpass", type=int, default=0, help="Hz, 0 disables")
    p.add_argument("--no-fft-denoise", dest="fft_denoise", action="store_false")
    p.add_argument("--fft-denoise-amount", type=int, default=8, help="afftdn reduction in dB")
    p.add_argument("--no-trim-silence", dest="trim_silence", action="store_false")
    p.add_argument("--loudness", type=float, default=-16.0, help="integrated LUFS target, reached with plain gain only")
    p.add_argument("--peak-ceiling", type=float, default=-1.0, help="dBTP the gain may not push peaks above")
    p.add_argument("--mono", action="store_true", help="write a 1-channel file instead of dual-mono stereo")
    p.add_argument("--keep-work", action="store_true", help="keep intermediate stage files")
    return p.parse_args(argv)


def list_models(needle):
    from importlib import resources

    scores = json.loads(resources.files("audio_separator").joinpath("models-scores.json").read_text())
    for name in sorted(scores, key=str.lower):
        if not name.endswith((".ckpt", ".pth")) or needle.lower() not in name.lower():
            continue
        stems = scores[name].get("stems") or []
        print(f"{name}  stems={','.join(stems)}  target={scores[name].get('target_stem') or '?'}")


def main(argv=None):
    args = parse_args(argv)
    if args.list_models is not None:
        list_models(args.list_models)
        return
    if args.input is None:
        raise SystemExit("input file required")
    src = args.input.resolve()
    if not src.exists():
        raise SystemExit(f"no such file: {src}")
    name = src.stem
    output = (args.output or BASE_DIR / "input" / f"{name}_clean.wav").resolve()
    work_dir = (args.work_dir or BASE_DIR / "audio_cleanup" / "work" / name).resolve()
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True)

    current = work_dir / "00_source.wav"
    decode(src, current, args.start, args.end)

    if not args.tidy_only:
        plan = []
        if not args.no_isolate:
            plan.append((args.isolate_model, "01_voice"))
        if not args.no_dereverb:
            plan.append((args.dereverb_model, "02_dereverb"))
        if args.denoise:
            plan.append((args.denoise_model, "03_denoise"))
        if plan:
            MODEL_DIR.mkdir(parents=True, exist_ok=True)
            stages = Stages(work_dir, args.autocast)
            for model, stage_name in plan:
                current = stages.apply(model, current, stage_name)

    tidy(current, output, args)

    if not args.keep_work:
        shutil.rmtree(work_dir)
    else:
        print(f"stages kept in {work_dir}", file=sys.stderr)

    length = duration(output)
    print(f"wrote {output} ({length:.2f}s)")
    if length < 3:
        print("warning: under 3s of voice is thin for a voice reference", file=sys.stderr)


if __name__ == "__main__":
    main()
