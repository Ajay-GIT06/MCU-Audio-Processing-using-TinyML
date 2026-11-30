# Machine Learning Pipeline & Neural Architecture — Option A (Retrained Real-Audio MLP · ES-0301)

Option A keeps the exact **2-layer MLP architecture** (`96 → 64 → 32`) on the microcontroller, but completely transforms *what the network learns from*: replacing synthetic vowel tones with **real human audiobooks (LibriSpeech) and real recorded environmental sounds (FSD50K)**, combined with a targeted **click-band weighted loss function**.

---

## 1. Why Option A Was Needed (Beginner Intuition)

Even with pipelined UART working reliably in `02_TinyML_pipelined`, real-world testing exposed a classic Machine Learning pitfall called **domain mismatch**:
* Models trained only on **synthetic sine-wave vowel formants** memorize artificial mathematical tones rather than the rich complexity of real human voices, consonants (`s`, `t`, `k`, `ch`), and unpredictable real-world backgrounds.
* Additionally, ordinary MSE treats a quiet hiss at `7 kHz` with the same urgency as an irritating **keyboard click** at `2.5 kHz` right on top of vocal clarity.

Option A solves both problems offline in PyTorch ([`train_mlp.ipynb`](train_mlp.ipynb)) without adding a single extra CPU instruction or byte of RAM to the RA6E2 firmware!

---

## 2. Real Recorded Training Data (`LibriSpeech` + `FSD50K`)

The Colab pipeline builds a diverse **1,800-clip training set**, **240-clip validation set**, and **240-clip held-out test set** (`2.0 seconds` per clip @ `16 kHz`, zero speaker or noise-clip overlap between splits):
* **Clean Speech (`LibriSpeech`):** Real English audiobook recordings (`train-clean-100`: `3,012` utterances / `251` speakers; `dev-clean` & `test-clean`: `480` utterances / `40` speakers each).
* **Recorded Backgrounds (`FSD50K`):** Real Freesound noise stems across **4 families** (`640` train / `140` val / `140` test):
  1. **Transport** (vehicles, engines, road noise)
  2. **Appliances / Tools** (fans, hums, motors)
  3. **Impacts / Handling** (taps, clicks, knocks)
  4. **Outdoors** (wind, water, weather, birds)
* **Mixture Strategy:** `80%` speech + background mixed between `-5 dB` and `+15 dB` SNR (`30%` chance of layering a second noise family), `10%` background-only clips (teaching the model silence suppression), and `10%` clean-only speech clips (teaching formant preservation!).

---

## 3. Feature Extraction & Causal MLP Architecture

Option A uses the identical real-time DSP front-end as legacy/pipelined (`512-pt` Hann FFT, `256` hop = `16 ms`, `32` triangular Mel bands, log10 compression & Z-score standardization):

```text
[3 Consecutive Standardized Mel Frames: t, t-1, t-2] ──► 96 Inputs (64 ms audio span)
                                │
                                ▼   W1_INT8 [96 × 64] · SCALE_W1 + B1 [64]
                  [Hidden Layer: 64 ReLU Neurons]
                                │
                                ▼   W2_INT8 [64 × 32] · SCALE_W2 + B2 [32]
                  [Output Layer: 32 Sigmoid Gains] ∈ [0.0, 1.0]
```

* **Forward Pass Equations:**
  $$\mathbf{a}_t = \max\big(0,\; W_1^T \mathbf{x}_t + \mathbf{b}_1\big), \qquad \mathbf{g}_t = \sigma\big(W_2^T \mathbf{a}_t + \mathbf{b}_2\big)$$
* **Complexity:** `8,192` matrix MACs/hop (`8,288` learned weights + biases; `8,840` constant bytes before alignment).

---

## 4. Target Mask & Weighted Click-Band Loss Function

As in earlier versions, the ideal gain per band is the **Ideal Ratio Mask (IRM)**:
$$g_{t,b}^* = \sqrt{\frac{E^{\text{speech}}_{t,b}}{E^{\text{speech}}_{t,b} + E^{\text{noise}}_{t,b} + 10^{-6}}}$$

However, Option A replaces plain MSE with a **Weighted Mask MSE** (`28` epochs, `AdamW`, `lr = 0.002`, gradient clip `5.0`):
$$\mathcal{L}_{\text{weighted}} = \text{mean}\Big[\big(g_{t,b} - g_{t,b}^*\big)^2 \cdot \big(1 + 2 \cdot \mathbb{1}_{1500 \le f_b \le 3500} \cdot (1 - g_{t,b}^*)\big)\Big]$$

**Why this equation works intuitively:**
* $\mathbb{1}_{1500 \le f_b \le 3500}$ selects frequency bands inside the crucial **`1.5–3.5 kHz` consonant & mechanical click zone**.
* The factor $(1 - g_{t,b}^*)$ is small during clean speech (`g* ≈ 1`) and large when noise dominates (`g* ≈ 0`).
* Thus, failing to suppress sudden mid-band clicks/noise gets penalized up to **3× more strongly**, pushing the model to clamp noisy transients tightly while leaving speech harmonics alone.

---

## 5. Quantization & Held-Out Colab Evaluation Results

After training, matrices $W_1, W_2$ are symmetrically quantized to `int8_t` ($s = \max(|W|)/127$, exported to [`mlp_weights.h`](mlp_weights.h), SHA-256 `f90010c6...`) and evaluated with simulated quantized inference across **240 unseen test clips** ([`mlp_weights_metrics.json`](mlp_weights_metrics.json)):

| Test Subset | Quantized Metric (dB, higher is better) | Meaning |
| :--- | :---: | :--- |
| **Impacts / Handling Mixtures** | **+4.53 dB** error reduction | Strong transient click suppression |
| **Appliances / Tools Mixtures** | **+3.85 dB** error reduction | Handles continuous motors/fans |
| **Transport Mixtures** | **+3.44 dB** error reduction | Cleans low-mid vehicle rumble |
| **Outdoors Mixtures** | **+3.45 dB** error reduction | Cleans wind/weather noise |
| **Noise-Only Clips** | **+6.58 dB** attenuation | Quiets pauses without speech present |
| **Clean-Only Speech** | **+15.96 dB** reconstruction SNR | Preserves natural vocal formants |

---

## 6. Files in This Folder

* **[`train_mlp.ipynb`](train_mlp.ipynb):** Complete PyTorch Colab training, dataset downloader, quantized evaluation, and header generator notebook.
* **[`mlp_weights.h`](mlp_weights.h):** Exported INT8 quantized weight header compiled into the RA6E2 `ES-0301` firmware.
* **[`mlp_weights_metrics.json`](mlp_weights_metrics.json):** Quantized held-out evaluation scores across all 4 noise families and control sets.
* **[`sources.json`](sources.json):** Complete clip-by-clip attribution and license manifest for every LibriSpeech utterance and FSD50K recording used.

