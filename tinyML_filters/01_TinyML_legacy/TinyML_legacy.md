# TinyML Legacy (Standalone Bare-Metal Polling Edition)

This folder is a completely self-contained version of the **baseline TinyML Speech Enhancement filter** implemented on the Renesas RA6E2 microcontroller. It uses **interrupt-free UART polling** over SCI0 (`P410` / `P411`) with a Stop-and-Wait binary protocol, and also preserves the **classical 129-tap FIR** and **Cascaded (FIR + TinyML)** PC simulation comparisons inside `results/simulation/`.

---

## 1. Folder Structure

* **[`TinyML_legacy.md`](TinyML_legacy.md)** — This standalone project guide.
* **[`model_training/`](model_training)** — Training script (`train_tinyml_model.py`), generated weights header (`tinyml_weights_int8.h`), and [`TinyML_legacy_ML_PIPELINE.md`](model_training/TinyML_legacy_ML_PIPELINE.md) explaining the ML architecture and equations for beginners.
* **[`firmware_c/`](firmware_c)** — Structured like an e² studio workspace (`src/` + `src/02_firmware_core/` + empty `ra_gen/vector_data.c`).
* **[`pc_tools/`](pc_tools)** — Host Python scripts and the native GCC UART simulator harness (`uart_mcu_sim.c`).
* **[`results/`](results)** — Separated into `simulation/` (PC C simulation captures for TinyML, FIR, and Cascaded) and `board/` (verified silicon captures + [`TinyML_legacy_BOARD_RESULTS.md`](results/board/TinyML_legacy_BOARD_RESULTS.md)).

---

## 2. Why Bare-Metal Register Polling Was Chosen Initially

Rather than relying on vendor HAL drivers or RTOS threads, the firmware directly accesses Renesas RA6E2 registers (`R_MSTP`, `R_PMISC`, `R_PFS`, `R_SCI0`) for three practical reasons:
1. **Low Memory Usage:** The RA6E2 has only 40 KB of SRAM. Bypassing HAL buffers leaves ample free RAM for FFT/overlap-add work arrays.
2. **Eliminating Interrupt Vector Traps:** Misconfigured vendor interrupt tables cause the CPU to trap inside `Default_Handler`. Polling hardware status flags (`R_SCI0->SSR & SCI_SSR_RDRF` and `SCI_SSR_TDRE`) directly guarantees reliable single-byte reception and transmission with an empty `vector_data.c`.
3. **Exact Hardware Timing:** Direct access to the ARM Cortex-M33 Data Watchpoint and Trace counter (`DWT->CYCCNT`) measures DSP execution per hop to 5-nanosecond resolution (@ 200 MHz).

---

## 3. How Data Is Formatted & Sent Over UART

The PC and microcontroller exchange audio using a **Stop-and-Wait binary packet protocol** at **115,200 baud (8N1)** over USB-UART (`COM10` / J-Link VCOM wired to SCI0 `P410` RXD0 and `P411` TXD0):

### Audio Payload Format
* **Sample Rate:** `16,000 Hz` (Mono)
* **Sample Format:** Signed 16-bit little-endian linear PCM (`int16_t`, range `[-32768, +32767]`)
* **Hop / Chunk Size:** `256 samples` per packet (`512 bytes` of PCM audio = `16.0 ms` real-time duration)

### Binary Wire Packet Layout (`530 bytes` total for audio packets)
| Byte Offset | Size | Field | Description |
| :--- | :---: | :--- | :--- |
| `0..1` | 2 B | `magic` | Little-endian sync word `0xAA55` (`0x55`, `0xAA` on wire) |
| `2` | 1 B | `version` | Protocol version `1` |
| `3` | 1 B | `cmd` | `0x01` PING, `0x02` SET_MODE/RESET, `0x03` AUDIO_CHUNK (reply sets bit `0x80`) |
| `4` | 1 B | `mode` | `0` Bypass, `1` FIR, `3` TinyML, `4` Cascaded FIR + TinyML |
| `5` | 1 B | `status` | `0x00` OK, `0x01` CRC Error, `0x02` Length Error |
| `6..7` | 2 B | `seq` | Sequence number for duplicate retry detection |
| `8..9` | 2 B | `sample_count` | Number of PCM samples (`256` for audio) |
| `10..11` | 2 B | `payload_bytes` | Payload size in bytes (`512` for audio) |
| `12..15` | 4 B | `cycles` | Returned `DWT->CYCCNT` execution delta measured on MCU |
| `16..527` | 512 B | `pcm_payload` | 256 signed 16-bit audio samples |
| `528..529` | 2 B | `crc16` | **CRC-16/CCITT-FALSE** checksum over header + payload (`poly=0x1021`, `init=0xFFFF`) |

**Protocol Flow:** For each chunk, the PC sends one request packet and waits for the matching reply packet (`Stop-and-Wait`, up to 3 retries on timeout). The MCU maintains a 1-slot replay cache so a retried sequence returns the saved reply without advancing stateful audio history twice.

---

## 4. Python Tools & Required Libraries (`pc_tools/`)

No separate `requirements.txt` is needed. All host utilities use Python 3.8+ with four third-party packages:
* **`pyserial`** (`serial`): Opens COM port (`COM10`) and sends/receives raw binary frames.
* **`numpy`**: Slices WAV waveforms into PCM16 chunks, computes FFT spectra, and performs signal statistics.
* **`scipy`**: Provides Welch PSD calculations and reference FIR filter design.
* **`matplotlib`**: Plots 4-panel frequency PSDs and time-frequency spectrograms.

*(Standard built-in Python modules used: `wave`, `struct`, `csv`, `time`, `argparse`, `os`, `sys`, `subprocess`.)*

### What Each File in `pc_tools/` Does

| File | Purpose |
| :--- | :--- |
| **[`stream_uart.py`](pc_tools/stream_uart.py)** | Main UART audio streamer. Chunks `.wav` / `.pcm` inputs into 256-sample packets, runs protocol fault self-tests, sends chunks over COM port (`--port COM10`) or to the native simulator (`--sim`), stitches clean replies back into `.wav`, and logs MCU cycles & RTT to CSV. |
| **[`generate_audio_and_filter.py`](pc_tools/generate_audio_and_filter.py)** | Generates the 3.0-second synthetic speech + fan/keyboard/6 kHz whine dataset (`speech_noisy.wav`, `speech_clean.wav`, `two_tone_noisy.wav`), computes quantized Q1.15 FIR coefficients, and produces Python FIR reference outputs. |
| **[`verify_spectral_results.py`](pc_tools/verify_spectral_results.py)** | Computes PSD curves and renders comparative plots (`tinyml_uart_spectral_verification.png`, `speech_comparison.png`) checking 6 kHz attenuation, voice formant preservation, and pause suppression. |
| **[`play_and_compare.py`](pc_tools/play_and_compare.py)** | Plays back raw noisy input vs. filtered/TinyML output through PC speakers for subjective listening checks. |
| **[`uart_mcu_sim.c`](pc_tools/uart_mcu_sim.c)** | Minimal desktop C harness linking `firmware_c/src/02_firmware_core/*.c` over binary `stdin`/`stdout` pipes so `stream_uart.py --sim` executes the exact C DSP code on PC. |

---

## 5. Building & Running in Renesas e² studio

1. Create a **Bare-Metal Minimal C Project** in e² studio targeting `R7FA6E2BB3CFM` (`BGK-RA6E2`, FSP No RTOS, 200 MHz ICLK / 50 MHz PCLKB).
2. Copy everything from [`firmware_c/src/`](firmware_c/src) into your e² studio project's `src/` directory, and keep [`firmware_c/ra_gen/vector_data.c`](firmware_c/ra_gen/vector_data.c) empty (polling uses 0 NVIC interrupts).
3. Add `src` and `src/02_firmware_core` to the compiler include paths, add `-lm` (`m` math library), and flash via J-Link SWD.
4. Close any serial terminal holding `COM10` and stream audio from `pc_tools/`:
   ```powershell
   python stream_uart.py --port COM10 --mode tinyml
   ```

