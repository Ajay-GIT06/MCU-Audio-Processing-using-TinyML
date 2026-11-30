# Board Results & Inference — TinyML Pipelined (ES-0201)

This document summarizes the **physical RA6E2 hardware captures** stored in [`results/board/`](.) (`run_1_*` and `run_2_*`, each testing both Window 1 and Window 2) for the **Interrupt-Driven 2-Credit Pipelined MLP (`ES-0201`)** benchmarked on `noisy.wav` (`25,285 samples` = `1.5803 s` @ `16 kHz`).

---

## 1. Captured Runs in This Folder

Each run subfolder holds `input.wav`, `reference.wav` (PC-only clean audio), `output.wav` (1-hop aligned clean output), `reply.pcm` (`25,856` raw samples including flush tail), `spectra.png`, `packets.csv`, `timing.json`, `capture.json`, `levels.json`, `speech_snr_db.json`, and `comparison.json` (on W2 captures):
* **Replicate Run 1:** [`run_1_window_1_single_request/`](run_1_window_1_single_request) & [`run_1_window_2_pipelined/`](run_1_window_2_pipelined)
* **Replicate Run 2:** [`run_2_window_1_single_request/`](run_2_window_1_single_request) & [`run_2_window_2_pipelined/`](run_2_window_2_pipelined)

---

## 2. Measured Hardware Timing, Pipelining & Audio Metrics

| Metric | Window 1 (1 Outstanding Request) | Window 2 (2 Overlapping Requests) |
| :--- | :---: | :---: |
| **Total Elapsed Stream Time (Run 1 / Run 2)** | `10.210 s` / `10.205 s` | **`5.160 s` / `5.156 s`** |
| **Pipeline Transfer Speedup (`W1 / W2`)** | Baseline (`1.00×`) | **`1.979×` faster** (`~4,904 samples/s` vs `2,478`) |
| **Packet Retries Across All `101` Frames (`99` audio + `2` flush)** | **`0 retries`** | **`0 retries`** |
| **Bit-Exact PCM Parity (`W1` vs. `W2` Raw Output)** | — | **Identical (`25,856 / 25,856` samples)** (`c24496a6...`) |
| **Mean DWT Cycles per Audio Hop** | `816,462` cycles (`4.0823 ms`) | `822,369` / `822,404` cycles (`4.1118` / `4.1120 ms`) |
| **Worst Observed Hop DSP Time (`max`)** | `4.0898 ms` | `4.1196 ms` (`11.88 ms` headroom under `16 ms`) |
| **Mean CPU Compute Budget** | `25.51%` (`0` hops > `16 ms`) | `25.70%` (`0` hops > `16 ms`) |
| **Hello Spoken-Interval SNR (`speech_snr_db.json`)** | `10.00 dB → 9.96 dB` (`-0.045 dB`) | `10.00 dB → 9.96 dB` (`-0.045 dB`) |

---

## 3. Inference & Key Engineering Takeaways

1. **Interrupt Pipelining Nearly Halves Total Transfer Time (`1.98×` Speedup):**
   Allowing `2` outstanding packets over full-duplex SCI0 RX (`P410`) and TX (`P411`) cuts total streaming duration for the clip from **`10.205 s` down to `5.156 s`** cleanly with **zero dropped packets or retries**.
2. **Negligible Interrupt Preemption Cost (~30 µs / hop):**
   During `W2`, while foreground CPU runs neural DSP, `pipeline_rx_isr` and `pipeline_tx_isr` interrupt briefly to load/drain serial bytes. Mean DSP time only rises from **`4.082 ms` to `4.112 ms`** (`+0.030 ms` or ~0.7% overhead), maintaining `11.88 ms` free margin before every 16 ms deadline and proving `raw_outputs_identical = true` between W1 and W2.
3. **Transport Limits Are Independent of Real-Time DSP Feasibility:**
   At 115,200 baud, a single 530-byte UART frame needs ~46 ms of wire time, capping continuous serial streaming at ~`4,900 samples/s`. However, the `DWT->CYCCNT` measurement (`4.11 ms` per `16 ms` audio hop) proves the RA6E2 core easily meets live 16 kHz processing deadlines when attached directly to an I2S/ADC audio codec.
4. **Why Training Needed Realism Beyond Synthetic Vowels (Driving Options A & B):**
   Although the pipelined transport achieved its goal flawlessly, Hello's output SNR stayed roughly flat (`10.00 dB → 9.96 dB`) because this NumPy release model trained only on procedural harmonic vowels rather than realistic speech consonants and recorded noise bursts. Updating the training data (without needing new UART hardware) is precisely what **Option A** and **Option B** tackle next.

