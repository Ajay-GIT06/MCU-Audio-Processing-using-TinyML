"""Send WAV hops over a bounded UART window, reconstruct the audio and measure the run."""
import argparse
import csv
import time

import numpy as np
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import wave

from window import handshake, stream

ROOT = Path(__file__).resolve().parents[1]
FS = 16000
HOP = 256

@contextmanager
def transport(args, scratch):
    if args.port:
        import serial
        with serial.Serial(args.port, 115200, timeout=2, write_timeout=2) as port:
            time.sleep(0.5)
            port.reset_input_buffer()
            yield port, port
    else:
        core = ROOT / "firmware/src/02_firmware_core"
        exe = scratch / "uart_sim.exe"
        env = dict(os.environ, TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch))
        subprocess.run([args.host_gcc, "-O2", "-I", core, ROOT / "verification/uart_sim.c",
                        *sorted(core.glob("*.c")), "-lm", "-o", exe], env=env, check=True)
        with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                yield proc.stdout, proc.stdin
            finally:
                proc.stdin.close()
                proc.wait(timeout=10)


def write_wav(path, data):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, FS, 0, "NONE", "not compressed"))
        stream.writeframes(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", type=int, choices=[1,2], default=2, help="Outstanding audio packets")
    transport_group = parser.add_mutually_exclusive_group()
    transport_group.add_argument("--port", help="board virtual COM port (default: COM3)")
    transport_group.add_argument("--simulate", action="store_true")
    parser.add_argument("--host-gcc", default="gcc")
    parser.add_argument("--input", type=Path, help="mono signed PCM16 WAV at 16000 Hz")
    parser.add_argument("--reference", type=Path, help="aligned clean WAV of equal length")
    args = parser.parse_args(argv)
    if args.port is None and not args.simulate:
        args.port = "COM3"
    from analyze_capture import analyze, wav_pcm
    bench = ROOT / "audio/hello"
    input_path = args.input or bench/"noisy.wav"
    reference_path = args.reference or (bench/"clean.wav" if args.input is None else None)
    data = wav_pcm(input_path)
    if not data or len(data) % 2:
        parser.error("Input must contain complete PCM16 samples")
    digest = hashlib.sha256(data).hexdigest()
    clean = wav_pcm(reference_path) if reference_path else None
    if clean is not None and len(clean) != len(data):
        parser.error("Aligned reference must have the same number of samples")
    interval = [0, len(data)//2]
    if args.input is None:
        manifest = json.loads((bench/"manifest.json").read_text())
        if digest != manifest["sha256"]["noisy.pcm"]:
            raise ValueError("Benchmark checksum mismatch")
        if args.reference is None:
            interval = manifest["speech_interval_samples"]
    source = "board" if args.port else "simulator"
    parent = ROOT / "results" / source
    parent.mkdir(parents=True, exist_ok=True)
    delay = HOP
    with tempfile.TemporaryDirectory(dir=parent) as directory:
        scratch = Path(directory)
        with transport(args, scratch) as (reader, writer):
            core_hz = handshake(reader,writer)
            if args.port and not core_hz:
                raise IOError("Board reported zero core clock")
            captured, rows, elapsed = stream(reader, writer, data, args.window)
        run = scratch / "capture"
        run.mkdir()
        # Keep the complete wire reply alongside a listening copy aligned by one hop.
        aligned = captured[delay*2:delay*2 + len(data)]
        (run / "reply.pcm").write_bytes(captured)
        write_wav(run / "output.wav", aligned)
        write_wav(run / "input.wav", data)
        if clean is not None:
            write_wav(run/"reference.wav", clean)
        # Compute hop statistics on real input packets. Flush rows remain in the CSV.
        audio = [row for row in rows if row[2] == "audio"]
        ticks = np.array([row[4] for row in audio], dtype=float)
        def stats(values):
            return dict(mean=float(np.mean(values)), p95=float(np.percentile(values,95)),
                        maximum=float(np.max(values)))
        timing = dict(window=args.window, total_retries=sum(row[6] for row in rows), transfer_seconds=elapsed, effective_samples_per_second=len(data)/2/elapsed,
                      transfer_to_audio_duration_ratio=elapsed/(len(data)/2/FS),
                      audio_packet_roundtrip_ms=stats([row[5] for row in audio]),
                      hop_budget_ms=1000*HOP/FS, audio_blocks=len(audio), flush_blocks=len(rows)-len(audio))
        if args.port:
            timing["configured_core_hz"] = core_hz
            timing["dwt_counter_valid"] = bool(np.all(ticks>0))
            if timing["dwt_counter_valid"]:
                ms = ticks*1000/core_hz
                timing.update(mcu_cycles_per_hop=stats(ticks), mcu_processing_ms=stats(ms),
                              hops_over_budget=int(np.sum(ms>timing["hop_budget_ms"])),
                              mean_compute_budget_percent=float(np.mean(ms)*100/timing["hop_budget_ms"]))
        with (run/"packets.csv").open("w",newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["block","seq","kind","input_samples",
                             "mcu_cycles" if args.port else "simulator_ns_mod32","host_roundtrip_ms","retries"])
            writer.writerows(rows)
        (run/"timing.json").write_text(json.dumps(timing, indent=2)+"\n")
        report = dict(firmware_release="ES-0201", window=args.window, input_name=input_path.name, reference_sha256=hashlib.sha256(clean).hexdigest() if clean is not None else None,
                      score_interval_samples=interval, filter="tinyml", mode=3, transport=source, port=args.port,
                      sample_rate=FS, input_sha256=digest, input_samples=len(data)//2,
                      reply_samples=len(captured)//2, alignment_samples=delay,
                      reply_sha256=hashlib.sha256(captured).hexdigest(),
                      aligned_pcm_sha256=hashlib.sha256(aligned).hexdigest())
        (run / "capture.json").write_text(json.dumps(report, indent=2) + "\n")
        dest = parent / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        analyze(run)
        run.rename(dest)
        print(dest)
        return dest


if __name__ == "__main__":
    main()
