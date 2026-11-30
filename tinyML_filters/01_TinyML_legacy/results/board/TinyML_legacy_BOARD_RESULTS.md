# Board Results & Inference — TinyML Legacy (RA6E2 Polling Run)

This document summarizes what the physical hardware measurements in [`results/board/`](.) tell us about the **Standalone Polling TinyML MLP** running on the Renesas RA6E2 microcontroller (`R7FA6E2BB3CFM` @ 200 MHz, Stop-and-Wait over SCI0 `P410/P411`).

---

## 1. Files in This Folder

* **Input Noisy Audio:** [`speech_noisy.wav`](speech_noisy.wav) / [`speech_noisy.pcm`](speech_noisy.pcm) (`3.000 s`, `48,000 samples` @ `16 kHz` — synthetic speech formants mixed with fan drone, clicks, and a `6 kHz` whine)
* **Clean Reference Audio:** [`speech_clean.wav`](speech_clean.wav) (ground-truth clean signal kept on host PC for scoring & visual plots)
* **Board Processed Output Audio:** [`uart_output_speech_tinyml.wav`](uart_output_speech_tinyml.wav) / [`uart_output_speech_tinyml.pcm`](uart_output_speech_tinyml.pcm)
* **Hardware Telemetry Log:** [`uart_latency_log.csv`](uart_latency_log.csv) (per-chunk DWT hardware cycles, host round-trip time, and retry counter across all `188` packets)
* **Spectral Verification Plot:** [`tinyml_uart_spectral_verification.png`](tinyml_uart_spectral_verification.png)

---

## 2. Measured Hardware Timing & Reliability (`uart_latency_log.csv`)

| Telemetry Metric | Measured Value on RA6E2 Silicon | Budget / Notes |
| :--- | :---: | :--- |
| **Total Audio Chunks Processed** | **`188` packets** | `48,000` samples (`256` samples / hop) |
| **Packet Retries / CRC-16 Errors** | **`0 retries / 0 errors`** | 100% first-attempt delivery via SCI0 polling |
| **Mean DWT Cycles per Hop** | **`817,191` cycles** | P95: `817,270` · Max: `817,314` cycles |
| **Mean MCU DSP Compute Time** | **`4.0860 ms`** | P95: `4.0864 ms` · Max: **`4.0866 ms`** @ `200 MHz` |
| **Real-Time Budget Utilization** | **`25.54%`** | Leaves **`11.913 ms` free headroom** inside each `16.0 ms` hop |
| **Host Round-Trip Time (RTT) per Hop** | **`102.536 ms` mean** | Max `103.312 ms`; Sum of 188 RTTs = **`19.277 s`** |
| **Parity vs. PC C Simulation** | **Bit-exact (`0` differing samples)** | `uart_output_speech_tinyml.pcm` SHA-256 matches `../simulation/tinyml_legacy_sim/uart_output_speech_noisy_tinyml.pcm` (`B06A22F2...`) |

---

## 3. Inference & Key Engineering Takeaways

1. **Real-Time Neural Inference Confirmed on Hardware:**
   With zero hardware floating-point slowdown and zero OS overhead, running the full 512-pt FFT, 32-band Mel filterbank, `96 → 64 → 32` INT8 MLP forward pass, IFFT, and Overlap-Add finishes consistently in **`4.086 ms`** (varying by less than 1 microsecond across all 188 hops!). Even worst-case execution stays `4×` faster than the `16.0 ms` real-time deadline.
2. **Exact Hardware-to-Simulation Equivalence:**
   All `48,000` output samples returned by the RA6E2 over COM10 match the native x86 GCC simulation byte-for-byte, proving that the microcontroller UART polling loop (`R_SCI0->SSR`) and SRAM math buffers do not corrupt or drop any audio data.
3. **Why Serial Latency Bottlenecked Throughput (Driving Version 2: `02_TinyML_pipelined`):**
   Notice that while the MCU finished computing a chunk in **`4.09 ms`**, each packet round-trip took **`102.5 ms`** (`19.28 s` total for a `3.0 s` clip) because Stop-and-Wait only lets one packet sit on the 115,200-baud wire at a time. Overlapping RX and TX with interrupts solves this serial bottleneck in [`02_TinyML_pipelined`](../../../02_TinyML_pipelined).
4. **Why Synthetic Training Had Limits on Real Speech (`../simulation/` Comparison):**
   Look inside [`../simulation/simulator_mode_comparison.csv`](../simulation/simulator_mode_comparison.csv) on the separate synthetic Hello clip: the legacy synthetic-trained MLP scored `-0.05 dB` $\Delta\text{SNR}$ on Hello while FIR scored `+3.19 dB` (only because Hello had an out-of-band `6 kHz` whine inside FIR's stopband). Realizing that synthetic harmonic training does not generalize cleanly to arbitrary speech and clicks drove the improvements in **Option A** and **Option B**.

