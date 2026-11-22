#include "tinyml_enhancer.h"
#include "tinyml_fft.h"
#include "tinyml_weights_int8.h"
#include <math.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define TINYML_FRAME_SIZE   512
#define TINYML_NUM_BANDS    32
#define TINYML_NUM_CONTEXT  3

/* Mel filterbank center bins (16 kHz, 512 FFT) */
static const int s_mel_centers[TINYML_NUM_BANDS] = {
    2, 4, 6, 8, 11, 14, 17, 20, 23, 27, 31, 35, 40, 45, 50, 56,
    63, 70, 77, 85, 94, 104, 114, 125, 137, 150, 164, 179, 195, 213, 232, 253
};

/* Precomputed tables */
static float s_hann_win[TINYML_FRAME_SIZE];
static float s_inv_denom[TINYML_HOP_SIZE];
static int   s_initialized = 0;

/* Streaming state buffers */
static float s_in_history[TINYML_FRAME_SIZE];
static float s_ola_accum[TINYML_FRAME_SIZE];
static float s_context[TINYML_NUM_CONTEXT][TINYML_NUM_BANDS]; /* [0]=t, [1]=t-1, [2]=t-2 */
static int   s_frame_count = 0;

void tinyml_enhancer_init(void)
{
    if (s_initialized)
    {
        return;
    }

    tinyml_fft_init();

    /* Precompute periodic Hann window: 0.5 * (1 - cos(2*pi*n / 512)) */
    for (int n = 0; n < TINYML_FRAME_SIZE; n++)
    {
        double theta = 2.0 * M_PI * (double)n / (double)TINYML_FRAME_SIZE;
        s_hann_win[n] = (float)(0.5 * (1.0 - cos(theta)));
    }

    /* Precompute inverse OLA normalization denominator for 50% overlap:
     * D[n] = win[n]^2 + win[n + 256]^2
     */
    for (int n = 0; n < TINYML_HOP_SIZE; n++)
    {
        float w1 = s_hann_win[n];
        float w2 = s_hann_win[n + TINYML_HOP_SIZE];
        float d = (w1 * w1) + (w2 * w2);
        s_inv_denom[n] = (d > 1e-8f) ? (1.0f / d) : 1.0f;
    }

    tinyml_enhancer_reset();
    s_initialized = 1;
}

void tinyml_enhancer_reset(void)
{
    memset(s_in_history, 0, sizeof(s_in_history));
    memset(s_ola_accum, 0, sizeof(s_ola_accum));
    memset(s_context, 0, sizeof(s_context));
    s_frame_count = 0;
}

/**
 * @brief Forward inference pass through the quantized MLP.
 *
 * Computes:
 *   h = ReLU( SCALE_W1 * (W1_INT8^T * x) + B1 )
 *   g = Sigmoid( SCALE_W2 * (W2_INT8^T * h) + B2 )
 */
static void tinyml_mlp_forward(const float *x_96, float *out_gains_32)
{
    float hidden[MODEL_HIDDEN_DIM];

    /* Layer 1: 96 inputs -> 64 hidden neurons (ReLU activation) */
    for (int j = 0; j < MODEL_HIDDEN_DIM; j++)
    {
        float sum = B1[j];
        for (int i = 0; i < MODEL_INPUT_DIM; i++)
        {
            sum += x_96[i] * ((float)W1_INT8[i][j] * SCALE_W1);
        }
        hidden[j] = (sum > 0.0f) ? sum : 0.0f;
    }

    /* Layer 2: 64 hidden -> 32 band gains (Sigmoid activation) */
    for (int k = 0; k < MODEL_OUTPUT_DIM; k++)
    {
        float sum = B2[k];
        for (int j = 0; j < MODEL_HIDDEN_DIM; j++)
        {
            sum += hidden[j] * ((float)W2_INT8[j][k] * SCALE_W2);
        }
        /* Sigmoid: 1 / (1 + exp(-sum)) */
        out_gains_32[k] = 1.0f / (1.0f + expf(-sum));
    }
}

size_t tinyml_enhancer_process_hop(const int16_t *in_pcm256, int16_t *out_pcm256)
{
    if (!s_initialized)
    {
        tinyml_enhancer_init();
    }

    if (in_pcm256 == NULL || out_pcm256 == NULL)
    {
        return 0;
    }

    /* 1. Shift input history and append 256 new samples */
    memmove(&s_in_history[0], &s_in_history[TINYML_HOP_SIZE], TINYML_HOP_SIZE * sizeof(float));
    for (int i = 0; i < TINYML_HOP_SIZE; i++)
    {
        s_in_history[TINYML_HOP_SIZE + i] = (float)in_pcm256[i];
    }

    /* 2. Apply Hann analysis window */
    float windowed_in[TINYML_FRAME_SIZE];
    for (int i = 0; i < TINYML_FRAME_SIZE; i++)
    {
        windowed_in[i] = s_in_history[i] * s_hann_win[i];
    }

    /* 3. 512-point Real FFT -> 257 complex bins */
    float X_re[TINYML_NUM_BINS];
    float X_im[TINYML_NUM_BINS];
    tinyml_rfft_512(windowed_in, X_re, X_im);

    /* 4. Power spectrum and 32-band triangular filterbank log-energies */
    float band_energies[TINYML_NUM_BANDS];
    memset(band_energies, 0, sizeof(band_energies));

    for (int k = 0; k < TINYML_NUM_BINS; k++)
    {
        float p = (X_re[k] * X_re[k]) + (X_im[k] * X_im[k]);

        if (k <= s_mel_centers[0])
        {
            band_energies[0] += p;
        }
        else if (k >= s_mel_centers[TINYML_NUM_BANDS - 1])
        {
            band_energies[TINYML_NUM_BANDS - 1] += p;
        }
        else
        {
            for (int b = 1; b < TINYML_NUM_BANDS; b++)
            {
                if (k <= s_mel_centers[b])
                {
                    int c_prev = s_mel_centers[b - 1];
                    int c_curr = s_mel_centers[b];
                    float alpha = (float)(k - c_prev) / (float)(c_curr - c_prev);
                    band_energies[b - 1] += (1.0f - alpha) * p;
                    band_energies[b]     += alpha * p;
                    break;
                }
            }
        }
    }

    /* 5. Log compression and feature normalization */
    float current_feat[TINYML_NUM_BANDS];
    for (int b = 0; b < TINYML_NUM_BANDS; b++)
    {
        float log_e = log10f(band_energies[b] + 1e-6f);
        current_feat[b] = (log_e - FEAT_MEAN[b]) * FEAT_INV_STD[b];
    }

    /* 6. Context update: [t, t-1, t-2] */
    if (s_frame_count == 0)
    {
        /* Warmup: replicate current features to past context */
        memcpy(s_context[0], current_feat, sizeof(current_feat));
        memcpy(s_context[1], current_feat, sizeof(current_feat));
        memcpy(s_context[2], current_feat, sizeof(current_feat));
    }
    else
    {
        /* Shift past frames */
        memcpy(s_context[2], s_context[1], sizeof(s_context[2]));
        memcpy(s_context[1], s_context[0], sizeof(s_context[1]));
        memcpy(s_context[0], current_feat, sizeof(s_context[0]));
    }
    s_frame_count++;

    /* Assemble 96-element input vector */
    float x_96[MODEL_INPUT_DIM];
    memcpy(&x_96[0],  s_context[0], TINYML_NUM_BANDS * sizeof(float)); /* Frame t   */
    memcpy(&x_96[32], s_context[1], TINYML_NUM_BANDS * sizeof(float)); /* Frame t-1 */
    memcpy(&x_96[64], s_context[2], TINYML_NUM_BANDS * sizeof(float)); /* Frame t-2 */

    /* 7. Neural network forward inference */
    float band_gains[TINYML_NUM_BANDS];
    tinyml_mlp_forward(x_96, band_gains);

    /* 8. Piecewise linear interpolation of 32 gains to 257 frequency bins */
    float bin_gains[TINYML_NUM_BINS];
    for (int k = 0; k <= s_mel_centers[0]; k++)
    {
        bin_gains[k] = band_gains[0];
    }
    for (int b = 1; b < TINYML_NUM_BANDS; b++)
    {
        int c_prev = s_mel_centers[b - 1];
        int c_curr = s_mel_centers[b];
        float g_prev = band_gains[b - 1];
        float g_curr = band_gains[b];
        float inv_span = 1.0f / (float)(c_curr - c_prev);
        for (int k = c_prev; k <= c_curr; k++)
        {
            float alpha = (float)(k - c_prev) * inv_span;
            bin_gains[k] = g_prev + alpha * (g_curr - g_prev);
        }
    }
    for (int k = s_mel_centers[TINYML_NUM_BANDS - 1]; k < TINYML_NUM_BINS; k++)
    {
        bin_gains[k] = band_gains[TINYML_NUM_BANDS - 1];
    }

    /* 9. Apply spectral gains: Y[k] = X[k] * G[k] */
    for (int k = 0; k < TINYML_NUM_BINS; k++)
    {
        float g = bin_gains[k];
        X_re[k] *= g;
        X_im[k] *= g;
    }

    /* 10. 512-point Inverse Real FFT -> time domain synthesis frame */
    float synth_time[TINYML_FRAME_SIZE];
    tinyml_irfft_512(X_re, X_im, synth_time);

    /* 11. Synthesis Hann windowing and Overlap-Add accumulation */
    for (int i = 0; i < TINYML_FRAME_SIZE; i++)
    {
        s_ola_accum[i] += synth_time[i] * s_hann_win[i];
    }

    /* 12. Normalize reconstructed hop, clip to Q15, and output 256 samples */
    for (int i = 0; i < TINYML_HOP_SIZE; i++)
    {
        float sample = s_ola_accum[i] * s_inv_denom[i];

        /* Saturated Q15 range clipping [-32768, +32767] */
        if (sample > 32767.0f)
        {
            sample = 32767.0f;
        }
        else if (sample < -32768.0f)
        {
            sample = -32768.0f;
        }

        out_pcm256[i] = (int16_t)lrintf(sample);
    }

    /* 13. Shift overlap-add accumulator by 256 samples */
    memmove(&s_ola_accum[0], &s_ola_accum[TINYML_HOP_SIZE], TINYML_HOP_SIZE * sizeof(float));
    memset(&s_ola_accum[TINYML_HOP_SIZE], 0, TINYML_HOP_SIZE * sizeof(float));

    return TINYML_HOP_SIZE;
}
