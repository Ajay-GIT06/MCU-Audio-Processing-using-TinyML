"""Plot and score a completed capture against the shared Hello benchmark."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import wave

import numpy as np

FS = 16000
ROOT = Path(__file__).resolve().parents[1]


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="directory containing capture.json")
    folder = parser.parse_args().capture.resolve()
    if not folder.is_relative_to(ROOT / "results"):
        parser.error("Select a capture under this project's results directory")
    analyze(folder)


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
    if scores:
        (folder / "speech_snr_db.json").write_text(json.dumps(scores, indent=2) + "\n")
    levels = {label: dict(rms_fs=float(np.sqrt(np.mean(x*x))), peak_fs=float(max(abs(x))),
                          rail_samples=int(np.sum((x == -1) | (x == 32767/32768))))
              for label, x in signals.items()}
    (folder / "levels.json").write_text(json.dumps(levels, indent=2) + "\n")


if __name__ == "__main__":
    main()
