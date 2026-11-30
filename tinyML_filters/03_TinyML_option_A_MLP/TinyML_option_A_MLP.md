# TinyML Option A: Retrained Real-Audio MLP (Interrupt-Pipelined · ES-0301)

Option A upgrades the neural training corpus from synthetic harmonic tones to **real recorded audiobooks (LibriSpeech) and real recorded environmental noise (FSD50K)**, combined with a **frequency-weighted loss emphasizing the 1.5–3.5 kHz transient click band**. On hardware, it uses the exact same **2-credit interrupt-driven UART pipeline** on SCI0 (`ES-0301`) and `96 → 64 → 32` INT8 MLP structure as the pipelined baseline.

---

## 1. Folder Structure

* **[`TinyML_option_A_MLP.md`](TinyML_option_A_MLP.md)** — This standalone project guide.
* **[`model_training/`](model_training)** — PyTorch Colab notebook (`train_mlp.ipynb`), exported weights header (`mlp_weights.h`, SHA-256 `f90010c6...`), Colab held-out metrics (`mlp_weights_metrics.json`), dataset manifest (`sources.json`), and beginner-friendly guide [`TinyML_option_A_ML_PIPELINE.md`](model_training/TinyML_option_A_ML_PIPELINE.md).
* **[`firmware_c/`](firmware_c)** — Complete e² studio `src/` + `src/02_firmware_core/` (copied from your verified `RA6E2_OptionA_Pipelined` workspace) plus modified `ra_gen/vector_data.c/.h`.
* **[`pc_tools/`](pc_tools)** — Hardware UART verification & plotting tools (`verify.py`, `window.py`).
* **[`results/board/`](results/board)** — Verified RA6E2 board runs on the 2-second Colab held-out LibriSpeech+FSD50K mixture (`window_1_single_request/` and `window_2_pipelined/`) plus [`TinyML_option_A_BOARD_RESULTS.md`](results/board/TinyML_option_A_BOARD_RESULTS.md). *(Note: PC simulator captures were not run for Option A, so only `board/` exists inside `results/`).*

---

## 2. How Data Is Formatted & Sent Over UART

Data transport uses the **interrupt-driven 2-credit UART pipeline** over SCI0 (`P410` RXD0 / `P411` TXD0) at **115,200 baud (8N1)**:

* **Audio Stream:** `16,000 Hz`, mono, signed 16-bit little-endian PCM (`int16_t`).
* **Packet Framing:** `530 bytes` per full audio exchange = `16-byte` little-endian header (`magic=0xAA55`, `version=1`, `cmd`, `mode=3`, `seq`, `sample_count=256`, `payload_bytes=512`, `32-bit timing`) + `512 bytes` PCM + `2-byte` CRC-16/CCITT.
* **Handshake Sequence:** `CMD_RESET (2)` clears history and 2-slot replay cache $\to$ `CMD_RELEASE_INFO (5)` confirms firmware release **`ES-0301`** (`0x4553, 0x0301`) and `200,000,000 Hz` core clock $\to$ ordered `CMD_PROCESS (3)` audio blocks $\to$ 2 final `CMD_FLUSH (4)` zero hops to drain overlap-add.
* **Window 1 vs. Window 2 Verification:** `verify.py` sends the entire clip twice—first allowing 1 outstanding packet (`W1`) and then 2 overlapping packets (`W2`)—verifying bit-exact returned PCM across both runs.

---

## 3. Python Tools & Required Libraries (`pc_tools/`)

No separate `requirements.txt` is used. Packages needed:
* **On Host PC (for board verification & plotting):** Python 3.8+ with **`pyserial`**, **`numpy`**, and **`matplotlib`**.
* **In Google Colab (only if retraining `model_training/train_mlp.ipynb`):** **`torch`**, **`numpy`**, **`scipy`**, **`soundfile`**, and **`matplotlib`**.

### What Each File in `pc_tools/` Does

| File | Purpose |
| :--- | :--- |
| **[`verify.py`](pc_tools/verify.py)** | Connects to the COM port (default `COM3`, or `--port COM10`), streams the noisy input WAV twice (Window 1 then Window 2), checks that Window 1 and Window 2 output identical bytes, aligns the 256-sample startup delay, computes SNR vs. the PC clean reference, logs `timing.json` & `packets.csv`, and plots both 2-panel PSD curves (`spectra.png`) and multi-panel spectrograms (`spectrogram.png`). |
| **[`window.py`](pc_tools/window.py)** | Handles low-level binary framing, CRC-16/CCITT calculation, `ES-0301` handshake verification, 2-credit sliding-window packet transmission, and bounded retries (up to 3 attempts). |

---

## 4. Building & Running in Renesas e² studio

1. Create an e² studio minimal Bare-Metal C project for `R7FA6E2BB3CFM` (`BGK-RA6E2`, `200 MHz` ICLK / `100 MHz` PCLKA, stack `0x4000`, `-O2`, hard-float FPU, `-lm`), ensuring `P410` (RXD0) and `P411` (TXD0) are assigned exclusively to SCI0.
2. Copy [`firmware_c/src/`](firmware_c/src) into `src/` (contains `ra6e2_baremetal_main.c`, `hal_entry.c`, `hal_warmstart.c`, and `02_firmware_core/` including [`mlp_weights.h`](firmware_c/src/02_firmware_core/mlp_weights.h)).
3. Copy [`firmware_c/ra_gen/vector_data.c`](firmware_c/ra_gen/vector_data.c) and [`vector_data.h`](firmware_c/ra_gen/vector_data.h) into `ra_gen/` after BSP generation so ICU slots `0/1/2` map `SCI0_RXI`, `SCI0_TXI`, and `SCI0_ERI` (`VECTOR_DATA_IRQ_COUNT = 3`).
4. Build, flash via J-Link, resume (`F8`), and run from `03_TinyML_option_A_MLP/`:
   ```powershell
   python pc_tools/verify.py --port COM10 --input results/board/window_2_pipelined/input.wav --reference results/board/window_2_pipelined/reference.wav
   ```

