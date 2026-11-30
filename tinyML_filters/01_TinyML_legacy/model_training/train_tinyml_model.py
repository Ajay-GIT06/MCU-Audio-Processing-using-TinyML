#!/usr/bin/env python3
"""
tinyML/train_tinyml_model.py
Self-Contained Training & INT8 Quantization Script for Speech Enhancement.
Can be executed locally (if TensorFlow is installed) or pasted into Google Colab.

Architecture:
  - Input: 96 normalized Mel band log-energies (3 frames: [t, t-1, t-2])
  - Dense(64, ReLU)
  - Dense(32, Sigmoid)
  - Loss: Mean Squared Error (MSE) against Ideal Ratio Mask (IRM)
  - Output: Auto-generates 'tinyml_weights_int8.h' for bare-metal C deployment.
"""

import os
import numpy as np

FS = 16000
N_FFT = 512
HOP = 256
N_BINS = N_FFT // 2 + 1  # 257 bins
N_BANDS = 32


def build_filterbank(n_bands=32, n_bins=257, fs=16000):
    def hz_to_mel(f): return 2595.0 * np.log10(1.0 + f / 700.0)
    def mel_to_hz(m): return 700.0 * (10.0 ** (m / 2595.0) - 1.0)

    mel_pts = np.linspace(hz_to_mel(62.5), hz_to_mel(fs / 2.0 - 100.0), n_bands)
    hz_pts = mel_to_hz(mel_pts)
    center_bins = np.round(hz_pts / (fs / N_FFT)).astype(int)
    center_bins[0] = max(2, center_bins[0])
    for i in range(1, n_bands):
        if center_bins[i] <= center_bins[i - 1] + 1:
            center_bins[i] = center_bins[i - 1] + 2

    W = np.zeros((n_bands, n_bins), dtype=np.float32)
    for b in range(n_bands):
        c = center_bins[b]
        if b == 0:
            W[b, 0:c + 1] = 1.0
        else:
            prev_c = center_bins[b - 1]
            for k in range(prev_c, c + 1):
                W[b, k] = (k - prev_c) / float(c - prev_c)
        if b == n_bands - 1:
            W[b, c:n_bins] = 1.0
        else:
            next_c = center_bins[b + 1]
            for k in range(c, next_c + 1):
                W[b, k] = (next_c - k) / float(next_c - c)
    return W, center_bins


def generate_synthetic_training_data(duration_sec=300):
    total_samples = int(duration_sec * FS)
    t = np.arange(total_samples) / FS

    # 1. Clean speech harmonic vowel simulation (pitch F0=130 Hz + formants F1/F2/F3)
    clean = np.zeros(total_samples)
    for f0 in [110.0, 135.0, 160.0]:
        pulses = (np.sin(2 * np.pi * f0 * t) > 0.95).astype(float)
        for f_form, amp in [(650, 0.4), (1200, 0.3), (2500, 0.15)]:
            clean += amp * pulses * np.sin(2 * np.pi * f_form * t)

    # Apply syllable modulation & silence pauses
    syllables = 0.5 * (1.0 - np.cos(2 * np.pi * 2.0 * t)) * (np.sin(2 * np.pi * 0.3 * t) > -0.2)
    clean = clean * syllables
    clean = (clean / (np.max(np.abs(clean)) + 1e-6)) * 0.4

    # 2. In-band real-world noise mixture
    fan_hum = 0.15 * np.sin(2 * np.pi * 120.0 * t) + 0.08 * np.sin(2 * np.pi * 240.0 * t)
    noise_carrier = np.random.normal(0, 0.05, total_samples)
    keyboard_clicks = (np.random.uniform(0, 1, total_samples) > 0.998).astype(float)
    keyboard = np.convolve(keyboard_clicks, np.hanning(400), mode='same') * 0.2

    noise = fan_hum + noise_carrier + keyboard
    noisy = clean + noise
    return clean, noise, noisy


def extract_dataset(clean, noise, noisy, W_fb):
    win = 0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(N_FFT) / N_FFT))
    n_frames = (len(clean) - N_FFT) // HOP

    features = []
    gain_targets = []

    for i in range(n_frames):
        idx = i * HOP
        c_frame = clean[idx:idx + N_FFT] * win
        n_frame = noise[idx:idx + N_FFT] * win
        x_frame = noisy[idx:idx + N_FFT] * win

        P_c = np.abs(np.fft.rfft(c_frame)) ** 2
        P_n = np.abs(np.fft.rfft(n_frame)) ** 2
        P_x = np.abs(np.fft.rfft(x_frame)) ** 2

        E_c = np.dot(W_fb, P_c)
        E_n = np.dot(W_fb, P_n)
        E_x = np.dot(W_fb, P_x)

        feat = np.log10(E_x + 1e-6)
        features.append(feat)

        # Ideal Ratio Mask target: sqrt(E_speech / (E_speech + E_noise))
        g_ideal = np.sqrt(E_c / (E_c + E_n + 1e-6))
        gain_targets.append(np.clip(g_ideal, 0.0, 1.0))

    features = np.array(features, dtype=np.float32)
    gain_targets = np.array(gain_targets, dtype=np.float32)

    # Normalize features
    mean = np.mean(features, axis=0)
    std = np.std(features, axis=0) + 1e-6
    norm_feat = (features - mean) / std

    # Assemble 3-frame causal context [t, t-1, t-2] -> 96 inputs
    X_context = []
    Y_target = []
    for t in range(2, len(norm_feat)):
        ctx = np.concatenate([norm_feat[t], norm_feat[t - 1], norm_feat[t - 2]])
        X_context.append(ctx)
        Y_target.append(gain_targets[t])

    return np.array(X_context, dtype=np.float32), np.array(Y_target, dtype=np.float32), mean, std


def export_c_header_weights(model, feat_mean, feat_std, filename="tinyml_weights_int8.h"):
    w1, b1 = model.layers[0].get_weights()  # (96, 64), (64,)
    w2, b2 = model.layers[1].get_weights()  # (64, 32), (32,)

    scale_w1 = float(np.max(np.abs(w1)) / 127.0)
    w1_int8 = np.clip(np.round(w1 / scale_w1), -128, 127).astype(np.int8)

    scale_w2 = float(np.max(np.abs(w2)) / 127.0)
    w2_int8 = np.clip(np.round(w2 / scale_w2), -128, 127).astype(np.int8)

    feat_inv_std = 1.0 / feat_std

    with open(filename, "w") as f:
        f.write("/* Auto-generated TinyML Model Weights (Bare-Metal C Header) */\n")
        f.write("#ifndef TINYML_WEIGHTS_INT8_H_\n#define TINYML_WEIGHTS_INT8_H_\n\n")
        f.write("#include <stdint.h>\n\n")
        f.write("#define MODEL_INPUT_DIM   96\n")
        f.write("#define MODEL_HIDDEN_DIM  64\n")
        f.write("#define MODEL_OUTPUT_DIM  32\n\n")

        f.write(f"static const float SCALE_W1 = {scale_w1:.8f}f;\n")
        f.write(f"static const float SCALE_W2 = {scale_w2:.8f}f;\n\n")

        f.write("static const float FEAT_MEAN[32] = {\n  ")
        f.write(", ".join([f"{x:.6f}f" for x in feat_mean]))
        f.write("\n};\n\n")

        f.write("static const float FEAT_INV_STD[32] = {\n  ")
        f.write(", ".join([f"{x:.6f}f" for x in feat_inv_std]))
        f.write("\n};\n\n")

        f.write("static const int8_t W1_INT8[96][64] = {\n")
        for i in range(96):
            row = ", ".join([f"{int(w):4d}" for w in w1_int8[i]])
            f.write(f"  {{{row}}},\n")
        f.write("};\n\n")

        f.write("static const float B1[64] = {\n  ")
        f.write(", ".join([f"{x:.6f}f" for x in b1]))
        f.write("\n};\n\n")

        f.write("static const int8_t W2_INT8[64][32] = {\n")
        for j in range(64):
            row = ", ".join([f"{int(w):4d}" for w in w2_int8[j]])
            f.write(f"  {{{row}}},\n")
        f.write("};\n\n")

        f.write("static const float B2[32] = {\n  ")
        f.write(", ".join([f"{x:.6f}f" for x in b2]))
        f.write("\n};\n\n")

        f.write("#endif /* TINYML_WEIGHTS_INT8_H_ */\n")
    print(f"[EXPORTED] {filename} successfully written.")


def main():
    try:
        import tensorflow as tf
        from tensorflow.keras import layers, models
    except ImportError:
        print("[NOTE] TensorFlow is not installed in this environment.")
        print("This script is designed to run in Google Colab or an environment with TensorFlow.")
        print("To run in Colab, upload this script or copy its contents into a Colab cell.")
        return

    print("Building Mel Filterbank (32 bands)...")
    W_fb, center_bins = build_filterbank(N_BANDS, N_BINS, FS)

    print("Synthesizing 5 minutes of training audio...")
    clean, noise, noisy = generate_synthetic_training_data(duration_sec=300)

    print("Extracting STFT features and IRM targets...")
    X, Y, mean, std = extract_dataset(clean, noise, noisy, W_fb)

    print(f"Dataset Shape: Inputs X={X.shape}, Targets Y={Y.shape}")

    model = models.Sequential([
        layers.Input(shape=(96,)),
        layers.Dense(64, activation='relu'),
        layers.Dense(32, activation='sigmoid')
    ])
    model.compile(optimizer='adam', loss='mse', metrics=['mae'])
    model.summary()

    split = int(0.85 * len(X))
    X_train, X_val = X[:split], X[split:]
    Y_train, Y_val = Y[:split], Y[split:]

    model.fit(X_train, Y_train, validation_data=(X_val, Y_val), epochs=15, batch_size=64, verbose=1)

    export_c_header_weights(model, mean, std, filename="tinyml_weights_int8.h")


if __name__ == "__main__":
    main()

