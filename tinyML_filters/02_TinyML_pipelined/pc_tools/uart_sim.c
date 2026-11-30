#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>

#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#include <windows.h>
#else
#include <time.h>
#endif

/* Native stdin/stdout transport for testing the same C protocol and DSP. */
#include "tinyml_enhancer.h"
#include "uart_protocol.h"

static void sim_uart_tx(const uint8_t *data, size_t len)
{
    if (len > 0 && data != NULL)
    {
        fwrite(data, 1, len, stdout);
        fflush(stdout);
    }
}

static uint32_t sim_get_timestamp_ns(void)
{
#ifdef _WIN32
    static LARGE_INTEGER freq = {0};
    if (freq.QuadPart == 0)
    {
        QueryPerformanceFrequency(&freq);
    }
    LARGE_INTEGER now;
    QueryPerformanceCounter(&now);
    uint64_t seconds = (uint64_t)(now.QuadPart / freq.QuadPart);
    uint64_t remainder = (uint64_t)(now.QuadPart % freq.QuadPart);
    return (uint32_t)(seconds * 1000000000ULL + remainder * 1000000000ULL / (uint64_t)freq.QuadPart);
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)((uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec);
#endif
}

int main(void)
{
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif

    tinyml_enhancer_init();
    uart_proto_init(sim_uart_tx, sim_get_timestamp_ns);

    int ch;
    while ((ch = getchar()) != EOF)
    {
        uart_proto_feed_byte((uint8_t)ch);
    }

    return 0;
}
