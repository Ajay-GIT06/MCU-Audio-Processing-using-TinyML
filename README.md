# Real-Time MCU Audio Processing & TinyML Speech Enhancement on Renesas RA6E2

**Authors:** Krishnamrut Ajay Eyunni [2024A3PS0400G] & Aryan Varma [2024A3PS0380G] (Embedded System Design — ESD Course)  
**Target Hardware:** Renesas RA6E2 (ARM Cortex-M33 @ 200 MHz, 40 KB SRAM, 256 KB Flash) on the QuickConnect Beginners Kit V2.0 (`BGK-RA6E2`)

---

## 1. High-Level Overview of How the Project Works

This project implements and benchmarks **real-time speech noise suppression directly on a low-power microcontroller** without operating systems or heavy vendor abstraction layers.

```text
[Noisy Input Audio]
        │  (Divided into 16 ms frames: 256 samples at 16 kHz)
        ▼
[Host-to-Board Serial Stream] ──► USB-UART Link (SCI0 on RA6E2)
        │
        ▼
[On-Chip Microcontroller Processing Engine]
  1. Buffers overlapping 32 ms audio frames (512 samples)
  2. Converts audio from time domain into frequency spectrum (512-pt Real FFT)
  3. Measures log-energy across 32 auditory (Mel) frequency bands
  4. Runs an INT8-quantized Neural Network (MLP or GRU) to predict 32 clean volume gains [0.0 to 1.0]
  5. Multiplies noisy frequency bins by predicted gains while conserving vocal phase
  6. Converts back to clean audio (Inverse FFT + Overlap-Add) and counts clock cycles in hardware
        │
        ▼
[Board-to-Host Serial Stream] ──► Reconstructed Clean Audio + Real-Time Latency Telemetry
```

Every incoming audio block must finish processing inside its real-time arrival interval so audio never stalls or stutters. This repository tracks two complementary processing paradigms implemented on the Renesas RA6E2 microcontroller:

1. **Classical Fixed-Point FIR Filtering ([`FIR_Filter/`](FIR_Filter)):**
   * A time-invariant **129-tap Q1.15 Hamming-windowed Low-Pass FIR filter** running on **`48 kHz` stereo audio** (`4,500 Hz` cutoff), operating via direct discrete-time convolution over a circular buffer with an upgraded high-speed UART stream for low turnaround latency.
2. **Bare-Metal TinyML Neural Speech Enhancement ([`tinyML_filters/`](tinyML_filters)):**
   * Four progressively improved bare-metal C versions operating on **`16 kHz` mono audio** in `16 ms` hops (`3.3 ms` to `4.1 ms` compute per hop, ~`21%–26%` CPU load). By quantizing neural weights into compact 8-bit integers and polling or interrupt-pipelining registers directly, each hop predicts `32` dynamic frequency-band volume gains instead of relying on a rigid cutoff.

---

## 2. Why Classical FIR and Cascaded Filters Are Not Used for Speech Noise Suppression

Before committing to pure TinyML neural masking, we evaluated both a **129-tap Classical Finite Impulse Response (FIR) low-pass filter** and a **Cascaded FIR + TinyML pipeline** in simulations (preserved inside `tinyML_filters/01_TinyML_legacy/results/simulation/`). Both approaches were disqualified for realistic speech noise reduction for four fundamental reasons:

### 2.1 Inability to Separate Overlapping In-Band Noise (LTI Limitation)
A classical FIR filter is **Linear and Time-Invariant (LTI)**. Its transfer response $H(e^{j\omega})$ multiplies every frequency $\omega$ by a fixed gain forever—it cannot tell voice apart from background noise inside the same frequency band. At any shared frequency:
$$\frac{|H(e^{j\omega}) \cdot S(\omega)|^2}{|H(e^{j\omega}) \cdot V(\omega)|^2} = \frac{|S(\omega)|^2}{|V(\omega)|^2}$$
Notice how $H(e^{j\omega})$ cancels completely. **If fan hum, keyboard chatter, room rumble, or outdoor noise lies inside the 0 Hz – 4,000 Hz speech band**, an FIR filter passes all of that noise untouched. Lowering the cutoff into the speech band would attenuate both the noise and the speaker's voice together.

### 2.2 Speech Formant Conservation vs. Unconditional Attenuation
Intelligible human speech depends on preserving **vocal formants** (typically clustered from ~300 Hz to 3,400 Hz) as well as crisp high-frequency consonant and fricative overtones (`s`, `f`, `sh`, `t`) extending past 4 kHz:
* An **FIR filter** imposes a rigid fixed cutoff (4 kHz), blindly attenuating upper consonant energy even during clean speech, smearing short impulses with fixed group delay (4 ms for 129 taps at 16 kHz), and leaving noise wide open during speech pauses.
* **TinyML Spectral Masking** acts dynamically frame-by-frame: when speech formants are active in a frequency band, the network predicts gains near **1.0** to preserve vocal structure cleanly (**formant conservation**); during silent pauses or between harmonic peaks where noise dominates, it lowers gains toward **0.0** without sacrificing adjacent speech energy.

### 2.3 Why FIR & Cascaded Looked Good Only on Synthetic Whine Benchmarks
In early synthetic benchmarks containing a narrow out-of-band **6 kHz tonal whine** above the 4 kHz low-pass cutoff, the FIR simulation improved Signal-to-Noise Ratio (+3.19 dB on the synthetic Hello test, and +4.01 dB cascaded). Those improvements occur solely because the artificial noise source sat cleanly above 4 kHz in the FIR stopband—a condition that rarely holds in real-world acoustic environments where broadband and in-band noise dominate.

### 2.4 Why Cascaded (FIR $\to$ TinyML) Fails in Practice
Running a fixed FIR low-pass filter ahead of TinyML actively hurts broadband speech quality:
1. **Permanent Information Loss:** Any frequency energy attenuated by the FIR stage above 4 kHz is destroyed before reaching the neural network. Because the neural network predicts multiplicative masks constrained to `[0.0, 1.0]`, it can never boost or reconstruct lost upper speech articulation.
2. **Extra Latency & Compute Overhead:** The cascaded chain adds a 64-sample (4 ms) filter delay and extra multiply-accumulate passes on every hop while still offering zero in-band noise reduction.
3. **Redundant High-Frequency Suppression:** When trained on realistic speech and recorded background noise (`Option A` and `Option B`), standalone TinyML achieves **12.9 dB to 14.0 dB error reduction in the 5 kHz – 8 kHz upper band** automatically while simultaneously cleaning in-band noise (`0 Hz – 4 kHz`)—making any separate FIR front-end counterproductive.

---

## 3. Repository Organization & Filter Progression

The repository contains [`FIR_Filter/`](FIR_Filter) (the classical 48 kHz stereo Q1.15 low-pass FIR architecture) alongside [`tinyML_filters/`](tinyML_filters), which houses **four self-contained neural speech enhancement implementations**:

```text
MCU Audio Processing _ Github/
├── README.md                              # High-level project working & filter comparison (this file)
├── FIR_Filter/                            # Standalone 129-tap Q1.15 Stereo Low-Pass FIR Filter (48 kHz)
└── tinyML_filters/
    ├── 01_TinyML_legacy/                  # Version 1: Bare-metal polling MLP + FIR/Cascaded simulation baselines
    ├── 02_TinyML_pipelined/               # Version 2: Interrupt-driven 2-credit UART pipeline + MLP (ES-0201)
    ├── 03_TinyML_option_A_MLP/            # Version 3: Retrained MLP on real recorded speech & noise (ES-0301)
    └── 04_TinyML_option_B_GRU/            # Version 4: Recurrent 24-unit Causal GRU on real audio (ES-0302)
```

### Summary of Implementations

| Implementation Folder | UART Transport | Architecture | Target Signal / Training Data | Key Result on RA6E2 Silicon |
| :--- | :--- | :--- | :--- | :--- |
| **[`FIR_Filter`](FIR_Filter)** | FSP HAL Interrupts (Optimized High Baud) | 129-Tap Q1.15 Hamming Low-Pass (`4,500 Hz`) | `48 kHz` Stereo Audio (`1.333 ms` group delay) | **75.5 dB attenuation** of out-of-band `6 kHz` whine (`0` retries across 1,185 blocks); passes in-band noise untouched |
| **[`01_TinyML_legacy`](tinyML_filters/01_TinyML_legacy)** | Bare-Metal Polling (Stop-and-Wait) | 2-Layer MLP (`96 → 64 → 32`) | `16 kHz` Mono; Synthetic vowel formants + fan/click/whine | **4.09 ms/hop** (~25.5% CPU load); 0 packet errors across 188 hops (`3.0 s` audio) |
| **[`02_TinyML_pipelined`](tinyML_filters/02_TinyML_pipelined)** | Bare-Metal Interrupt 2-Credit Pipeline | 2-Layer MLP (`96 → 64 → 32`) | `16 kHz` Mono; Procedural vowel mixtures + bursts | **1.98× faster UART turnaround** (`10.20 s → 5.16 s`) with identical PCM output |
| **[`03_TinyML_option_A_MLP`](tinyML_filters/03_TinyML_option_A_MLP)** | Bare-Metal Interrupt 2-Credit Pipeline | 2-Layer MLP (`96 → 64 → 32`) | `16 kHz` Mono; Real LibriSpeech + FSD50K + click-band weighted loss | **+3.31 dB** SNR improvement on held-out board mixture (`53.3%` error removed); **4.13 ms/hop** |
| **[`04_TinyML_option_B_GRU`](tinyML_filters/04_TinyML_option_B_GRU)** | Bare-Metal Interrupt 2-Credit Pipeline | Causal 24-Unit GRU (`32 → 24 GRU → 32`) | `16 kHz` Mono; Same LibriSpeech + FSD50K dataset as Option A | **+4.71 dB** SNR improvement (`66.2%` error removed) & **19.0% faster compute (3.35 ms/hop, 20.9% CPU)** |

Each folder is completely self-contained with its own architecture guide, filter/model design, firmware sources, host scripts, and verified results.
