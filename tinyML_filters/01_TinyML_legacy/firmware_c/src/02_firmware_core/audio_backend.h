#ifndef AUDIO_BACKEND_H_
#define AUDIO_BACKEND_H_

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum
{
    BACKEND_MODE_BYPASS             = 0,
    BACKEND_MODE_FIR                = 1,
    BACKEND_MODE_CLASSICAL_SPECTRAL = 2,
    BACKEND_MODE_TINYML             = 3,
    BACKEND_MODE_FIR_TINYML         = 4
} audio_backend_mode_t;

int audio_backend_reset(uint8_t mode);
uint8_t audio_backend_get_mode(void);
size_t audio_backend_process(const int16_t *in, int16_t *out, size_t sample_count);

#ifdef __cplusplus
}
#endif

#endif /* AUDIO_BACKEND_H_ */

