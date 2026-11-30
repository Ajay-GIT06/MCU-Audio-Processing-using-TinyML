#!/usr/bin/env python3
"""
01_pc_tools/generate_audio_and_filter.py
Stage 1 [SW LEVEL]: Filter design, coefficient generation, test audio synthesis,
and bit-exact Python reference oracle.

Outputs directly into the structured project folders:
  - 02_firmware_core/coefficients_q15.h
  - 05_data_and_results/audio_input/*.wav & *.pcm
  - 05_data_and_results/audio_output/*_filtered.wav & *.pcm
"""

import os
import wave
import numpy as np

# Resolve paths relative to project root regardless of where script is invoked from
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

FW_CORE_DIR = os.path.join(PROJECT_ROOT, "02_firmware_core")
INPUT_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "audio_input")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "05_data_and_results", "audio_output")

os.makedirs(FW_CORE_DIR, exist_ok=True)
os.makedirs(INPUT_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

FS = 16000          # 16 kHz sample rate
NUM_TAPS = 129      # Type-I linear phase FIR (odd length -> integer delay = 64 samples)
FC = 4000.0         # 4.0 kHz cutoff (-6 dB half-amplitude point)
DURATION_SEC = 3.0  # 3 seconds of audio (48,000 samples)


def design_fir_lowpass(num_taps, fc, fs):
    """
    Designs an ideal sinc low-pass filter truncated by a Hamming window.
    Normalized to unity DC gain (sum = 1.0) and quantized to Q1.15.
    """
    M = (num_taps - 1) / 2.0
    n = np.arange(num_taps)

    fc_norm = fc / fs
    hd = np.sinc(2.0 * fc_norm * (n - M)) * (2.0 * fc_norm)
    w = 0.54 - 0.46 * np.cos(2.0 * np.pi * n / (num_taps - 1))

    h = hd * w
    h = h / np.sum(h)

    hq = np.clip(np.rint(h * 32768.0), -32768, 32767).astype(np.int16)
    diff = 32768 - int(np.sum(hq))
    hq[int(M)] += diff

    return h, hq


def fir_filter_oracle(input_pcm16, hq):
    """
    Performs Q1.15 convolution with persistent circular history.
    Exact arithmetic contract matching 02_firmware_core/fir_filter.c:
      - 64-bit signed accumulator
      - Round |acc| / 32768 to nearest, ties away from zero
      - Clamp strictly to [-32768, 32767]
    """
    num_taps = len(hq)
    history = np.zeros(num_taps, dtype=np.int16)
    output = np.zeros(len(input_pcm16), dtype=np.int16)

    head = 0
    for i, x in enumerate(input_pcm16):
        history[head] = x

        acc = 0
        for k in range(num_taps):
            idx = (head - k) % num_taps
            acc += int(hq[k]) * int(history[idx])

        sign = 1 if acc >= 0 else -1
        abs_acc = abs(acc)
        rounded = (abs_acc + 16384) // 32768
        rounded = sign * rounded

        if rounded > 32767:
            rounded = 32767
        elif rounded < -32768:
            rounded = -32768

        output[i] = np.int16(rounded)
        head = (head + 1) % num_taps

    return output


def save_wav(filepath, pcm16_data, fs=FS):
    with wave.open(filepath, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(fs)
        wf.writeframes(pcm16_data.tobytes())
    print(f"  [SAVED] {os.path.relpath(filepath, PROJECT_ROOT)} ({len(pcm16_data)} samples)")


def save_pcm(filepath, pcm16_data):
    pcm16_data.tofile(filepath)
    print(f"  [SAVED] {os.path.relpath(filepath, PROJECT_ROOT)} ({pcm16_data.nbytes} bytes)")


def generate_dual_tone(duration_sec, fs):
    """1 kHz wanted tone (0.25) + 6 kHz out-of-band whine (0.12)."""
    t = np.arange(int(duration_sec * fs)) / fs
    s1 = 0.25 * np.sin(2.0 * np.pi * 1000.0 * t)
    s2 = 0.12 * np.sin(2.0 * np.pi * 6000.0 * t)
    return np.clip(np.rint((s1 + s2) * 32768.0), -32768, 32767).astype(np.int16)


def generate_synthetic_speech(duration_sec, fs):
    """Formant speech synthesis masked by 6 kHz whine + high-frequency noise."""
    num_samples = int(duration_sec * fs)
    t = np.arange(num_samples) / fs

    f0 = 135.0
    pulse_train = np.zeros(num_samples)
    period_samples = int(fs / f0)
    for p in range(0, num_samples, period_samples):
        pulse_train[p] = 1.0

    vocal = np.zeros(num_samples)
    for f_formant, bw, amp in [(700, 90, 0.5), (1220, 110, 0.3), (2600, 150, 0.15)]:
        damp = np.exp(-np.pi * bw / fs)
        omega = 2.0 * np.pi * f_formant / fs
        ring_len = int(fs * 0.04)
        n_ring = np.arange(ring_len)
        decay = (damp ** n_ring) * np.sin(omega * n_ring)
        vocal += amp * np.convolve(pulse_train, decay, mode='same')

    envelope = 0.5 * (1.0 - np.cos(2.0 * np.pi * 1.5 * t)) * (0.8 + 0.2 * np.sin(2.0 * np.pi * 0.5 * t))
    clean_speech = vocal * envelope
    clean_speech = (clean_speech / (np.max(np.abs(clean_speech)) + 1e-6)) * 0.35

    whine = 0.12 * np.sin(2.0 * np.pi * 6000.0 * t)
    np.random.seed(42)
    noise = np.random.normal(0, 0.03, num_samples)
    high_noise = noise * np.sin(2.0 * np.pi * 6500.0 * t)

    noisy_mix = clean_speech + whine + high_noise
    pcm16 = np.clip(np.rint(noisy_mix * 32768.0), -32768, 32767).astype(np.int16)
    clean_pcm16 = np.clip(np.rint(clean_speech * 32768.0), -32768, 32767).astype(np.int16)
    return pcm16, clean_pcm16


def generate_impulse():
    impulse = np.zeros(256, dtype=np.int16)
    impulse[0] = 32767
    return impulse


def export_c_header(filepath, hq):
    with open(filepath, 'w') as f:
        f.write("/*\n")
        f.write(" * coefficients_q15.h\n")
        f.write(" * Auto-generated 129-tap Low-Pass FIR Filter Coefficients\n")
        f.write(f" * Sampling Rate: {FS} Hz | Cutoff: {FC} Hz | Window: Hamming\n")
        f.write(" * Format: Q1.15 signed 16-bit integer (scale factor: 32768)\n")
        f.write(" */\n\n")
        f.write("#ifndef COEFFICIENTS_Q15_H_\n")
        f.write("#define COEFFICIENTS_Q15_H_\n\n")
        f.write("#include <stdint.h>\n\n")
        f.write(f"#define FIR_NUM_TAPS        {len(hq)}\n")
        f.write(f"#define FIR_GROUP_DELAY     {(len(hq) - 1) // 2}\n")
        f.write(f"#define FIR_SAMPLE_RATE_HZ  {FS}\n")
        f.write(f"#define FIR_CUTOFF_HZ       {int(FC)}\n\n")
        f.write("static const int16_t fir_coeffs_q15[FIR_NUM_TAPS] = {\n")
        for i in range(0, len(hq), 8):
            chunk = hq[i:i+8]
            f.write("    " + ", ".join(f"{val:6d}" for val in chunk))
            if i + 8 < len(hq):
                f.write(",\n")
            else:
                f.write("\n")
        f.write("};\n\n")
        f.write("#endif /* COEFFICIENTS_Q15_H_ */\n")
    print(f"  [SAVED] {os.path.relpath(filepath, PROJECT_ROOT)}")


def main():
    print("=" * 70)
    print("STAGE 1 [PC SW]: GENERATING AUDIO TEST SET & BIT-EXACT FIR ORACLE")
    print("=" * 70)

    print("\n1. Designing 129-tap FIR Lowpass Filter...")
    _, hq = design_fir_lowpass(NUM_TAPS, FC, FS)
    export_c_header(os.path.join(FW_CORE_DIR, "coefficients_q15.h"), hq)
    np.savetxt(os.path.join(OUTPUT_DIR, "coefficients_q15.txt"), hq, fmt="%d")

    print("\n2. Synthesizing Dual-Tone Audio (Before)...")
    two_tone_noisy = generate_dual_tone(DURATION_SEC, FS)
    save_wav(os.path.join(INPUT_DIR, "two_tone_noisy.wav"), two_tone_noisy)
    save_pcm(os.path.join(INPUT_DIR, "two_tone_noisy.pcm"), two_tone_noisy)

    print("\n3. Running Python Reference Oracle on Dual-Tone (After)...")
    two_tone_ref = fir_filter_oracle(two_tone_noisy, hq)
    save_wav(os.path.join(OUTPUT_DIR, "two_tone_filtered.wav"), two_tone_ref)
    save_pcm(os.path.join(OUTPUT_DIR, "two_tone_filtered.pcm"), two_tone_ref)

    print("\n4. Synthesizing Speech + Whine Audio (Before)...")
    speech_noisy, speech_clean = generate_synthetic_speech(DURATION_SEC, FS)
    save_wav(os.path.join(INPUT_DIR, "speech_clean.wav"), speech_clean)
    save_wav(os.path.join(INPUT_DIR, "speech_noisy.wav"), speech_noisy)
    save_pcm(os.path.join(INPUT_DIR, "speech_noisy.pcm"), speech_noisy)

    print("\n5. Running Python Reference Oracle on Speech (After)...")
    speech_ref = fir_filter_oracle(speech_noisy, hq)
    save_wav(os.path.join(OUTPUT_DIR, "speech_filtered.wav"), speech_ref)
    save_pcm(os.path.join(OUTPUT_DIR, "speech_filtered.pcm"), speech_ref)

    print("\n6. Generating Unit Impulse Test Vector...")
    impulse = generate_impulse()
    save_pcm(os.path.join(INPUT_DIR, "impulse_test.pcm"), impulse)

    print("\n" + "=" * 70)
    print("SUCCESS: Test inputs, references, and coefficients generated cleanly.")
    print("=" * 70)


if __name__ == "__main__":
    main()

