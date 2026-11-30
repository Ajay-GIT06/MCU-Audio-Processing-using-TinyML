# TinyML Pipelined (Interrupt-Driven 2-Credit UART Edition · ES-0201)

This folder contains the **interrupt-driven, two-credit pipelined upgrade** of the TinyML speech enhancement firmware (`ES-0201`). While keeping the `96 → 64 → 32` INT8 MLP architecture, it replaces CPU-blocking polling with **SCI0 interrupts**, a **2,048-byte RX ring buffer**, and a **dual-slot TX queue**, enabling overlapping serial transfers that nearly double host-to-board streaming speed (`1.98×` speedup).

---

## 1. Folder Structure

* **[`TinyML_pipelined.md`](TinyML_pipelined.md)** — This standalone project guide.
* **[`model_training/`](model_training)** — NumPy dataset generator (`make_datasets.py`), trainer (`train_release.py`), C exporter (`export_header.py`), Colab notebook (`TRAIN_ON_COLAB.ipynb`), exported header (`tinyml_weights_int8.h`), training metrics (`release_model.json`), and beginner-friendly guide [`TinyML_pipelined_ML_PIPELINE.md`](model_training/TinyML_pipelined_ML_PIPELINE.md).
* **[`firmware_c/`](firmware_c)** — Structured like e² studio (`src/` + `src/02_firmware_core/` + modified interrupt vector table inside `ra_gen/`).
* **[`pc_tools/`](pc_tools)** — Pipelined host driver, capture analyzer, benchmark builder, native C verification suite, and simulator C stub (`uart_sim.c`).
* **[`results/`](results)** — Contains both `simulation/` (native GCC simulator runs across Window 1 & Window 2) and `board/` (physical RA6E2 captures across Window 1 & Window 2 + [`TinyML_pipelined_BOARD_RESULTS.md`](results/board/TinyML_pipelined_BOARD_RESULTS.md)).

---

## 2. How Hardware Pipelining & Interrupt Vectors Work

In the legacy polling system, the PC sent one packet and waited ~102 ms before sending the next. Since UART RX (`P410`) and TX (`P411`) travel on separate physical wires at 115,200 baud, full-duplex hardware allows the PC to send Packet `B` *at the exact same time* the MCU is running neural inference on Packet `A` or transmitting Reply `A` back.

To achieve overlap without losing bytes while the CPU runs 4.1 ms DSP math:
* **`ra_gen/vector_data.c` & `vector_data.h`:** Assigns ICU/NVIC slots `0`, `1`, and `2` to `ELC_EVENT_SCI0_RXI` (`pipeline_rx_isr`, prio 3), `ELC_EVENT_SCI0_TXI` (`pipeline_tx_isr`, prio 4), and `ELC_EVENT_SCI0_ERI` (`pipeline_error_isr`, prio 2).
* **RX Ring Buffer (2,048 bytes):** `pipeline_rx_isr` preempts DSP computation in microseconds to empty `R_SCI0->RDR`, fitting up to two full 530-byte packets while foreground DSP executes.
* **Dual TX Slots + Two-Slot Replay Cache:** While `pipeline_tx_isr` drains Reply `A`, foreground code computes and caches Reply `B` in the secondary slot.
* **Idle-Line Startup Guard:** Releases `P100/P101` warm-start alternates if mapped to SCI0, waits for RX (`P410`) continuous idle-high before arming `RIE`, and latches session faults on overrun/framing errors after first byte.

---

## 3. How Data Is Formatted & Sent Over UART

The PC and MCU exchange 16 kHz mono signed 16-bit PCM (`int16_t`) in **256-sample (`512-byte`) hops** at **115,200 baud (8N1)** (`46.0 ms` per frame on one wire).

### Binary Header (`16 bytes`, little-endian) + Payload + CRC (`2 bytes`)
* **Header:** `magic = 0xAA55`, `version = 1`, `cmd`, `mode = 3` (TinyML enforced), `status`, `seq` (mod 65536), `sample_count`, `payload_bytes`, and `32-bit timing_word` (`cycles` on PROCESS/FLUSH replies; core Hz `200,000,000` on INFO).
* **Handshake & Commands:**
  * `CMD_RESET (2)`: Clears OLA/context buffers and 2-slot replay cache.
  * `CMD_RELEASE_INFO (5)`: Verifies firmware ID `ES-0201` (`0x4553, 0x0201`) and `200 MHz` core clock.
  * `CMD_PROCESS (3)`: Processes 256 noisy samples and returns 256 cleaned samples + DWT cycles.
  * `CMD_FLUSH (4)`: Sends 256 zero samples at stream end (two final flush hops) to drain overlap-add delay.
* **Two-Credit Sliding Window:** With `--window 2`, the PC immediately transmits Packet 0 and Packet 1 back-to-back without waiting, releasing new window credits strictly in contiguous sequence order (`seq`).

---

## 4. Python Tools & Required Libraries (`pc_tools/`)

No `requirements.txt` file is needed. Install Python 3.8+ with these third-party packages:
* **`pyserial`**: Full-duplex COM port access (`write` without draining TX buffer during simultaneous RX).
* **`numpy`**: PCM buffer handling, signal energy scoring, and FFT/Welch PSD calculations.
* **`matplotlib`**: Generates spectral PSD & output/input gain ratio plots (`spectra.png`).
* **`gcc` (optional, on PATH)**: Required only for PC simulation (`--simulate`) or ARM compile checks.

### What Each File in `pc_tools/` Does

| File | Purpose |
| :--- | :--- |
| **[`run.py`](pc_tools/run.py)** | Runs a single capture (`--window 1` or `--window 2`) either against hardware (`--port COM3`/`COM10`) or PC simulator (`--simulate`), pads/flushes tail hops, aligns WAV output by 256 samples, saves telemetry (`timing.json`, `packets.csv`), and runs spectral analysis. |
| **[`window.py`](pc_tools/window.py)** | Implements the two-credit Stop-and-Wait / Sliding-Window packetizer (`handshake`, `stream`), CRC-16/CCITT checks, `ES-0201` firmware validation, and up to 3 ordered boundary retries on timeout. |
| **[`analyze_capture.py`](pc_tools/analyze_capture.py)** | Validates capture SHA-256 checksums, computes SNR over the scored speech interval, logs RMS/peak levels (`levels.json`), and saves 2-panel PSD plots (`spectra.png`). |
| **[`prepare_benchmark.py`](pc_tools/prepare_benchmark.py)** | Rebuilds the deterministic synthetic Hello noisy/clean benchmark WAVs (`noisy.wav`, `clean.wav`, stems). |
| **[`compare.py`](pc_tools/compare.py)** | Executes Window 1 followed immediately by Window 2 on the same input, checks bit-exact raw PCM identity (`raw_outputs_identical`), and writes `comparison.json` with speedup ratios. |
| **[`check_replay.py`](pc_tools/check_replay.py)** | Software unit test verifying that dropped replies, corrupted CRCs, sequence gaps, and conflicting sequence reuse trigger the exact protocol caches/faults expected. |
| **[`check_arm.py`](pc_tools/check_arm.py)** | Cross-compile sanity test building the C sources with `arm-none-eabi-gcc` in a temporary directory. |
| **[`uart_sim.c`](pc_tools/uart_sim.c)** | Minimal desktop pipe wrapper linking `firmware_c/src/02_firmware_core/*.c` for PC `--simulate` runs. |

---

## 5. Building & Running in Renesas e² studio

1. Create an e² studio minimal Bare-Metal C project for `R7FA6E2BB3CFM` (`200 MHz` ICLK, `100 MHz` PCLKA, `50 MHz` PCLKB, stack `0x4000`, `-O2`, hard-float FPU `FPv5-SP-D16`, `-lm`).
2. Copy [`firmware_c/src/`](firmware_c/src) into `src/`.
3. **Important Vector Step:** Overwrite the generated `ra_gen/vector_data.c` and `vector_data.h` with [`firmware_c/ra_gen/vector_data.c`](firmware_c/ra_gen/vector_data.c) and [`vector_data.h`](firmware_c/ra_gen/vector_data.h) so the 3 SCI0 IRQ vectors stay registered.
4. Flash via J-Link and run `compare.py --port COM10` (or `COM3`).

