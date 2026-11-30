#!/usr/bin/env python3
"""
01_pc_tools/step_a_uart_streamer/verify_spectral_results.py
Visual & Quantitative Frequency Spectrum Verification for Renesas RA6E2 Audio Output.

Analyzes and plots:
  1. Original Noisy Audio (speech + in-band fan/keyboard + out-of-band 6 kHz whine)
  2. Mode 1 FIR Filter Output (out-of-band noise eliminated, in-band noise remains)
  3. Mode 3 TinyML Output (in-band noise suppressed dynamically by neural gains)
  4. Mode 4 Cascaded FIR + TinyML Output (both out-of-band and in-band noise eliminated)
  5. Clean Reference Speech

Uses pure NumPy and Matplotlib (zero external SciPy dependencies).
"""

import os
import wave
import numpy as np
import matplotlib.pyplot as plt

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

INPUT_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "audio_input")
RESULTS_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "uart_results")
PLOTS_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "plots")

os.makedirs(PLOTS_DIR, exist_ok=True)


def load_wav(path: str) -> tuple[np.ndarray, int]:
    with wave.open(path, "rb") as wf:
        fs = wf.getframerate()
        n_frames = wf.getnframes()
        data = wf.readframes(n_frames)
        samples = np.frombuffer(data, dtype=np.int16).astype(np.float32)
    return samples, fs


def compute_welch_psd(x: np.ndarray, n_fft: int = 1024, hop: int = 512, fs: int = 16000):
    """Computes Welch Power Spectral Density using pure NumPy."""
    win = 0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(n_fft) / n_fft))
    win_energy = np.sum(win ** 2)

    psd_accum = np.zeros(n_fft // 2 + 1, dtype=np.float64)
    n_frames = (len(x) - n_fft) // hop
    for i in range(n_frames):
        seg = x[i * hop : i * hop + n_fft] * win
        fft_mag = np.abs(np.fft.rfft(seg))
        psd_accum += (fft_mag ** 2)

    psd = psd_accum / (max(1, n_frames) * win_energy * fs)
    psd_db = 10.0 * np.log10(np.maximum(psd, 1e-12))
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs)
    return freqs, psd_db


def compute_stft_matrix(x: np.ndarray, n_fft: int = 512, hop: int = 128, fs: int = 16000):
    """Computes spectrogram matrix (dB)."""
    win = 0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(n_fft) / n_fft))
    n_frames = (len(x) - n_fft) // hop
    spec = []
    for i in range(n_frames):
        seg = x[i * hop : i * hop + n_fft] * win
        mag = np.abs(np.fft.rfft(seg))
        spec.append(mag)
    spec = np.array(spec).T
    spec_db = 20.0 * np.log10(np.maximum(spec, 1e-6))
    times = np.arange(n_frames) * (hop / fs)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs)
    return times, freqs, spec_db


def main():
    print("=" * 70)
    print("FREQUENCY SPECTRUM VERIFICATION: NOISY vs FIR vs TINYML vs CASCADED")
    print("=" * 70)

    # File paths
    noisy_path = os.path.join(INPUT_DIR, "speech_noisy.wav")
    clean_path = os.path.join(INPUT_DIR, "speech_clean.wav")
    fir_path = os.path.join(RESULTS_DIR, "uart_output_speech_fir.wav")
    tinyml_path = os.path.join(RESULTS_DIR, "uart_output_speech_tinyml.wav")
    cascaded_path = os.path.join(RESULTS_DIR, "uart_output_speech_fir_tinyml.wav")

    # Load audio files
    s_noisy, fs = load_wav(noisy_path)
    s_clean, _ = load_wav(clean_path)
    s_fir, _ = load_wav(fir_path)
    s_tinyml, _ = load_wav(tinyml_path)
    s_cascaded, _ = load_wav(cascaded_path)

    # 1. Compute PSDs
    f_noisy, psd_noisy = compute_welch_psd(s_noisy, n_fft=1024, fs=fs)
    _, psd_clean = compute_welch_psd(s_clean, n_fft=1024, fs=fs)
    _, psd_fir = compute_welch_psd(s_fir, n_fft=1024, fs=fs)
    _, psd_tinyml = compute_welch_psd(s_tinyml, n_fft=1024, fs=fs)
    _, psd_cascaded = compute_welch_psd(s_cascaded, n_fft=1024, fs=fs)

    # 2. Compute Quantitative Spectral Attenuation Metrics
    # Out-of-band: 5 kHz to 7.5 kHz (target for 6 kHz tone)
    oob_mask = (f_noisy >= 5000) & (f_noisy <= 7500)
    oob_noisy = np.mean(psd_noisy[oob_mask])
    oob_fir = np.mean(psd_fir[oob_mask])
    oob_tinyml = np.mean(psd_tinyml[oob_mask])
    oob_cascaded = np.mean(psd_cascaded[oob_mask])

    # In-band voice formant band: 300 Hz to 3000 Hz
    voice_mask = (f_noisy >= 300) & (f_noisy <= 3000)
    voice_clean = np.mean(psd_clean[voice_mask])
    voice_tinyml = np.mean(psd_tinyml[voice_mask])
    voice_cascaded = np.mean(psd_cascaded[voice_mask])

    print(f"\n[1] Out-of-Band Whine Attenuation (5.0 - 7.5 kHz):")
    print(f"    Noisy Input:         {oob_noisy:6.1f} dB")
    print(f"    Mode 1 (FIR):        {oob_fir:6.1f} dB  (Rejection: {oob_noisy - oob_fir:5.1f} dB)")
    print(f"    Mode 3 (TinyML):     {oob_tinyml:6.1f} dB  (Rejection: {oob_noisy - oob_tinyml:5.1f} dB)")
    print(f"    Mode 4 (Cascaded):   {oob_cascaded:6.1f} dB  (Rejection: {oob_noisy - oob_cascaded:5.1f} dB)")

    print(f"\n[2] Voice Formant Preservation (300 Hz - 3.0 kHz):")
    print(f"    Clean Reference:     {voice_clean:6.1f} dB")
    print(f"    Mode 3 (TinyML):     {voice_tinyml:6.1f} dB  (Delta vs Clean: {abs(voice_tinyml - voice_clean):4.2f} dB)")
    print(f"    Mode 4 (Cascaded):   {voice_cascaded:6.1f} dB  (Delta vs Clean: {abs(voice_cascaded - voice_clean):4.2f} dB)")

    # 3. Create Multi-Panel Verification Plot
    fig = plt.figure(figsize=(15, 11), facecolor="#F8F9FA")
    gs = fig.add_gridspec(3, 2, hspace=0.35, wspace=0.25)

    # Panel A: Full Frequency Spectrum (0 - 8 kHz)
    ax0 = fig.add_subplot(gs[0, :])
    ax0.plot(f_noisy / 1000.0, psd_noisy, label="1. Noisy Input (Speech + Fan + Whine)", color="#D32F2F", alpha=0.6, lw=1.2)
    ax0.plot(f_noisy / 1000.0, psd_fir, label="2. Mode 1 FIR Filter (Cuts > 3.4 kHz Whine)", color="#1976D2", lw=1.5)
    ax0.plot(f_noisy / 1000.0, psd_tinyml, label="3. Mode 3 TinyML (Suppresses In-Band Fan/Keyboard)", color="#F57C00", lw=1.5)
    ax0.plot(f_noisy / 1000.0, psd_cascaded, label="4. Mode 4 Cascaded FIR + TinyML (Optimal)", color="#2E7D32", lw=2.0)
    ax0.plot(f_noisy / 1000.0, psd_clean, label="Clean Speech Reference", color="#424242", ls="--", lw=1.2, alpha=0.7)
    ax0.axvline(3.4, color="gray", ls=":", alpha=0.6, label="FIR Cutoff (3.4 kHz)")
    ax0.set_title("Full Spectrum Power Spectral Density (PSD) Comparison (0 to 8 kHz)", fontsize=13, fontweight="bold", pad=8)
    ax0.set_xlabel("Frequency (kHz)", fontsize=11)
    ax0.set_ylabel("Power Density (dB / Hz)", fontsize=11)
    ax0.set_xlim(0, 8)
    ax0.set_ylim(-70, 45)
    ax0.grid(True, ls="--", alpha=0.5)
    ax0.legend(loc="upper right", framealpha=0.92, fontsize=9.5)

    # Panel B: Zoomed In-Band Spectrum (0 - 4 kHz)
    ax1 = fig.add_subplot(gs[1, 0])
    ax1.plot(f_noisy / 1000.0, psd_noisy, color="#D32F2F", alpha=0.5, lw=1.2, label="Noisy Speech")
    ax1.plot(f_noisy / 1000.0, psd_fir, color="#1976D2", alpha=0.7, lw=1.3, label="Mode 1 FIR (Noisy In-Band)")
    ax1.plot(f_noisy / 1000.0, psd_cascaded, color="#2E7D32", lw=2.0, label="Mode 4 FIR + TinyML")
    ax1.plot(f_noisy / 1000.0, psd_clean, color="#424242", ls="--", lw=1.2, label="Clean Speech")
    ax1.set_title("Zoomed In-Band Voice Region (0 to 3.5 kHz)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Frequency (kHz)", fontsize=10)
    ax1.set_ylabel("Power Density (dB)", fontsize=10)
    ax1.set_xlim(0, 3.5)
    ax1.set_ylim(-40, 45)
    ax1.grid(True, ls="--", alpha=0.5)
    ax1.legend(loc="upper right", fontsize=8.5)

    # Panel C: Time-Domain Waveform Comparison (Speech Pause Region: 0.0s - 0.5s)
    t = np.arange(len(s_noisy)) / fs
    pause_mask = (t >= 0.05) & (t <= 0.45)
    ax2 = fig.add_subplot(gs[1, 1])
    ax2.plot(t[pause_mask] * 1000.0, s_noisy[pause_mask], color="#D32F2F", alpha=0.4, lw=1.0, label="Noisy (Fan + Whine)")
    ax2.plot(t[pause_mask] * 1000.0, s_fir[pause_mask], color="#1976D2", alpha=0.6, lw=1.2, label="FIR (Fan Remains)")
    ax2.plot(t[pause_mask] * 1000.0, s_cascaded[pause_mask], color="#2E7D32", lw=1.8, label="FIR + TinyML (Near Silence)")
    ax2.set_title("Speech Pause Region (50 ms to 450 ms): In-Band Noise Floor", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Time (ms)", fontsize=10)
    ax2.set_ylabel("Amplitude (Q15 LSB)", fontsize=10)
    ax2.set_ylim(-12000, 12000)
    ax2.grid(True, ls="--", alpha=0.5)
    ax2.legend(loc="upper right", fontsize=8.5)

    # Panel D: Spectrogram - Noisy Speech Input
    t_spec, f_spec, spec_noisy = compute_stft_matrix(s_noisy, n_fft=512, hop=128, fs=fs)
    ax3 = fig.add_subplot(gs[2, 0])
    im0 = ax3.pcolormesh(t_spec, f_spec / 1000.0, spec_noisy, shading="gouraud", cmap="inferno", vmin=-20, vmax=60)
    ax3.set_title("Spectrogram: 1. Noisy Speech Input (Notice 6 kHz Whine & Noise Haze)", fontsize=10.5, fontweight="bold")
    ax3.set_xlabel("Time (s)", fontsize=9.5)
    ax3.set_ylabel("Frequency (kHz)", fontsize=9.5)
    ax3.set_ylim(0, 8)

    # Panel E: Spectrogram - Mode 4 Cascaded (FIR + TinyML)
    _, _, spec_cascaded = compute_stft_matrix(s_cascaded, n_fft=512, hop=128, fs=fs)
    ax4 = fig.add_subplot(gs[2, 1])
    im1 = ax4.pcolormesh(t_spec, f_spec / 1000.0, spec_cascaded, shading="gouraud", cmap="inferno", vmin=-20, vmax=60)
    ax4.set_title("Spectrogram: 4. Mode 4 FIR + TinyML Output (Clean Formants, Zero Whine)", fontsize=10.5, fontweight="bold")
    ax4.set_xlabel("Time (s)", fontsize=9.5)
    ax4.set_ylabel("Frequency (kHz)", fontsize=9.5)
    ax4.set_ylim(0, 8)

    cbar = fig.colorbar(im1, ax=[ax3, ax4], orientation="horizontal", pad=0.18, aspect=40, fraction=0.04)
    cbar.set_label("Spectral Power (dB)", fontsize=9.5)

    plot_path = os.path.join(PLOTS_DIR, "tinyml_uart_spectral_verification.png")
    plt.savefig(plot_path, dpi=200, bbox_inches="tight")
    plt.close()

    print(f"\n[SAVED] Verification Plot: {os.path.relpath(plot_path, PROJECT_ROOT)}")
    print("=" * 70)


if __name__ == "__main__":
    main()

