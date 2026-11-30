"""Run the same clip at window 1 and 2 and check every returned audio sample."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc_tools"))
from run import main as capture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--simulate", action="store_true")
    target.add_argument("--port", default="COM3")
    parser.add_argument("--host-gcc", default="gcc")
    args = parser.parse_args()
    link = ["--simulate","--host-gcc",args.host_gcc] if args.simulate else ["--port",args.port]
    runs = [capture([*link,"--window",str(width)]) for width in (1,2)]
    raw = [(folder/"reply.pcm").read_bytes() for folder in runs]
    if raw[0] != raw[1]:
        raise RuntimeError("Window sizes produced different samples")
    with wave.open(str(ROOT/"verification/expected_hello.wav")) as golden:
        expected = golden.readframes(golden.getnframes())
    with wave.open(str(runs[1]/"output.wav")) as current:
        aligned = current.readframes(current.getnframes())
    timing = [json.loads((folder/"timing.json").read_text()) for folder in runs]
    summary = dict(transport="simulator" if args.simulate else "board",
                   captures=[str(run.relative_to(ROOT)) for run in runs],
                   raw_samples_compared=len(raw[0])//2, aligned_samples=len(aligned)//2,
                   raw_outputs_identical=True, matches_shipped_host_reference=aligned==expected,
                   aligned_pcm_sha256=hashlib.sha256(aligned).hexdigest(),
                   transfer_seconds=[t["transfer_seconds"] for t in timing],
                   elapsed_ratio_window1_to_window2=timing[0]["transfer_seconds"]/timing[1]["transfer_seconds"])
    print(json.dumps(summary,indent=2))
    (runs[1]/"comparison.json").write_text(json.dumps(summary,indent=2)+"\n")
    if args.simulate and aligned != expected:
        raise RuntimeError("Current DSP differs from the shipped host reference (expected after retraining)")


if __name__ == "__main__":
    main()
