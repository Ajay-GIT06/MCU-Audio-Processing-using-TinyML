#!/usr/bin/env python3
"""
01_pc_tools/play_and_compare.py
Stage 1 [SW LEVEL]: Listens to Before vs. After audio and generates comparative
Power Spectral Density (PSD) and time-domain waveform plots.

Reads audio from 05_data_and_results/audio_input & audio_output.
Outputs plots into 05_data_and_results/plots/.
"""

import os
import wave
import argparse
import numpy as np
import matplotlib.pyplot as plt

try:
    import winsound
    HAS_WINSOUND = True
except ImportError:
    HAS_WINSOUND = False

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

INPUT_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "audio_input")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "audio_output")
PLOTS_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "plots")

os.makedirs(PLOTS_DIR, exist_ok=True)


def sync_c_outputs_to_wav(fs=16000):
    """Converts C-testbench raw .pcm output files into playable .wav files."""
    for name in ["c_output_two_tone", "c_output_speech"]:
        pcm_path = os.path.join(OUTPUT_DIR, f"{name}.pcm")
        wav_path = os.path.join(OUTPUT_DIR, f"{name}.wav")
        if os.path.exists(pcm_path):
            data = np.fromfile(pcm_path, dtype=np.int16)
            with wave.open(wav_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(fs)
                wf.writeframes(data.tobytes())
            print(f"  [SYNC WAV] {os.path.relpath(wav_path, PROJECT_ROOT)}")


def read_wav(filename):
    with wave.open(filename, 'rb') as wf:
        n_channels = wf.getnchannels()
        fs = wf.getframerate()
        n_frames = wf.getnframes()
        raw_bytes = wf.readframes(n_frames)
        data = np.frombuffer(raw_bytes, dtype=np.int16)
        if n_channels > 1:
            data = data.reshape(-1, n_channels)[:, 0]
        return fs, data


def compute_psd(signal, fs, nfft=2048):
    sig = signal[512:].astype(np.float64) / 32768.0
    if len(sig) < nfft:
        nfft = len(sig)

    hop = nfft // 2
    window = 0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(nfft) / (nfft - 1)))
    win_power = np.sum(window ** 2)

    psd_accum = np.zeros(nfft // 2 + 1)
    count = 0
    for start in range(0, len(sig) - nfft + 1, hop):
        segment = sig[start:start + nfft] * window
        spectrum = np.fft.rfft(segment)
        psd_accum += (np.abs(spectrum) ** 2) / (fs * win_power)
        count += 1

    if count > 0:
        psd_accum /= count
    freqs = np.fft.rfftfreq(nfft, d=1.0 / fs)
    psd_db = 10.0 * np.log10(np.maximum(psd_accum, 1e-15))
    return freqs, psd_db


def plot_before_vs_after(before_wav, after_wav, output_png, title):
    fs1, y_before = read_wav(before_wav)
    fs2, y_after = read_wav(after_wav)
    assert fs1 == fs2, "Sample rates must match"
    fs = fs1

    freqs, psd_before = compute_psd(y_before, fs)
    _, psd_after = compute_psd(y_after, fs)

    fig, (ax_time, ax_freq) = plt.subplots(2, 1, figsize=(10, 8))
    fig.suptitle(title, fontsize=14, fontweight='bold')

    duration_ms = 40.0
    num_pts = int(fs * duration_ms / 1000.0)
    t_ms = np.arange(num_pts) / fs * 1000.0

    ax_time.plot(t_ms, y_before[:num_pts] / 32768.0, label='Before (Noisy Input)', color='red', alpha=0.7, linewidth=1.2)
    ax_time.plot(t_ms, y_after[:num_pts] / 32768.0, label='After (C Engine Output)', color='blue', alpha=0.85, linewidth=1.5)
    ax_time.set_title("Time-Domain Waveform (First 40 ms)", fontsize=11)
    ax_time.set_xlabel("Time (ms)")
    ax_time.set_ylabel("Normalized Amplitude [-1.0, +1.0]")
    ax_time.grid(True, linestyle='--', alpha=0.6)
    ax_time.legend(loc='upper right')

    ax_freq.plot(freqs, psd_before, label='Before (Noisy Input)', color='red', alpha=0.7, linewidth=1.2)
    ax_freq.plot(freqs, psd_after, label='After (C Engine Output)', color='blue', alpha=0.85, linewidth=1.5)

    ax_freq.axvline(x=4000, color='green', linestyle=':', linewidth=1.5, label='Cutoff fc = 4 kHz')
    ax_freq.axvline(x=6000, color='darkorange', linestyle='--', linewidth=1.2, label='6 kHz Noise Spike')

    ax_freq.set_title("Power Spectral Density (PSD - Welch Average)", fontsize=11)
    ax_freq.set_xlabel("Frequency (Hz)")
    ax_freq.set_ylabel("Power / Frequency (dB/Hz)")
    ax_freq.set_xlim(0, fs / 2)
    ax_freq.set_ylim(-90, 0)
    ax_freq.grid(True, linestyle='--', alpha=0.6)
    ax_freq.legend(loc='upper right')

    plt.tight_layout()
    plt.savefig(output_png, dpi=200)
    plt.close()
    print(f"  [PLOT SAVED] {os.path.relpath(output_png, PROJECT_ROOT)}")


def play_audio(filename, label):
    if not HAS_WINSOUND:
        print(f"  [AUDIO] Audio playback via winsound is only available on Windows.")
        return
    print(f"\n>>> Playing {label}: {os.path.relpath(filename, PROJECT_ROOT)} ...")
    winsound.PlaySound(filename, winsound.SND_FILENAME)
    print(f"    Finished playing {label}.")


def main():
    parser = argparse.ArgumentParser(description="Stage 1 Audio Player and Inspector")
    parser.add_argument("--play", action="store_true", help="Play audio files through PC speakers")
    parser.add_argument("--test", choices=["two_tone", "speech", "all"], default="all", help="Which test to inspect/play")
    args = parser.parse_args()

    print("=" * 70)
    print("STAGE 1 [PC SW]: BEFORE VS. AFTER AUDIO INSPECTION & PLOTTING")
    print("=" * 70)

    sync_c_outputs_to_wav()

    tt_in = os.path.join(INPUT_DIR, "two_tone_noisy.wav")
    tt_out = os.path.join(OUTPUT_DIR, "c_output_two_tone.wav")
    if not os.path.exists(tt_out):
        tt_out = os.path.join(OUTPUT_DIR, "two_tone_filtered.wav")

    sp_in = os.path.join(INPUT_DIR, "speech_noisy.wav")
    sp_out = os.path.join(OUTPUT_DIR, "c_output_speech.wav")
    if not os.path.exists(sp_out):
        sp_out = os.path.join(OUTPUT_DIR, "speech_filtered.wav")

    if args.test in ["two_tone", "all"]:
        print("\n1. Generating Dual-Tone Comparison Plot...")
        plot_before_vs_after(tt_in, tt_out,
                             os.path.join(PLOTS_DIR, "two_tone_comparison.png"),
                             "Dual-Tone Test: 1 kHz Voice Tone vs. 6 kHz Whine Suppression")

    if args.test in ["speech", "all"]:
        print("\n2. Generating Synthetic Speech Comparison Plot...")
        plot_before_vs_after(sp_in, sp_out,
                             os.path.join(PLOTS_DIR, "speech_comparison.png"),
                             "Speech Test: Formant Vowel Audio vs. 6 kHz Whine Suppression")

    if args.play:
        if args.test in ["two_tone", "all"]:
            print("\n" + "-" * 50)
            print("Listening to DUAL-TONE Test:")
            play_audio(tt_in, "BEFORE (1 kHz + 6 kHz Whine)")
            play_audio(tt_out, "AFTER (Filtered - Whine Removed)")

        if args.test in ["speech", "all"]:
            print("\n" + "-" * 50)
            print("Listening to SPEECH Test:")
            play_audio(sp_in, "BEFORE (Speech + 6 kHz Whine)")
            play_audio(sp_out, "AFTER (Filtered - Whine Removed)")
    else:
        print("\n[NOTE] To play audio directly from terminal, run:")
        print("       python 01_pc_tools/play_and_compare.py --play")

    print("\n" + "=" * 70)


if __name__ == "__main__":
    main()

