#ifndef TINYML_ENHANCER_H_
#define TINYML_ENHANCER_H_

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define TINYML_HOP_SIZE 256

void tinyml_enhancer_init(void);
void tinyml_enhancer_reset(void);
size_t tinyml_enhancer_process_hop(const int16_t *in_pcm256, int16_t *out_pcm256);

#ifdef __cplusplus
}
#endif

#endif /* TINYML_ENHANCER_H_ */

