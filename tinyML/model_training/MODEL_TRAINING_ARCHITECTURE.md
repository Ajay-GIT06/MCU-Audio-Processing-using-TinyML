# TinyML Model Architecture & Training Overview

This folder contains the offline training script, model architecture details, and generated INT8 quantized header files for the TinyML speech enhancement engine.

---

## 1. Neural Network Architecture

The speech enhancement model is a lightweight **Multi-Layer Perceptron (MLP)** designed specifically for low-memory, real-time microcontroller inference:

* **Input Layer (96 features):**
  * Takes 3 consecutive frames of 32-band Mel log-energies: current frame ($t$), previous frame ($t-1$), and two frames back ($t-2$).
  * Providing 3 frames ($48\text{ ms}$ total acoustic history) gives the model temporal context so it can tell speech formants apart from sudden noise bursts.
* **Hidden Layer 1 (64 neurons):**
  * Fully connected with **ReLU** activation: $h_1 = \max(0, W_1 \cdot x + b_1)$.
  * Extracts nonlinear acoustic patterns across the 32 Mel bands.
* **Output Layer (32 neurons):**
  * Fully connected with **Sigmoid** activation: $g = \frac{1}{1 + e^{-(W_2 \cdot h_1 + b_2)}}$.
  * Outputs 32 real numbers between $0.0$ and $1.0$, representing the predicted **Ideal Ratio Mask (IRM)** for each Mel frequency band.
* **Total Parameters:** **8,288 parameters** ($96 \times 64 + 64 + 64 \times 32 + 32$), requiring only **$\approx 8.2\text{ KB}$** of memory once quantized.

---

## 2. Mathematical Foundations (High-Level)

### 2.1 Feature Extraction & Causal Context
1. **Short-Time Fourier Transform (STFT):** Incoming 16 kHz audio is windowed using a 512-point Hann window, producing 257 complex frequency bins ($0\text{ Hz}$ to $8\text{ kHz}$).
2. **Mel Filterbank Energy:** The 257 FFT power bins are mapped into 32 triangular Mel bands covering human hearing frequencies:
   $$E_m = \sum_{k=0}^{256} W_{m,k} \cdot |X[k]|^2, \quad m \in \{0, \dots, 31\}$$
3. **Log Compression & Standardization:** Energy values are converted to a logarithmic scale and standardized using dataset mean ($\mu$) and standard deviation ($\sigma$):
   $$\text{feat}_m = \frac{\log_{10}(E_m + 10^{-6}) - \mu_m}{\sigma_m}$$
4. **Causal Context Vector:** Concatenates 3 consecutive frames:
   $$x_t = [\text{feat}_t, \text{feat}_{t-1}, \text{feat}_{t-2}] \in \mathbb{R}^{96}$$

### 2.2 Training Target: Ideal Ratio Mask (IRM)
The model is trained using Mean Squared Error (MSE) loss against the mathematical ground-truth Ideal Ratio Mask:
$$g_m^* = \sqrt{\frac{E_m^{\text{speech}}}{E_m^{\text{speech}} + E_m^{\text{noise}} + 10^{-6}}} \in [0.0, 1.0]$$
* When speech dominates a band: $g_m^* \approx 1.0$ (let voice pass unmuted).
* When noise dominates a band (e.g. pauses between words): $g_m^* \to 0.0$ (suppress noise).

### 2.3 INT8 Symmetric Quantization
To run efficiently on the ARM Cortex-M33 with minimal memory and no floating-point emulation:
* Floating-point weights ($W \in \mathbb{R}$) are mapped into 8-bit signed integers ($W_{\text{INT8}} \in [-128, 127]$):
  $$\text{scale} = \frac{\max(|W|)}{127}, \quad W_{\text{INT8}} = \text{clip}\left(\text{round}\left(\frac{W}{\text{scale}}\right), -128, 127\right)$$
* During MCU inference, the matrix multiplications execute as fast 32-bit integer dot products, and the result is scaled back by the single precomputed layer scale factor.

---

## 3. Training Script & Generated Outputs

### Training Script
* **File:** [`train_tinyml_model.py`](train_tinyml_model.py)
* **What it does:**
  1. Synthesizes a representative 5-minute training corpus of speech (fundamental pitches and formants) mixed with real-world in-band noise (fan drone, mechanical keyboard clatter, Gaussian noise).
  2. Extracts STFT features and computes ground-truth IRM target masks.
  3. Trains the Keras MLP model for 15 epochs using the Adam optimizer.
  4. Quantizes the trained weights to INT8 and automatically generates the C header file.

### Generated Outputs
* **C Header File:** [`tinyml_weights_int8.h`](tinyml_weights_int8.h)
  * Contains the exported C arrays:
    * `W1_INT8[96][64]`: Layer 1 quantized weights.
    * `B1[64]`: Layer 1 bias vector.
    * `W2_INT8[64][32]`: Layer 2 quantized weights.
    * `B2[32]`: Layer 2 bias vector.
    * `FEAT_MEAN[32]` and `FEAT_INV_STD[32]`: Precomputed feature normalization constants.
    * `SCALE_W1` and `SCALE_W2`: Dequantization scale factors.
* **Training Log:** [`colab_training_output.log`](colab_training_output.log)
  * Full console output from the training run showing parameter summary, epoch losses (loss dropping from 0.0412 to 0.0077), and quantization scales.

