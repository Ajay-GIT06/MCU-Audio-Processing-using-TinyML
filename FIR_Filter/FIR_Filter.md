# Classical Q1.15 FIR Low-Pass Filter on Renesas RA6E2 (`FIR_Filter`)

This folder contains the standalone **129-tap fixed-point Finite Impulse Response (FIR) low-pass filter** implemented on the Renesas RA6E2 (`48,000 Hz` stereo audio, `4,500 Hz` cutoff), along with its host Python automation pipeline, golden software oracle, and physical board captures.

---

## 1. Folder Structure

* **[`FIR_Filter.md`](FIR_Filter.md)** — This standalone project guide.
* **[`filter_design/`](filter_design)** — Python filter designer (`filter_designer.py`), generated Q1.15 C header (`coefficients.h`), plain integer tap file (`coefficients_q15.txt`), and mathematical explanation [`FIR_FILTER_DESIGN_AND_MATH.md`](filter_design/FIR_FILTER_DESIGN_AND_MATH.md).
* **[`firmware_c/`](firmware_c)** — Structured like e² studio `src/` containing UART transport, DWT microsecond profiling, protocol framing, and Q1.15 stereo convolution kernels.
* **[`pc_tools/`](pc_tools)** — Automated host-side preprocessing, UART streaming, oracle verification, plotting, and benchmark calculation scripts.
* **[`results/`](results)** — Divided into [`simulation/`](results/simulation) (PC Q1.15 software oracle outputs & benchmark audio) and [`board/`](results/board) (physical RA6E2 stereo captures + [`FIR_Filter_BOARD_RESULTS.md`](results/board/FIR_Filter_BOARD_RESULTS.md)).

---

## 2. Architecture Note: Missing `ra_gen/` & FSP HAL vs. TinyML Bare-Metal

This `FIR_Filter` firmware differs noticeably from the four pure bare-metal projects in [`../tinyML_filters/`](../tinyML_filters):

* **Why FSP HAL Was Used Here (Instead of Bare-Metal Registers):**
  The TinyML filters directly program `R_SCI0` registers (`SCR`, `SMR`, `BRR`, `SSR`, `PmnPFS`) so all hardware setup is self-contained inside `ra6e2_baremetal_main.c`. By contrast, `FIR_Filter` uses **Renesas FSP HAL** drivers inside [`firmware_c/src/bsp_uart.c`](firmware_c/src/bsp_uart.c) (`R_SCI_UART_Open(&g_uart0_ctrl, &g_uart0_cfg)`, `R_SCI_UART_Write`, and interrupt callback `user_uart_callback`), and pulls in `#include "hal_data.h"`.
* **Why `ra_gen/` Is Missing & What Effect It Has on Compiling:**
  Because `g_uart0_ctrl`, `g_uart0_cfg`, `hal_data.h`, and ISR vector bindings live in auto-generated `ra_gen/` files produced by the Renesas e² studio FSP Configurator (not included in this raw source capture), the files in [`firmware_c/src/`](firmware_c/src) **will not compile standalone without first generating an FSP project in e² studio** that adds the `r_sci_uart` stack (`g_uart0`) wired to `user_uart_callback` on your active SCI pins.
* **Why Later TinyML Versions Switched Away from FSP HAL:**
  Using raw FSP HAL drivers consumed extra SRAM and risked vector-table `Default_Handler` lockups if configurator callbacks went out of sync; switching TinyML to bare-metal register access eliminated external generated dependencies and reduced memory overhead.
* *(Source Archive Note: In the supplied `FIR_MCU` snapshot, `firmware_c/src/audio_stream_manager.c` is an identical copy of `audio_stream_manager.h`, containing interface declarations without the `.c` implementation body; preserved untouched alongside `audio_stream_manager.h` for code fidelity.)*

---

## 3. How Data Is Formatted & Sent Over UART (Upgraded Baud Rate)

### Optimized Baud Rate (`460,800 baud` Hardware Update)
While the command-line flags in `run_pipeline.py` and `stream_runner.py` default to `--baud 115200` for baseline compatibility, **the hardware UART link was upgraded to `460,800 baud`** on the RA6E2 FSP stack to optimize sending and receiving `48 kHz` stereo traffic. At `460,800 baud`, bidirectional wire time for a `269-byte` packet drops by `4×`, keeping measured round-trip times at **`32.47 ms` mean** across `1,185` packets (`38.83 s` total for `75,840` stereo frames) with **`0` retries**.

### Audio & Wire Framing (`269 bytes` per 64-frame stereo packet)
* **Audio Format:** `48,000 Hz`, Stereo (`2` interleaved channels: `[L0, R0, L1, R1, ...]`), signed 16-bit little-endian PCM (`int16_t`).
* **Chunk Size:** `64` stereo frames per packet = `128` samples = **`256 bytes` PCM payload** (`1.333 ms` audio per block).
* **Binary Packet Structure (`protocol.h` / `uart_protocol.py`):**

| Byte Offset | Size | Field | Description |
| :--- | :---: | :--- | :--- |
| `0..1` | 2 B | `magic` | Sync sequence `0x5A`, `0xA5` |
| `2` | 1 B | `version` | Protocol version `0x01` |
| `3` | 1 B | `msg_type` | `0x01` DATA (PC $\to$ MCU), `0x02` RESET, `0x03` ACK (MCU $\to$ PC), `0xFF` ERROR |
| `4` | 1 B | `stream_id` | Stream identifier (`0`) |
| `5..6` | 2 B | `seq_num` | Zero-indexed packet sequence number (`uint16_t`, LE) |
| `7..8` | 2 B | `frame_count` | Number of stereo frames inside payload (`64`) |
| `9..10` | 2 B | `payload_len` | Payload length in bytes (`256`) |
| `11..266` | 256 B | `payload` | `64` interleaved stereo `int16_t` audio frames |
| `267..268` | 2 B | `crc` | **CRC-16/CCITT-FALSE** over header + payload (`poly=0x1021`, `init=0xFFFF`) |

**Protocol Flow:** The host transmits a `RESET` packet (clearing FIR circular delay lines for left & right channels), then sends `DATA` blocks using Stop-and-Wait framing (up to 3 attempts on timeout) until all chunks return via `ACK`.

---

## 4. Python Tools & Required Libraries (`pc_tools/`)

No separate `requirements.txt` file is kept in this folder. Required Python 3.8+ third-party packages are:
* **`numpy`**: Interleaved stereo PCM parsing, Q1.15 integer arithmetic, and SNR / error calculations.
* **`scipy`**: FIR Hamming tap synthesis (`firwin`), frequency response (`freqz`), polyphase resampling (`resample_poly`), WAV I/O, and Welch PSD estimation.
* **`matplotlib`**: Plotting filter magnitude curves, waveforms, and PSD comparisons.
* **`pyserial`**: Opening the board Virtual COM port at `115200` or `460800` baud for Stop-and-Wait packet streaming.

*(Standard library modules used: `argparse`, `hashlib`, `json`, `pathlib`, `struct`, `subprocess`, `sys`, `time`.)*

### What Each File in `pc_tools/` Does

| Script | Purpose |
| :--- | :--- |
| **[`run_pipeline.py`](pc_tools/run_pipeline.py)** | Master orchestrator running Steps 1–5 end-to-end: preprocessing $\to$ filter design $\to$ PC oracle reference $\to$ optional UART MCU streaming (`--port COMx --baud 460800`) $\to$ evaluation. Use `--skip-mcu` to run PC simulation only. |
| **[`audio_preprocessor.py`](pc_tools/audio_preprocessor.py)** | Synthesizes two-tone or impulse test vectors or ingests an external `.wav` (resampling/upmixing to `48 kHz` stereo), exporting `.pcm`, `.wav`, and SHA-256 metadata JSONs. |
| **[`fir_oracle_reference.py`](pc_tools/fir_oracle_reference.py)** | Exact 64-bit integer software model of independent Left/Right stereo Q1.15 FIR convolution with hardware-matched rounding/saturation, generating `reference_output.wav/.pcm`. |
| **[`stream_runner.py`](pc_tools/stream_runner.py)** | Opens the COM port with startup settling delays, issues `RESET`, streams `64`-frame stereo packets Stop-and-Wait with retries, records per-packet RTT telemetry (`timing.json`), and saves `mcu_output.pcm`. |
| **[`uart_protocol.py`](pc_tools/uart_protocol.py)** | Implements `0x5AA5` binary header serialization (`struct <BBBBBHHH`), `CRC-16/CCITT`, and synchronized serial stream decoding. |
| **[`audio_evaluator.py`](pc_tools/audio_evaluator.py)** | Renders `mcu_output.wav`, measures integer delta vs. PC oracle, computes aligned SNR (offsetting by 64-frame group delay), and saves `actual_mcu_waveform_and_spectrum.png`. |
| **[`generate_benchmarks.py`](pc_tools/generate_benchmarks.py)** | Computes detailed fidelity, RMS/peak levels, sub-band error reductions, and wire/DSP budget summary tables. |

---

## 5. Typical Workflow (FSP Build & PC Pipeline)

1. In Renesas e² studio, create an FSP project targeting `R7FA6E2BB3CFM` (`200 MHz` ICLK), configure `r_sci_uart` (`g_uart0`, `460,800 baud`, callback `user_uart_callback`) on your board's VCOM SCI pins (`P410`/`P411`), and generate project content (`ra_gen/`).
2. Add the application sources from [`firmware_c/src/`](firmware_c/src) (along with your implemented `audio_stream_manager.c` packet handler), build, and flash via J-Link.
3. Run the optimized streaming verification from [`pc_tools/`](pc_tools):
   ```powershell
   python run_pipeline.py --mode external --input-wav ../results/simulation/input.wav --port COM10 --baud 460800
   ```

