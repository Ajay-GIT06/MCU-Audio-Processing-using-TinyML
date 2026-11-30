"""Send WAV hops over a bounded UART window, reconstruct the audio and measure the run."""
import argparse
import csv
import time

import numpy as np
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import wave

from window import handshake, stream

ROOT = Path(__file__).resolve().parents[1]
FS = 16000
HOP = 256

def write_wav(path, data):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, FS, 0, "NONE", "not compressed"))
        stream.writeframes(data)


def capture(args, width):
    import serial
    bench = ROOT / "audio"
    input_path = args.input or bench/"noisy.wav"
    reference_path = args.reference or (bench/"clean.wav" if args.input is None else None)
    data = wav_pcm(input_path)
    if not data or len(data) % 2:
        raise ValueError("Input must contain complete PCM16 samples")
    digest = hashlib.sha256(data).hexdigest()
    clean = wav_pcm(reference_path) if reference_path else None
    if clean is not None and len(clean) != len(data):
        raise ValueError("Aligned reference must have the same number of samples")
    interval = [0, len(data)//2]
    if args.input is None and args.reference is None:
        interval = [8000,17285]  # Spoken interval in the bundled Hello.
    source = "board"
    parent = ROOT / "results" / source
    parent.mkdir(parents=True, exist_ok=True)
    delay = HOP
    with tempfile.TemporaryDirectory(dir=parent) as directory:
        scratch = Path(directory)
        with serial.Serial(args.port, 115200, timeout=2, write_timeout=2) as port:
            time.sleep(0.5)
            port.reset_input_buffer()
            core_hz = handshake(port,port)
            if core_hz != 200_000_000:
                raise IOError("Expected a 200 MHz core clock")
            captured, rows, elapsed = stream(port, port, data, width)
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
        timing = dict(window=width, total_retries=sum(row[6] for row in rows), transfer_seconds=elapsed, effective_samples_per_second=len(data)/2/elapsed,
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
                             "mcu_cycles","host_roundtrip_ms","retries"])
            writer.writerows(rows)
        (run/"timing.json").write_text(json.dumps(timing, indent=2)+"\n")
        report = dict(firmware_release="ES-0302", window=width, input_name=input_path.name, reference_sha256=hashlib.sha256(clean).hexdigest() if clean is not None else None,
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



def wav_pcm(path):
    with wave.open(str(path)) as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, FS):
            raise ValueError(f"Unexpected WAV format in {path}")
        data = w.readframes(w.getnframes())
        if len(data) != w.getnframes()*2:
            raise ValueError(f"Truncated PCM data in {path}")
        return data


def density(x):
    # One-sided Welch density in FS^2/Hz. Full-scale sine has mean square 0.5.
    if len(x) < 512:
        x = np.pad(x, (0, 512-len(x)))
    frames = np.lib.stride_tricks.sliding_window_view(x, 512)[::256]
    win = np.hanning(512)
    spectra = np.fft.rfft((frames - frames.mean(axis=1, keepdims=True)) * win)
    psd = np.mean(abs(spectra)**2, axis=0) / (FS * sum(win**2))
    psd[1:-1] *= 2
    return np.fft.rfftfreq(512, 1/FS), psd


def analyze(folder):
    meta = json.loads((folder / "capture.json").read_text())
    noisy = wav_pcm(folder / "input.wav")
    clean_path = folder / "reference.wav"
    out = wav_pcm(folder / "output.wav")
    if (hashlib.sha256(noisy).hexdigest() != meta["input_sha256"] or
            hashlib.sha256(out).hexdigest() != meta["aligned_pcm_sha256"] or len(out) != len(noisy)):
        raise ValueError("Capture PCM checksum or length mismatch")
    data = {}
    if meta.get("reference_sha256"):
        clean = wav_pcm(clean_path)
        if len(clean) != len(noisy) or hashlib.sha256(clean).hexdigest() != meta["reference_sha256"]:
            raise ValueError("Reference mismatch")
        data["Clean"] = clean
    data.update(Noisy=noisy, Output=out)
    signals = {label: np.frombuffer(pcm, "<i2").astype(float)/32768 for label, pcm in data.items()}
    scores = {}
    if "Clean" in signals:
        start, stop = meta["score_interval_samples"]
        speech = signals["Clean"][start:stop]
        energy = np.sum(speech**2)
        for label in ("Noisy","Output"):
            error = np.sum((signals[label][start:stop]-speech)**2)
            scores[label] = float(10*np.log10(energy/error)) if error and energy else None
        if all(v is not None for v in scores.values()):
            scores["improvement_db"] = scores["Output"] - scores["Noisy"]
    with tempfile.TemporaryDirectory(dir=folder) as cache:
        os.environ["MPLCONFIGDIR"] = cache
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, (upper, lower) = plt.subplots(2, 1, figsize=(9, 7), constrained_layout=True)
        levels = {}
        for label, x in signals.items():
            freq, power = density(x)
            levels[label] = 10*np.log10(np.maximum(power, 1e-20))
            upper.plot(freq, levels[label], label=label)
        upper.set(title=f"{meta['filter']} | {meta['transport']} | {meta.get('input_name','Hello')}", ylabel="PSD (dBFS/Hz)")
        upper.legend()
        # Exclude weakly excited bins where a spectral ratio is poorly determined.
        valid = levels["Noisy"] > max(levels["Noisy"]) - 65
        gain = np.where(valid, levels["Output"] - levels["Noisy"], np.nan)
        lower.plot(freq, gain, label="Output/input PSD ratio on Hello")
        lower.set(xlabel="Frequency (Hz)", ylabel="Gain (dB)")
        lower.legend()
        for ax in (upper, lower):
            ax.set_xlim(0, FS/2)
            ax.grid(alpha=.25)
        fig.savefig(folder / "spectra.png", dpi=150)
        plt.close(fig)
        # A shared dB scale makes short in-band transients comparable across panels.
        fig, axes = plt.subplots(len(signals), 1, figsize=(9, 2.4*len(signals)),
                                 sharex=True, constrained_layout=True)
        for ax, (label, samples) in zip(axes, signals.items()):
            padded = np.pad(samples, (128,128))
            frames = np.lib.stride_tricks.sliding_window_view(padded,256)[::64]
            amplitude = abs(np.fft.rfft(frames*np.hanning(256))) / (np.hanning(256).sum()/2)
            db = 20*np.log10(np.maximum(amplitude,1e-6))
            image = ax.pcolormesh(np.arange(len(db))*64/FS, np.fft.rfftfreq(256,1/FS),
                                  db.T, shading="nearest", vmin=-85, vmax=0)
            ax.set(ylabel="Hz", title=label, ylim=(0,5000))
            for edge in (1750,3000):
                ax.axhline(edge,color="white",linewidth=.4,linestyle=":")
        axes[-1].set_xlabel("Time (s)")
        fig.colorbar(image, ax=axes, label="dBFS")
        fig.savefig(folder/"spectrogram.png", dpi=130)
        plt.close(fig)
    if scores:
        (folder / "speech_snr_db.json").write_text(json.dumps(scores, indent=2) + "\n")
    levels = {label: dict(rms_fs=float(np.sqrt(np.mean(x*x))), peak_fs=float(max(abs(x))),
                          rail_samples=int(np.sum((x == -1) | (x == 32767/32768))))
              for label, x in signals.items()}
    (folder / "levels.json").write_text(json.dumps(levels, indent=2) + "\n")



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM3")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    runs = [capture(args, width) for width in (1,2)]
    raw = [(run/"reply.pcm").read_bytes() for run in runs]
    if raw[0] != raw[1]:
        raise RuntimeError("Returned PCM differs between windows")
    times = [json.loads((run/"timing.json").read_text())["transfer_seconds"] for run in runs]
    report = dict(raw_outputs_identical=True, raw_samples=len(raw[0])//2,
                  captures=[str(p.relative_to(ROOT)) for p in runs],
                  transfer_seconds=times, elapsed_ratio_window1_to_window2=times[0]/times[1])
    print(json.dumps(report,indent=2))
    (runs[1]/"comparison.json").write_text(json.dumps(report,indent=2))


if __name__ == "__main__":
    main()
