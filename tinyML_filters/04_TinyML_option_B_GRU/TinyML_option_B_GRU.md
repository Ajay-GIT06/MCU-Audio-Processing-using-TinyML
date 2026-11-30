# TinyML Option B: Causal 24-Unit GRU (Interrupt-Pipelined · ES-0302)

Option B replaces the feedforward 3-frame MLP with a **Causal 24-Unit Gated Recurrent Unit (GRU)** while keeping the exact same LibriSpeech + FSD50K training split, weighted spectral loss, spectral front/back end, and **2-credit interrupt-driven UART pipeline** (`ES-0302`). By carrying an internal 24-value hidden memory across hops rather than concatenating 3 large input frames, Option B reduces neural weight memory by **41.4%**, finishes **19.0% faster per hop** on the RA6E2 (`3.35 ms`), and achieves **`+4.71 dB` SNR gain** (`+1.40 dB` higher than Option A) on the held-out board test.

---

## 1. Folder Structure

* **[`TinyML_option_B_GRU.md`](TinyML_option_B_GRU.md)** — This standalone project guide.
* **[`model_training/`](model_training)** — PyTorch Colab notebook (`train_gru.ipynb`), exported INT8 GRU weights header (`gru_weights.h`), Colab test metrics (`gru_weights_metrics.json`), dataset manifest (`sources.json`), and beginner-friendly architecture guide [`TinyML_option_B_ML_PIPELINE.md`](model_training/TinyML_option_B_ML_PIPELINE.md).
* **[`firmware_c/`](firmware_c)** — e² studio `src/` + `src/02_firmware_core/` (featuring the causal GRU forward engine in `tinyml_enhancer.c`, `gru_weights.h`, and `uart_protocol.c` ID `ES-0302`) + modified `ra_gen/vector_data.c/.h`.
* **[`pc_tools/`](pc_tools)** — Board streaming, verification, and plotting tools (`verify.py`, `window.py`).
* **[`results/board/`](results/board)** — Verified RA6E2 board runs on the identical 2-second Colab held-out LibriSpeech+FSD50K mixture (`window_1_single_request/` and `window_2_pipelined/`) plus [`TinyML_option_B_BOARD_RESULTS.md`](results/board/TinyML_option_B_BOARD_RESULTS.md). *(Note: PC simulator captures were not run for Option B, so only `board/` exists inside `results/`).*

---

## 2. How Data Is Formatted & Sent Over UART

Data transport follows the same **interrupt-driven 2-credit UART pipeline** over SCI0 (`P410` RXD0 / `P411` TXD0) at **115,200 baud (8N1)**:

* **Audio Format:** `16,000 Hz`, mono, signed 16-bit little-endian PCM (`int16_t`).
* **Packet Format:** `530 bytes` per full audio packet = `16-byte` little-endian header (`magic=0xAA55`, `version=1`, `cmd`, `mode=3`, `seq`, `sample_count=256`, `payload_bytes=512`, `32-bit timing`) + `512 bytes` PCM + `2-byte` CRC-16/CCITT.
* **Handshake & Streaming:**
  1. `CMD_RESET (2)` clears OLA accumulators, **resets the 24-element GRU hidden state array to zeros**, and clears the replay cache.
  2. `CMD_RELEASE_INFO (5)` confirms firmware release **`ES-0302`** (`0x4553, 0x0302`) and `200,000,000 Hz` clock.
  3. Ordered `CMD_PROCESS (3)` requests stream 256 noisy samples and receive 256 enhanced samples + `DWT->CYCCNT` cycles.
  4. Two final `CMD_FLUSH (4)` zero-sample packets drain the overlap-add tail.
* **Window 1 vs. Window 2 Verification:** `verify.py` validates both single-request (`W1`) and pipelined (`W2`) streaming and enforces exact byte-for-byte parity between the returned PCM streams.

---

## 3. Python Tools & Required Libraries (`pc_tools/`)

No `requirements.txt` is needed. Required packages:
* **On Host PC (for board verification & plots):** Python 3.8+ with **`pyserial`**, **`numpy`**, and **`matplotlib`**.
* **In Google Colab (only if retraining `model_training/train_gru.ipynb`):** **`torch`**, **`numpy`**, **`scipy`**, **`soundfile`**, and **`matplotlib`**.

### What Each File in `pc_tools/` Does

| File | Purpose |
| :--- | :--- |
| **[`verify.py`](pc_tools/verify.py)** | Connects over COM port (default `COM3`, or `--port COM10`), runs Window 1 and Window 2 back-to-back, confirms bit-exact parity across both windows, aligns output by 256 samples, evaluates SNR against clean reference, logs `timing.json` & `packets.csv`, and generates Welch PSD (`spectra.png`) and spectrogram (`spectrogram.png`) plots. |
| **[`window.py`](pc_tools/window.py)** | Packs 256-sample PCM payloads with CRC-16/CCITT, validates firmware ID `ES-0302`, manages 1- or 2-credit pipelined window scheduling, and handles up to 3 bounded retries. |

---

## 4. Building & Running in Renesas e² studio

1. Create an e² studio minimal Bare-Metal C project for `R7FA6E2BB3CFM` (`BGK-RA6E2`, `200 MHz` ICLK / `100 MHz` PCLKA, stack `0x4000`, `-O2`, hard-float FPU, `-lm`), ensuring `P410` (RXD0) and `P411` (TXD0) handle SCI0 exclusively.
2. Copy [`firmware_c/src/`](firmware_c/src) into `src/` (contains `ra6e2_baremetal_main.c`, `hal_entry.c`, `hal_warmstart.c`, and `02_firmware_core/` with the GRU engine and [`gru_weights.h`](firmware_c/src/02_firmware_core/gru_weights.h)).
3. Copy [`firmware_c/ra_gen/vector_data.c`](firmware_c/ra_gen/vector_data.c) and [`vector_data.h`](firmware_c/ra_gen/vector_data.h) into `ra_gen/` so ICU slots `0/1/2` route `SCI0_RXI`, `SCI0_TXI`, and `SCI0_ERI` (`VECTOR_DATA_IRQ_COUNT = 3`).
4. Build, flash, resume (`F8`), and verify on hardware from `04_TinyML_option_B_GRU/`:
   ```powershell
   python pc_tools/verify.py --port COM10 --input results/board/window_2_pipelined/input.wav --reference results/board/window_2_pipelined/reference.wav
   ```

