"""Render a bounded promotional excerpt while preserving the mixed audio signal."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

BG = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def run(command, **kwargs):
    return subprocess.run(command, check=True, **BG, **kwargs)


def pcm_hash(arguments):
    return subprocess.check_output(
        ["ffmpeg", "-v", "error", "-nostdin", *arguments, "-map", "0:a:0",
         "-c:a", "pcm_s24le", "-f", "hash", "-hash", "sha256", "-"],
        text=True, **BG).strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--start", type=float, required=True)
    p.add_argument("--end", type=float, required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--font", type=Path, required=True)
    args = p.parse_args()
    duration = args.end - args.start
    if args.start < 0 or not 0 < duration < 1200:
        p.error("Require a nonnegative start and an excerpt shorter than 20 minutes")
    source = args.source.resolve(strict=True)
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_suffix(".rendering.mkv")
    work = output.parent / (output.stem + ".evidence")
    if output.exists() or partial.exists() or work.exists():
        raise FileExistsError("Preserve existing output/evidence")
    work.mkdir()
    (work / "label.txt").write_text(args.text, encoding="utf-8")
    # Relative filter paths avoid drive-letter and punctuation escaping in FFmpeg.
    import shutil
    shutil.copyfile(args.font.resolve(strict=True), work / "label-font.ttf")
    video_filter = ("drawtext=fontfile=label-font.ttf:textfile=label.txt:"
                    "expansion=none:fontsize=46:fontcolor=white:borderw=2:"
                    "bordercolor=black@0.8:box=1:boxcolor=black@0.45:boxborderw=14:"
                    "x=(w-text_w)/2:y=145,format=p010le")
    trim = ["-ss", str(args.start), "-i", str(source), "-t", str(duration)]
    command = ["ffmpeg", "-hide_banner", "-v", "warning", "-xerror", "-nostdin",
               "-threads", "3", *trim, "-map", "0:v:0", "-map", "0:a:0",
               "-filter_threads", "2", "-vf", video_filter,
               "-c:v", "hevc_nvenc", "-gpu", "0", "-preset", "p5", "-tune", "hq",
               "-profile:v", "main10", "-rc", "vbr", "-cq", "18", "-b:v", "0",
               "-maxrate", "16M", "-bufsize", "32M", "-fps_mode", "passthrough",
               "-c:a", "flac", "-sample_fmt", "s32", "-map_metadata", "-1",
               "-progress", "progress.txt", "-stats_period", "5", "-n", str(partial)]
    (work / "request.json").write_text(json.dumps({
        "source": str(source), "source_bytes": source.stat().st_size,
        "start": args.start, "end": args.end, "text": args.text,
        "command": command}, ensure_ascii=False, indent=2), encoding="utf-8")
    with (work / "render.log").open("w", encoding="utf-8") as log:
        run(command, cwd=work, stdout=log, stderr=log)
    print("RENDERED; validating full decode and unchanged mixed PCM", flush=True)
    run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", "3",
         "-i", str(partial), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"])
    original_audio = pcm_hash(trim)
    output_audio = pcm_hash(["-i", str(partial)])
    if original_audio != output_audio:
        raise ValueError("Trimmed original/output PCM mismatch; preserve partial")
    media = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(partial)], **BG))
    if abs(float(media["format"]["duration"]) - duration) > 0.15:
        raise ValueError("Unexpected duration")
    for index, seek in enumerate((1, duration / 2, duration - 2)):
        run(["ffmpeg", "-v", "error", "-nostdin", "-ss", str(seek), "-i", str(partial),
             "-frames:v", "1", "-q:v", "2", "-n", str(work / f"sample-{index}.jpg")])
    with partial.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    partial.rename(output)
    (work / "verified.json").write_text(json.dumps({
        "output": str(output), "sha256": sha, "duration": duration,
        "complete_decode_passed": True, "mixed_pcm_identical": True,
        "pcm_hash": output_audio, "media": media}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("VERIFIED " + str(output), flush=True)


if __name__ == "__main__":
    main()
