/**
 * @file fir_filter.c
 * @brief Standalone, portable C99 Q1.15 FIR Low-Pass Filter implementation.
 *
 * Implements a circular history buffer and exact bit-accurate Q1.15 convolution:
 *   - Accumulator: int64_t to prevent any intermediate overflow across 129 taps.
 *   - Rounding: Add 16384 (2^14), arithmetic shift right by 15 (ties away from zero).
 *   - Saturation: Clamped strictly to [-32768, 32767].
 */

#include "fir_filter.h"

/* Static circular history buffer */
static int16_t s_history[FIR_NUM_TAPS];
static uint16_t s_head = 0;

void fir_filter_init(void)
{
    fir_filter_reset();
}

void fir_filter_reset(void)
{
    for (uint16_t i = 0; i < FIR_NUM_TAPS; i++)
    {
        s_history[i] = 0;
    }
    s_head = 0;
}

uint16_t fir_filter_get_delay_samples(void)
{
    return (uint16_t)FIR_GROUP_DELAY;
}

int16_t fir_filter_process_sample(int16_t x)
{
    /* Insert new sample at current head */
    s_history[s_head] = x;

    /* 64-bit wide accumulator to prevent intermediate overflow */
    int64_t acc = 0;

    /* Circular backward traversal through history */
    uint16_t idx = s_head;
    for (uint16_t k = 0; k < FIR_NUM_TAPS; k++)
    {
        acc += (int64_t)fir_coeffs_q15[k] * (int64_t)s_history[idx];
        if (idx == 0)
        {
            idx = FIR_NUM_TAPS - 1;
        }
        else
        {
            idx--;
        }
    }

    /* Advance head modulo FIR_NUM_TAPS for next sample */
    s_head++;
    if (s_head >= FIR_NUM_TAPS)
    {
        s_head = 0;
    }

    /* Bit-exact rounding: round to nearest, ties away from zero */
    int64_t sign = (acc >= 0) ? 1 : -1;
    int64_t abs_acc = (acc >= 0) ? acc : -acc;
    int64_t rounded = sign * ((abs_acc + 16384) >> 15);

    /* Saturation clamp to 16-bit signed range [-32768, 32767] */
    if (rounded > 32767)
    {
        rounded = 32767;
    }
    else if (rounded < -32768)
    {
        rounded = -32768;
    }

    return (int16_t)rounded;
}

size_t fir_filter_process_block(const int16_t *in, int16_t *out, size_t num_samples)
{
    if (in == NULL || out == NULL || num_samples == 0)
    {
        return 0;
    }

    for (size_t i = 0; i < num_samples; i++)
    {
        out[i] = fir_filter_process_sample(in[i]);
    }

    return num_samples;
}

