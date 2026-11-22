#include "audio_backend.h"
#include "fir_filter.h"
#include "tinyml_enhancer.h"
#include <string.h>

static uint8_t s_active_mode = BACKEND_MODE_FIR;

int audio_backend_reset(uint8_t mode)
{
    switch (mode)
    {
        case BACKEND_MODE_BYPASS:
            s_active_mode = BACKEND_MODE_BYPASS;
            return 0;

        case BACKEND_MODE_FIR:
            s_active_mode = BACKEND_MODE_FIR;
            fir_filter_reset();
            return 0;

        case BACKEND_MODE_CLASSICAL_SPECTRAL:
            s_active_mode = BACKEND_MODE_CLASSICAL_SPECTRAL;
            return -1; /* Not yet configured */

        case BACKEND_MODE_TINYML:
            s_active_mode = BACKEND_MODE_TINYML;
            tinyml_enhancer_reset();
            return 0;

        case BACKEND_MODE_FIR_TINYML:
            s_active_mode = BACKEND_MODE_FIR_TINYML;
            fir_filter_reset();
            tinyml_enhancer_reset();
            return 0;

        default:
            return -1;
    }
}

uint8_t audio_backend_get_mode(void)
{
    return s_active_mode;
}

size_t audio_backend_process(const int16_t *in, int16_t *out, size_t sample_count)
{
    if (in == NULL || out == NULL || sample_count == 0)
    {
        return 0;
    }

    switch (s_active_mode)
    {
        case BACKEND_MODE_BYPASS:
            memcpy(out, in, sample_count * sizeof(int16_t));
            return sample_count;

        case BACKEND_MODE_FIR:
            return fir_filter_process_block(in, out, sample_count);

        case BACKEND_MODE_TINYML:
            return tinyml_enhancer_process_hop(in, out);

        case BACKEND_MODE_FIR_TINYML:
        {
            int16_t temp_pcm[TINYML_HOP_SIZE];
            size_t n_fir = fir_filter_process_block(in, temp_pcm, sample_count);
            if (n_fir != sample_count)
            {
                return 0;
            }
            return tinyml_enhancer_process_hop(temp_pcm, out);
        }

        default:
            return 0;
    }
}
