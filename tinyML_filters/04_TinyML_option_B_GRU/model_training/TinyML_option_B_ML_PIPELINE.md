# Machine Learning Pipeline & Neural Architecture — Option B (Causal 24-Unit GRU · ES-0302)

Option B keeps the exact same **LibriSpeech + FSD50K training data**, **weighted loss**, and **spectral DSP pipeline** as Option A, but makes a major architectural leap: replacing the feedforward 3-frame MLP with a **Causal 24-Unit Gated Recurrent Unit (GRU)**. As a result, Option B requires **41.4% fewer multiply-accumulate operations**, runs **19.0% faster** on the RA6E2 MCU (`3.35 ms/hop`), and achieves stronger noise suppression (`+4.71 dB` $\Delta\text{SNR}$ on hardware).

---

## 1. What Is a GRU and Why Does It Beat an MLP? (Beginner Intuition)

### The Limitation of an MLP (Option A)
An MLP has **no long-term memory**. To know what happened recently, Option A manually glues the past 3 frames together (`t`, `t-1`, `t-2` = `64 ms` total). Anything older than `64 ms` is completely forgotten on the next hop! If a loud engine hum has been humming steadily for `500 ms` before the user pauses speaking, the MLP still only sees the last `64 ms` of sound and also spends extra computation reading `3 × 32 = 96` inputs every single frame.

### How a GRU Solves This Using "Learned Memory"
A **Gated Recurrent Unit (GRU)** is a compact **Recurrent Neural Network (RNN)** with a tiny persistent memory vector called its **hidden state** ($\mathbf{h}_t \in \mathbb{R}^{24}$ — just `24` numbers stored in SRAM across hops!).

On every `16 ms` audio hop, the GRU looks only at the **current frame's `32` Mel bands** plus its **previous `24`-number memory**, and uses two smart gates:
1. **Reset Gate ($r_t$):** Decides how much old memory is relevant right now (e.g., forgetting previous speech formants immediately when someone finishes a word).
2. **Update Gate ($z_t$):** Decides how much to keep old long-term noise statistics vs. updating memory with new acoustic events (e.g., locking onto steady fan/transport hum over hundreds of milliseconds while ignoring brief spikes).

---

## 2. Neural Network Architecture (`Causal 24-Unit GRU` · `4,976 Parameters`)

```text
[Current Frame Features u_t: 32 Mel bands]     [Persistent State h_{t-1}: 24 floats]
                   │                                           │
                   └─────────────────┬─────────────────────────┘
                                     ▼
               [Causal GRU Cell: 24 Hidden Units]
                 • Reset Gate  (r_t): 24 Sigmoids
                 • Update Gate (z_t): 24 Sigmoids
                 • Candidate   (n_t): 24 Tanh
                 • New State   (h_t): 24 floats  ──► (saved in SRAM for next hop)
                                     │
                                     ▼   WO [32 × 24] · SO + BO [32]
               [Output Linear Layer: 32 Sigmoid Gains] ∈ [0.0, 1.0]
```

### Complexity Comparison vs. Option A MLP
| Resource / Metric | Option A (MLP `96→64→32`) | Option B (GRU `32→24→32`) | Advantage |
| :--- | :---: | :---: | :--- |
| **Input Dimension** | `96` (3 stacked frames) | **`32`** (current frame only) | Zero context concatenation |
| **Matrix MACs per Hop** | `8,192` | **`4,800`** | **41.4% fewer MACs** |
| **INT8 Weight Bytes** | `8,192 B` | **`4,800 B`** | **41.4% smaller weights** |
| **Total Model Constants** | `8,840 B` | **`5,772 B`** | Fits effortlessly in Flash/cache |
| **Persistent State SRAM** | `384 B` + startup flag | **`96 B`** (`24` floats) | **4× less state RAM** |

---

## 3. Exact Mathematical Equations (PyTorch GRU Convention)

At each 16 ms hop $t$ with standardized `32`-band input $\mathbf{u}_t \in \mathbb{R}^{32}$ and prior hidden state $\mathbf{h}_{t-1} \in \mathbb{R}^{24}$ (initialized to zero on `CMD_RESET`):

$$\begin{aligned}
\mathbf{r}_t &= \sigma\big(W_r \mathbf{u}_t + \mathbf{b}_r + U_r \mathbf{h}_{t-1} + \mathbf{c}_r\big) && \text{(Reset gate)} \\
\mathbf{z}_t &= \sigma\big(W_z \mathbf{u}_t + \mathbf{b}_z + U_z \mathbf{h}_{t-1} + \mathbf{c}_z\big) && \text{(Update gate)} \\
\mathbf{n}_t &= \tanh\Big(W_n \mathbf{u}_t + \mathbf{b}_n + \mathbf{r}_t \odot \big(U_n \mathbf{h}_{t-1} + \mathbf{c}_n\big)\Big) && \text{(Candidate activation)} \\
\mathbf{h}_t &= (1 - \mathbf{z}_t) \odot \mathbf{n}_t + \mathbf{z}_t \odot \mathbf{h}_{t-1} && \text{(Next hidden state)} \\
\mathbf{g}_t &= \sigma\big(W_o \mathbf{h}_t + \mathbf{b}_o\big) && \text{(32 Spectral Band Gains)}
\end{aligned}$$

Notice two crucial implementation details matched between PyTorch (`nn.GRU`) and [`tinyml_enhancer.c`](../firmware_c/src/02_firmware_core/tinyml_enhancer.c):
1. **PyTorch Gate Packing:** Weight rows inside `WX` (`[72][32]`) and `WH` (`[72][24]`) follow the strict PyTorch order: **reset ($0..23$), update ($24..47$), candidate ($48..71$)**.
2. **Candidate Scaling Placement:** The reset gate $\mathbf{r}_t$ multiplies the full recurrent term $(U_n \mathbf{h}_{t-1} + \mathbf{c}_n)$ *including its bias*, guaranteeing exact mathematical equivalence to `torch.nn.GRU`.

---

## 4. Training Data, Loss & Quantized Evaluation Metrics

Option B was trained on the **exact same 1,800 LibriSpeech + FSD50K clips (`seed = 3401`), 240 validation mixtures, and 1.5–3.5 kHz click-weighted MSE loss** for `28` epochs (`AdamW`, `lr = 0.002`).

Matrices `WX`, `WH`, and `WO` are symmetrically quantized to INT8 (`scale = max(|W|)/127`, exported into [`gru_weights.h`](gru_weights.h), SHA-256 `714c0141...`). Quantized evaluation across the **240 unseen Colab test mixtures** ([`gru_weights_metrics.json`](gru_weights_metrics.json)):

| Test Subset | Option A (MLP) Score | Option B (GRU) Score | Improvement of GRU vs. MLP |
| :--- | :---: | :---: | :---: |
| **Noise-Only Attenuation** | `+6.58 dB` | **`+8.24 dB`** | **`+1.66 dB` cleaner pauses** |
| **Clean-Only Reconstruction SNR** | `+15.96 dB` | **`+17.01 dB`** | **`+1.05 dB` better voice fidelity** |
| **Transport Mixtures Error Red.** | `+3.44 dB` | **`+3.79 dB`** | `+0.35 dB` |
| **Outdoors Mixtures Error Red.** | `+3.45 dB` | **`+3.64 dB`** | `+0.19 dB` |
| **Impacts / Handling Error Red.** | **`+4.53 dB`** | `+4.48 dB` | `-0.05 dB` (comparable) |
| **Appliances / Tools Error Red.** | **`+3.85 dB`** | `+3.53 dB` | `-0.32 dB` |

---

## 5. Files in This Folder

* **[`train_gru.ipynb`](train_gru.ipynb):** Complete PyTorch Colab notebook building LibriSpeech+FSD50K mixtures, training the 24-unit GRU, evaluating 240 held-out clips, and exporting `gru_weights.h`.
* **[`gru_weights.h`](gru_weights.h):** Exported INT8 GRU matrices (`WX`, `WH`, `WO`), scale factors (`SX`, `SH`, `SO`), biases, and normalization arrays.
* **[`gru_weights_metrics.json`](gru_weights_metrics.json):** Quantized Colab held-out test metrics across all noise categories.
* **[`sources.json`](sources.json):** Full LibriSpeech and FSD50K clip metadata & license manifest.

