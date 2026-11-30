#include "tinyml_fft.h"
#include <stdint.h>
#include <math.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static uint16_t s_bitrev[TINYML_FFT_SIZE];
static float    s_twiddle_re[TINYML_FFT_SIZE / 2];
static float    s_twiddle_im[TINYML_FFT_SIZE / 2];
static int      s_initialized = 0;

void tinyml_fft_init(void)
{
    if (s_initialized) return;

    /* Precompute bit-reversal table for N=512 */
    for (uint16_t i = 0; i < TINYML_FFT_SIZE; i++)
    {
        uint16_t rev = 0;
        uint16_t temp = i;
        for (int b = 0; b < 9; b++)
        {
            rev = (rev << 1) | (temp & 1U);
            temp >>= 1;
        }
        s_bitrev[i] = rev;
    }

    /* Precompute twiddle factors: exp(-j * 2 * pi * k / 512) */
    for (int k = 0; k < TINYML_FFT_SIZE / 2; k++)
    {
        double theta = -2.0 * M_PI * (double)k / (double)TINYML_FFT_SIZE;
        s_twiddle_re[k] = (float)cos(theta);
        s_twiddle_im[k] = (float)sin(theta);
    }

    s_initialized = 1;
}

static void radix2_dit_fft(float *xr, float *xi)
{
    /* 1. Bit-reversal permutation */
    for (uint16_t i = 0; i < TINYML_FFT_SIZE; i++)
    {
        uint16_t j = s_bitrev[i];
        if (i < j)
        {
            float tr = xr[i]; xr[i] = xr[j]; xr[j] = tr;
            float ti = xi[i]; xi[i] = xi[j]; xi[j] = ti;
        }
    }

    /* 2. Cooley-Tukey butterfly stages */
    int step = 2;
    while (step <= TINYML_FFT_SIZE)
    {
        int half = step >> 1;
        int twiddle_stride = TINYML_FFT_SIZE / step;

        for (int m = 0; m < half; m++)
        {
            int tw_idx = m * twiddle_stride;
            float wr = s_twiddle_re[tw_idx];
            float wi = s_twiddle_im[tw_idx];

            for (int i = m; i < TINYML_FFT_SIZE; i += step)
            {
                int pair = i + half;
                float tr = wr * xr[pair] - wi * xi[pair];
                float ti = wr * xi[pair] + wi * xr[pair];

                xr[pair] = xr[i] - tr;
                xi[pair] = xi[i] - ti;
                xr[i] += tr;
                xi[i] += ti;
            }
        }
        step <<= 1;
    }
}

void tinyml_rfft_512(const float *real_in, float *out_re, float *out_im)
{
    if (!s_initialized) tinyml_fft_init();

    float xr[TINYML_FFT_SIZE];
    float xi[TINYML_FFT_SIZE];

    memcpy(xr, real_in, TINYML_FFT_SIZE * sizeof(float));
    memset(xi, 0, TINYML_FFT_SIZE * sizeof(float));

    radix2_dit_fft(xr, xi);

    /* Real FFT produces conjugate symmetric spectrum; copy first 257 bins */
    memcpy(out_re, xr, TINYML_NUM_BINS * sizeof(float));
    memcpy(out_im, xi, TINYML_NUM_BINS * sizeof(float));
}

void tinyml_irfft_512(const float *in_re, const float *in_im, float *real_out)
{
    if (!s_initialized) tinyml_fft_init();

    float xr[TINYML_FFT_SIZE];
    float xi[TINYML_FFT_SIZE];

    /* Unpack into full 512 complex array with complex conjugation for inverse FFT */
    for (int k = 0; k < TINYML_NUM_BINS; k++)
    {
        xr[k] = in_re[k];
        xi[k] = -in_im[k]; /* Conjugate */
    }
    for (int k = 1; k < TINYML_FFT_SIZE / 2; k++)
    {
        xr[TINYML_FFT_SIZE - k] = in_re[k];
        xi[TINYML_FFT_SIZE - k] = in_im[k]; /* Negative of -in_im = +in_im */
    }

    radix2_dit_fft(xr, xi);

    /* Divide by N=512 to complete IFFT */
    const float inv_N = 1.0f / (float)TINYML_FFT_SIZE;
    for (int i = 0; i < TINYML_FFT_SIZE; i++)
    {
        real_out[i] = xr[i] * inv_N;
    }
}
