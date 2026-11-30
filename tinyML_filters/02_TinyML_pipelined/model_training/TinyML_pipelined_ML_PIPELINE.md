# Machine Learning Pipeline & Neural Architecture — TinyML Pipelined (ES-0201)

This guide explains the **TinyML Pipelined (`ES-0201`)** neural architecture from first principles for readers new to Machine Learning, detailing its feature extraction, network layers, training mathematics, and INT8 export.

---

## 1. Why Machine Learning Instead of Traditional Filtering?

Fixed filters (like FIR low-pass filters) only attenuate frequencies permanently according to cutoff frequency. When background noise such as engine hum, fan drone, or keyboard taps lies inside the human voice range (`100 Hz – 3,400 Hz`), a static filter cannot remove the noise without erasing vocal formants.

Neural spectral masking turns speech cleaning into a **context-aware volume control** across **32 auditory frequency bands**: every `16 ms`, the network looks at 3 frames (`64 ms` of sound) and outputs `32` numbers between `0.0` and `1.0`. Bands dominated by speech formants stay near `1.0`, while noise-heavy pauses drop toward `0.0`.

---

## 2. Front-End Feature Extraction & Causal Context

The pipeline computes features identically in both the Python trainer (`train_release.py`) and bare-metal C firmware (`tinyml_enhancer.c`):

1. **512-Point Windowed STFT (`16 kHz`, `256` hop):**
   Pairs `256` previous samples with `256` new incoming samples (`32 ms` total), multiplies by a periodic Hann window $w[n] = 0.5(1 - \cos(2\pi n/512))$, and takes a 512-point Real FFT to obtain `257` complex bins (`31.25 Hz/bin`).
2. **32-Band Triangular Mel Filterbank:**
   Groups squared FFT magnitudes $|X_t[k]|^2$ across 32 Mel-spaced triangular filters (centered from bin `2` at `62.5 Hz` to bin `253` at `7,906 Hz`):
   $$E_{t,b} = \sum_{k=0}^{256} A_{b,k} |X_t[k]|^2, \quad b = 0, \dots, 31$$
3. **Log Compression & Z-Score Standardization:**
   $$u_{t,b} = \frac{\log_{10}(E_{t,b} + 10^{-6}) - \mu_b}{\sigma_b}$$
   where $\mu_b$ and $\sigma_b$ come strictly from the training split.
4. **3-Frame Causal Context (`96` inputs):**
   Concatenates `[u_t, u_{t-1}, u_{t-2}]` (replicated at `t = 0` during stream warmup so the model needs **zero future lookahead**).

---

## 3. Neural Network Architecture (`2 Dense Layers` · `8,288 Parameters`)

`TinyML_pipelined` preserves the lightweight **Multi-Layer Perceptron (MLP)** layout so neural inference finishes in ~4.1 ms per 16 ms hop:

```text
[Input Vector x_t: 96 floats]  (Current frame t + Past frames t-1, t-2)
              │
              ▼   W1 [96 × 64] + B1 [64]  (6,208 params)
[Hidden Layer: 64 neurons]  ──► ReLU activation: max(0, z)
              │
              ▼   W2 [64 × 32] + B2 [32]  (2,080 params)
[Output Layer: 32 gains]    ──► Sigmoid activation: 1 / (1 + e^-z) ∈ [0, 1]
```

### Forward Pass Equations
$$\mathbf{a}_t = \max\big(0,\; W_1^T \mathbf{x}_t + \mathbf{b}_1\big), \qquad \mathbf{g}_t = \sigma\big(W_2^T \mathbf{a}_t + \mathbf{b}_2\big)$$

* **Matrix Multiply-Accumulates per Hop:** $96 \times 64 + 64 \times 32 = 8,192$ MACs.
* **Total Parameters:** `8,192` weights + `96` biases = `8,288` parameters (`8,840` constant bytes stored before memory alignment).

---

## 4. Pure NumPy Training & Reproducible Synthetic Corpus

Unlike the earlier Keras script, this version replaces TensorFlow with **pure, dependency-light NumPy** (`make_datasets.py`, `train_release.py`, `export_header.py`) so anyone can reproduce exact weights deterministically from fixed random seeds:

* **Training Split (`seed = 20261`):** `180` one-second procedural clips (`11,160` feature frames).
* **Validation Split (`seed = 20262`):** `36` independent one-second clips (`2,232` frames).
* **Audio Recipe:** Randomized voice pitches (`85–250 Hz`), 3 formant peaks, `1–3 Hz` syllabic modulation, mixed across `0 to 20 dB` SNR with `80–175 Hz` fan hum, `4.4–7.6 kHz` whine, Gaussian background noise, and 4 short Hann-windowed impulse bursts.
* **Ideal Ratio Mask (IRM) Target & Optimization:**
  $$g_{t,b}^* = \sqrt{\frac{E^{\text{speech}}_{t,b}}{E^{\text{speech}}_{t,b} + E^{\text{noise}}_{t,b} + 10^{-6}}}$$
  Trained for **32 epochs** in mini-batches using exact manual backpropagation gradients for Mean Squared Error with the **Adam** update (`lr = 0.002`, seed `73`).

---

## 5. INT8 Quantization & Exported Output

Weights $W_1, W_2$ are symmetrically quantized to 8-bit signed integers (`int8_t`):
$$\text{scale} = \frac{\max(|W|)}{127}, \qquad Q = \text{clip}\left(\text{round}\left(\frac{W}{\text{scale}}\right), -128, 127\right)$$
* **Quantized Validation Mask MAE (`release_model.json`):** **`0.04271`** on the synthetic validation frames.
* **Reconstruction:** Predicted 32 band gains are linearly interpolated across `257` FFT bins, multiplied onto noisy complex FFT bins (preserving original voice phase), inverted via 512-pt IFFT, and summed with weighted normalized Overlap-Add.

---

## 6. Files in This Folder

* **[`make_datasets.py`](make_datasets.py):** Generates deterministic `.npy` train/validation waveform pairs and `datasets/manifest.json` hashes.
* **[`train_release.py`](train_release.py):** Computes STFT/Mel features, runs 32-epoch NumPy Adam training, validates quantized MAE, and calls the header exporter.
* **[`export_header.py`](export_header.py):** Quantizes weights to `int8_t` and generates [`tinyml_weights_int8.h`](tinyml_weights_int8.h).
* **[`TRAIN_ON_COLAB.ipynb`](TRAIN_ON_COLAB.ipynb):** Single-click Colab notebook wrapper running the full dataset + training + download flow.
* **[`release_model.json`](release_model.json):** Reproducibility report (dataset SHA-256 hashes, seed configuration, and `0.0427` validation MAE).
* **[`tinyml_weights_int8.h`](tinyml_weights_int8.h):** Quantized weight matrices, scales, float biases, and normalization arrays ready for e² studio compilation.

