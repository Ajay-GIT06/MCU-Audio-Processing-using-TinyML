# Machine Learning Pipeline & Neural Architecture — TinyML Legacy

This guide explains **from scratch** (no prior Machine Learning knowledge assumed) how the **TinyML Legacy** neural speech enhancer works, why Machine Learning is used instead of a traditional digital filter, and the exact mathematical equations running on the microcontroller.

---

## 1. Why Do We Need Machine Learning for Audio Noise Removal?

Traditional filters (like Low-Pass or Band-Pass FIR filters) can only cut out noise that lives at a **different frequency** than human speech (for example, cutting a high-pitched 6 kHz whistle above 4 kHz).

In real life, noises like a **desk fan hum** (100–1,500 Hz) or **keyboard clicks** (500–4,000 Hz) happen inside the **exact same frequency band as human speech** (100–3,400 Hz). If a fixed filter blocks 1,000 Hz, it destroys the person's voice along with the fan.

Instead of blindly blocking fixed frequencies forever, **Machine Learning** learns acoustic patterns so it can act like an **intelligent, automatic 32-slider equalizer** that updates every 16 milliseconds:
* When it hears **steady vocal harmonies** (formants), it keeps the sliders up (`gain ≈ 1.0`) so speech stays natural and clear.
* During **pauses between words** or sudden **short clicks** lacking vocal pitch structure, it slides the noisy frequency bands down (`gain ≈ 0.0`).

---

## 2. How the Complete Pipeline Works (Step by Step)

Instead of generating a brand-new waveform sample-by-sample (which would require millions of parameters), the neural network only predicts **32 volume numbers** (`0.0` to `1.0`) per 16 ms hop, while classic signal processing (FFT/IFFT) handles reconstructing the waveform.

### Step 1: Framing & Hann Windowing
Audio arrives at **16,000 samples/second (`16 kHz`)** in hops of **`H = 256 samples` (`16 ms`)**.
We combine the previous 256 samples and the 256 new samples into a **`N = 512` sample frame (`32 ms`)**, giving 50% overlap, and multiply by a smooth periodic Hann window to prevent harsh edge artifacts:
$$w[n] = \frac{1}{2}\left(1 - \cos\left(\frac{2\pi n}{512}\right)\right), \quad 0 \le n < 512$$

### Step 2: Converting Time Audio into Frequencies (512-Point Real FFT)
A Fast Fourier Transform splits the 512 time samples into **`K = 257` frequency bins** spanning `0 Hz` to `8,000 Hz` (`31.25 Hz` spacing per bin):
$$X_t[k] = \sum_{n=0}^{511} x_t[n] w[n] e^{-j 2\pi k n / 512}, \quad P_t[k] = \text{Re}(X_t[k])^2 + \text{Im}(X_t[k])^2$$

### Step 3: Grouping 257 Bins into 32 Mel Auditory Bands
Human ears perceive pitch on a non-linear logarithmic scale (more sensitive to small changes at low speech frequencies than high frequencies). We combine the 257 FFT power bins into **`32` overlapping triangular Mel bands** (centered from bin `2 ≈ 62.5 Hz` up to bin `253 ≈ 7,906 Hz`):
$$E_{t,b} = \sum_{k=0}^{256} A_{b,k} \cdot P_t[k], \quad b \in \{0, 1, \dots, 31\}$$

We then take the base-10 logarithm (matching how human hearing perceives loudness in decibels) and standardize each band using the training dataset's precomputed mean $\mu_b$ and standard deviation $\sigma_b$:
$$u_{t,b} = \frac{\log_{10}(E_{t,b} + 10^{-6}) - \mu_b}{\sigma_b}$$

### Step 4: Giving the Network Short-Term Context (`96` Inputs)
Looking at just one 16 ms snapshot (`32` values) makes it hard to tell if energy is a spoken vowel or a random click. We stack the current frame (`t`) with the previous two frames (`t-1` and `t-2`), spanning `64 ms` of acoustic history:
$$x_t = \begin{bmatrix} u_t \\ u_{t-1} \\ u_{t-2} \end{bmatrix} \in \mathbb{R}^{96}$$

---

## 3. Neural Network Architecture (`2 Dense Layers` · `8,288 Parameters`)

This model is a compact **Multi-Layer Perceptron (MLP)** trained in TensorFlow/Keras ([`train_tinyml_model.py`](train_tinyml_model.py)):

```text
[96 Inputs: 3 frames × 32 Mel bands]
                 │
                 ▼  (Layer 1: 96 × 64 weights + 64 biases = 6,208 params)
     [64 Hidden Neurons · ReLU]
                 │
                 ▼  (Layer 2: 64 × 32 weights + 32 biases = 2,080 params)
     [32 Output Gains · Sigmoid]  ──► values smoothly clamped between 0.0 and 1.0
```

### What Each Layer Computes Mathematically
1. **Hidden Layer (64 neurons, ReLU activation):**
   Each neuron computes a weighted combination of the 96 input features and zeroes out negative values ($\text{ReLU}(z) = \max(0, z)$), extracting time-frequency patterns like "speech pitch harmonic vs. broadband noise":
   $$h_t = \max\big(0,\; W_1^T x_t + b_1\big), \quad W_1 \in \mathbb{R}^{96 \times 64},\; b_1 \in \mathbb{R}^{64}$$
2. **Output Layer (32 neurons, Sigmoid activation):**
   Produces 32 clean volume gains using the S-shaped Sigmoid curve $\sigma(z) = \frac{1}{1 + e^{-z}}$, guaranteeing every gain strictly lies inside $(0, 1)$:
   $$g_t = \sigma\big(W_2^T h_t + b_2\big), \quad W_2 \in \mathbb{R}^{64 \times 32},\; b_2 \in \mathbb{R}^{32}$$

* **Total Learnable Parameters:** `6,208 + 2,080 = 8,288` parameters (`8,192` matrix weights + `96` biases).

---

## 4. How the Model Learns (`Training Dataset`, `IRM Target` & `MSE Loss`)

To teach the network what "clean vs. noisy" sounds like without downloading large corpora, [`train_tinyml_model.py`](train_tinyml_model.py) synthesizes **5 minutes (300 seconds = 4,800,000 samples)** of paired training data:
* **Synthetic Speech:** Harmonic pulse trains (`110 Hz`, `135 Hz`, `160 Hz` pitch) shaped by speech formants (`650 Hz`, `1,200 Hz`, `2,500 Hz`) with syllabic amplitude envelopes and pauses.
* **Synthetic Noise:** `120 Hz` & `240 Hz` fan hum + white Gaussian background noise + Hann-windowed keyboard clicks.

Because we generated both signals cleanly before mixing them, we know the exact true speech energy $E^{\text{speech}}_{t,b}$ and noise energy $E^{\text{noise}}_{t,b}$ in every band. The target gain is the **Ideal Ratio Mask (IRM)**:
$$g_{t,b}^* = \sqrt{\frac{E^{\text{speech}}_{t,b}}{E^{\text{speech}}_{t,b} + E^{\text{noise}}_{t,b} + 10^{-6}}} \in [0, 1]$$
Training minimizes **Mean Squared Error (MSE)** between predicted gains $g_t$ and ideal gains $g_t^*$ over **15 epochs** using the Adam optimizer (`85% train / 15% validation`):
$$\mathcal{L}_{\text{MSE}} = \frac{1}{32}\sum_{b=0}^{31}\left(g_{t,b} - g_{t,b}^*\right)^2$$

---

## 5. INT8 Quantization & Reconstruction

Storing `8,192` weights as 32-bit floats takes `32.8 KB`, nearly consuming the RA6E2's entire `40 KB` SRAM. We apply **Symmetric INT8 Quantization** to shrink matrices by **4×** (`8.2 KB` total):
$$s = \frac{\max(|W|)}{127}, \qquad Q = \text{clip}\left(\text{round}\left(\frac{W}{s}\right), -128, 127\right) \in \mathbb{Z}$$
During MCU inference, weights are dequantized on the fly using $W \approx s \cdot Q$ (with exported scales `SCALE_W1 = 0.00637961f` and `SCALE_W2 = 0.00415508f` in [`tinyml_weights_int8.h`](tinyml_weights_int8.h)), while biases `B1`/`B2` and normalization tables `FEAT_MEAN`/`FEAT_INV_STD` stay as 32-bit floats.

Finally, the 32 predicted gains are linearly interpolated back across the `257` FFT bins ($M_t[k]$), multiplied onto the original complex spectrum ($Y_t[k] = M_t[k] X_t[k]$, conserving vocal phase), inverted by a **512-pt IFFT**, and stitched seamlessly with **Normalized Overlap-Add (OLA)**:
$$\hat{s}[m] = \frac{\sum_t w[m-tH] \cdot \text{IFFT}(M_t X_t)[m-tH]}{\sum_t w^2[m-tH]}$$

---

## 6. Files in This Folder

* **[`train_tinyml_model.py`](train_tinyml_model.py):** Complete Keras training, feature extraction, and INT8 header export script.
* **[`tinyml_weights_int8.h`](tinyml_weights_int8.h):** The generated C header output (`52,198 bytes`) consumed directly by the RA6E2 firmware.

