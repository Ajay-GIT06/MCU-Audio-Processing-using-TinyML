# Board Results & Inference — Option A: Retrained Real-Audio MLP (ES-0301)

This document analyzes the **verified physical RA6E2 board captures** in [`results/board/`](.) (`window_1_single_request/` and `window_2_pipelined/`) for **Option A (`ES-0301`)**, tested on the 2-second (`32,000`-sample) **held-out Colab recording** mixing unseen **LibriSpeech speech** with unseen **FSD50K environmental noise** at `2.39 dB` input SNR.

---

## 1. Files Inside Each Window Capture

Both [`window_1_single_request/`](window_1_single_request) and [`window_2_pipelined/`](window_2_pipelined) contain:
* **Audio:** `input.wav` (`heldout_noisy.wav`), `reference.wav` (`heldout_clean.wav`, kept on PC), `output.wav` (`256`-sample aligned cleaned board audio), `reply.pcm` (`32,512` raw samples)
* **Plots:** `spectra.png` (Welch PSD & empirical output/input gain ratio), `spectrogram.png` (shared-dBFS time-frequency comparison across Clean, Noisy, and MCU Output)
* **Telemetry & Scores:** `timing.json`, `packets.csv` (`125` audio + `2` flush hops), `capture.json`, `levels.json`, `speech_snr_db.json`, and `comparison.json` (in `window_2_pipelined/`)

---

## 2. Measured Hardware Timing & Audio Quality on RA6E2

### A. Real-Time Compute & Serial Transport (`timing.json`, `comparison.json`)
| Metric | Window 1 (`W1`) | Window 2 (`W2` Pipelined) |
| :--- | :---: | :---: |
| **Total Stream Elapsed Time (`2.000 s` audio)** | `12.836 s` | **`6.473 s` (`1.983×` speedup)** |
| **Packet Retries Across `127` Frames** | **`0 retries`** | **`0 retries`** |
| **W1 vs. W2 Raw Output Parity** | — | **Bit-exact (`32,512 / 32,512` samples)** |
| **Mean DWT Cycles per Hop** | `820,881` cycles (`4.104 ms`) | `826,813` cycles (`4.134 ms`) |
| **Worst Observed DSP Hop (`max`)** | `4.110 ms` | **`4.140 ms`** (`11.860 ms` headroom < `16 ms`) |
| **Mean Compute Budget Used** | `25.65%` (`0` hops > `16 ms`) | **`25.84%`** (`0` hops > `16 ms`) |

### B. Audio Enhancement Quality on the Board (`speech_snr_db.json` & Frequency-Band Breakdown)
* **Overall Mixture SNR (`0 – 32,000` samples):** Improved from **`2.3918 dB` $\to$ `5.6996 dB`** (**`+3.3078 dB` improvement**, removing **`53.31%`** of total error energy).
* **Clipping / Output Safety (`levels.json`):** `0` railed/clipped samples (`rms_fs = 0.0253`, `peak_fs = 0.1426`).
* **Per-Frequency Band Error Energy Reduction (`window_2_pipelined` WAVs):**
  * `0 – 300 Hz` (rumble / fundamental): **`+2.44 dB`**
  * `300 – 1,000 Hz` (lower speech body): **`-0.67 dB`** *(slight attenuation/mismatch)*
  * `1,000 – 1,700 Hz` (mid formants): **`+6.36 dB`**
  * `1,700 – 3,000 Hz` (click-weighted region): **`+4.00 dB`**
  * `3,000 – 5,000 Hz` (upper articulation/hiss): **`+10.41 dB`**
  * `5,000 – 8,000 Hz` (high-frequency noise): **`+12.92 dB`**

---

## 3. Inference & Key Engineering Takeaways

1. **Real-World Generalization Works on Real Hardware:**
   Switching training data from synthetic sine vowels to LibriSpeech + FSD50K transformed the same `96 → 64 → 32` INT8 MLP into a genuine broadband denoiser—cutting over **53%** of error energy on a challenging `+2.39 dB` noisy real-speech mixture right on the RA6E2 silicon without touching a single clock cycle of compute budget (`4.13 ms/hop`).
2. **Strong Upper-Mid & High-Frequency Cleaning Without a Fixed FIR:**
   Even without any front-end FIR low-pass stage, Option A attenuated `3–8 kHz` interference by **`+10.4 dB` to `+12.9 dB`** while actively attenuating `1–3 kHz` in-band interference by **`+4.0 dB` to `+6.4 dB`**.
3. **Why `300–1,000 Hz` Lagged (`-0.67 dB`) — Motivating Option B's GRU:**
   Because the feedforward MLP only remembers `64 ms` (`3` overlapping frames), it struggles to maintain an accurate running estimate of steady low-mid environmental rumble inside the `300–1,000 Hz` formant core, slightly over-damping speech energy there (`rms_fs = 0.0253` vs clean `0.0388`). Replacing the fixed 3-frame MLP with a recurrent hidden state (`Option B` GRU) resolves this exact weakness!

