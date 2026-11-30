# Board Results & Inference — Option B: Causal 24-Unit GRU (ES-0302)

This document analyzes the **verified physical RA6E2 hardware captures** in [`results/board/`](.) (`window_1_single_request/` and `window_2_pipelined/`) for **Option B (`ES-0302`)**, benchmarked on the **exact same 2-second LibriSpeech + FSD50K held-out board mixture (`2.39 dB` input SNR, identical PCM hashes)** as Option A for an exact apples-to-apples comparison.

---

## 1. Files Inside Each Window Capture

Both [`window_1_single_request/`](window_1_single_request) and [`window_2_pipelined/`](window_2_pipelined) include:
* **Audio:** `input.wav` (`heldout_noisy.wav`), `reference.wav` (`heldout_clean.wav`), `output.wav` (`256`-sample aligned board output), `reply.pcm` (`32,512` raw samples)
* **Plots:** `spectra.png` (Welch PSD + empirical gain ratio), `spectrogram.png` (shared-dBFS time-frequency visualization)
* **Telemetry & Scores:** `timing.json`, `packets.csv`, `capture.json`, `levels.json`, `speech_snr_db.json`, and `comparison.json` (in `window_2_pipelined/`)

---

## 2. Measured Hardware Timing & Audio Quality vs. Option A MLP

### A. Real-Time MCU Compute & Serial Speed (`timing.json`, `comparison.json`)
| Metric | Option B GRU (`W1`) | Option B GRU (`W2`) | Comparison vs. Option A MLP (`W2`) |
| :--- | :---: | :---: | :--- |
| **Stream Elapsed (`2.000 s` audio)** | `12.732 s` | **`6.467 s` (`1.969×`)** | Same 115,200-baud wire cap |
| **Packet Retries (`127` frames)** | **`0 retries`** | **`0 retries`** | 100% integrity |
| **W1 vs. W2 Raw Output Parity** | — | **Bit-exact (`32,512 / 32,512`)** | Identical across windows |
| **Mean DWT Cycles per Hop** | `664,935` cycles | **`669,667` cycles** | **Saved `~157,145` cycles/hop** |
| **Mean MCU DSP Time per Hop** | `3.325 ms` | **`3.348 ms`** | **19.0% faster** (`4.134 → 3.348 ms`) |
| **Worst Observed Hop (`max`)** | `3.327 ms` | **`3.351 ms`** | **`12.649 ms` free headroom** |
| **Mean Compute Budget Used** | `20.78%` | **`20.93%` (`0` misses)** | **4.91% lower MCU utilization** |

### B. Audio Enhancement Quality on the Board (`speech_snr_db.json` & Frequency-Band Breakdown)
* **Overall Mixture SNR (`0 – 32,000` samples):** Improved from **`2.3918 dB` $\to$ `7.1004 dB`** (**`+4.7086 dB` improvement**, removing **`66.18%`** of total error energy — beating Option A's `+3.31 dB` / `53.31%`!).
* **Speech Energy Preservation (`levels.json`):** `output rms_fs = 0.0321` vs. clean target `0.0388` (noticeably warmer, fuller voice preservation than Option A's `0.0253`), `0` clipped samples.
* **Per-Frequency Band Error Reduction (`window_2_pipelined` WAVs vs. Option A):**
  * `0 – 300 Hz`: **`+3.07 dB`** *(vs. Option A `+2.44 dB`)*
  * `300 – 1,000 Hz`: **`+1.67 dB`** *(vs. Option A **`-0.67 dB`** — fixed low-mid speech distortion!)*
  * `1,000 – 1,700 Hz`: **`+6.37 dB`** *(matches Option A `+6.36 dB`)*
  * `1,700 – 3,000 Hz`: **`+4.39 dB`** *(vs. Option A `+4.00 dB`)*
  * `3,000 – 5,000 Hz`: **`+9.68 dB`** *(vs. Option A `+10.41 dB`)*
  * `5,000 – 8,000 Hz`: **`+14.05 dB`** *(vs. Option A `+12.92 dB`)*

---

## 3. Inference & Deployment Verdict

1. **Faster Compute AND Higher Audio Quality Simultaneously:**
   Normally in ML there is a painful trade-off between accuracy and speed. Because a 24-unit GRU only requires **`4,800` matrix MACs/hop** (`41.4%` fewer than Option A's `8,192` MACs), Option B actually cuts total DSP execution time by **`19.0%` (`4.134 ms → 3.348 ms`)** while improving board SNR by an extra **`+1.40 dB`**.
2. **Recurrent Memory Solves Low-Mid Speech Formant Preservation (`300–1,000 Hz`):**
   Look at the `300–1,000 Hz` frequency band containing core vocal fundamentals: Option A lost `-0.67 dB` here because its `64 ms` MLP window confused sustained hum with voice formants, whereas Option B's persistent `24`-unit recurrent state tracks slow noise envelopes continuously and turns the band positive (**`+1.67 dB`** error reduction).
3. **Strongest Real-Time Edge Deployment Choice:**
   Leaving **`12.649 ms` (`79.1%` free budget)** on every `16.0 ms` hop, removing **`66.18%`** of mixed real-world noise energy across *all* frequency bands (`+1.67 dB` to `+14.05 dB`), and requiring only `5,772` constant bytes (`96` bytes state RAM), **Option B (Causal GRU `ES-0302`)** is the best overall architecture in this project for microcontroller deployment.

