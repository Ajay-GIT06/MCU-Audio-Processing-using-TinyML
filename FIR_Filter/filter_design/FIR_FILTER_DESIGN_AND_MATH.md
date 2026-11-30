# Classical FIR Filter Design & Fixed-Point Mathematics

This document explains how the **129-tap Q1.15 Hamming-Windowed Low-Pass FIR Filter** is designed mathematically, quantized to 16-bit integer hardware math, and executed on the ARM Cortex-M33 without floating-point operations.

---

## 1. Discrete-Time FIR Convolution Equation

A Finite Impulse Response (FIR) filter computes every clean output sample $y[n]$ as a weighted sliding average over the most recent $L = 129$ input samples:
$$y[n] = \sum_{k=0}^{L-1} b_k \, x[n - k]$$

For **Stereo (`2` channels)** audio at `48,000 Hz`, the Left (`ch = 0`) and Right (`ch = 1`) channels maintain completely separate `129`-sample circular delay-line buffers so left audio never bleeds into right audio.

---

## 2. Windowed-Sinc Low-Pass Design (`filter_designer.py`)

We want to pass human speech frequencies below **`f_c = 4,500 Hz`** cleanly while blocking high-frequency ultrasonic hiss and out-of-band whine (`6,000+ Hz`) at `f_s = 48,000 Hz`:

1. **Normalized Digital Cutoff Frequency:**
   $$\omega_c = \frac{2\pi f_c}{f_s} = \frac{2\pi \cdot 4500}{48000} = 0.1875\pi\;\text{rad/sample}$$
2. **Ideal Brick-Wall Sinc Impulse Response** (shifted around center $D = (L-1)/2 = 64$, with $m = k - 64$):
   $$h_{\text{ideal}}[k] = \begin{cases} \dfrac{\omega_c}{\pi}, & k = 64 \\[6pt] \dfrac{\sin(\omega_c (k - 64))}{\pi (k - 64)}, & k \ne 64 \end{cases}$$
3. **Hamming Window Tapering:** Simply chopping off the sinc curve at $L = 129$ taps creates sharp ripples ("Gibbs phenomenon") across the frequency spectrum. Multiplying by a raised-cosine **Hamming Window** tapers the edges smoothly to yield deep $>50\text{ dB}$ stopband attenuation:
   $$w[k] = 0.54 - 0.46 \cos\left(\frac{2\pi k}{128}\right), \qquad b_k = \frac{h_{\text{ideal}}[k] \cdot w[k]}{\sum_{i=0}^{128} h_{\text{ideal}}[i] \cdot w[i]}$$

---

## 3. Fixed-Point Q1.15 Arithmetic & Exact Rounding (`fir_filter.c`)

To run deterministically using native 64-bit integer DSP accumulation on the MCU (`int64_t`), floating-point filter taps $b_k \in [-1, 1)$ are scaled into signed 16-bit **Q1.15 integers**:
$$q_k = \text{clip}\Big(\text{rint}\left(b_k \cdot 2^{15}\right),\; -32768,\; 32767\Big)$$
* Notice the taps sum to $\sum_{k=0}^{128} q_k = 32768$ (`1.0` in Q1.15), ensuring unity `0 dB` DC gain (`coefficients.h` & `coefficients_q15.txt`).
* During each sample convolution on the MCU:
  1. Accumulate products in a wide 64-bit integer accumulator (`int64_t acc += history[idx] * q_k`), preventing overflow.
  2. Apply **round-to-nearest with ties away from zero** back to Q1.15 (`16384 = 2^14`):
     $$y_{\text{rounded}} = \text{sgn}(\text{acc}) \cdot \left\lfloor \frac{|\text{acc}| + 16384}{32768} \right\rfloor$$
  3. Saturate strictly inside `[-32768, +32767]` (`int16_t`).

---

## 4. Linear Phase & Group Delay (`64 Frames = 1.333 ms`)

Because the coefficients are perfectly symmetric ($q_k = q_{128 - k}$), the filter has **exact linear phase**: all speech frequencies below cutoff travel through the filter at the exact same speed without phase distortion, experiencing a uniform delay of:
$$\text{Group Delay} = \frac{L - 1}{2} = \frac{129 - 1}{2} = 64\text{ stereo frames} \implies \frac{64}{48000\text{ Hz}} = 1.333\text{ ms}$$

---

## 5. Why FIR Works Only on Out-of-Band Noise (LTI Limitation)

Its fixed frequency response is $H(e^{j\omega}) = \sum_{k=0}^{128} b_k e^{-j\omega k}$. Above `4,500 Hz` (such as a `6,000 Hz` whistle), $|H(e^{j\omega})|$ drops sharply (`~75 dB` rejection). Below `4,500 Hz`—where human speech formants, `120 Hz/240 Hz` fan hum, and ambient room noise coexist—$|H(e^{j\omega})| \approx 1.0$, meaning both desired voice and in-band interference pass equally untouched.

---

## 6. Files in This Folder

* **[`filter_designer.py`](filter_designer.py):** Synthesizes the 129-tap Hamming filter with SciPy, quantizes to Q1.15, plots magnitude response, and exports both `.h` and `.txt`.
* **[`coefficients.h`](coefficients.h):** Auto-generated C header with `FILTER_TAPS[129]` (`FILTER_SAMPLE_RATE = 48000`, `FILTER_CUTOFF_HZ = 4500`).
* **[`coefficients_q15.txt`](coefficients_q15.txt):** Integer coefficient list read by the PC software oracle (`fir_oracle_reference.py`).

