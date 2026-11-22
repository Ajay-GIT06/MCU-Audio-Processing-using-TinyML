/**
 * @file src/ra6e2_baremetal_main.c
 * @brief Pure Bare-Metal C Application Driver for Renesas RA6E2 (Quick-Connect / FPB-RA6E2).
 *        Polling-mode SCI0 (P410 RXD0 / P411 TXD0) -> On-Board J-Link VCOM.
 */

#include "bsp_api.h"
#include "02_firmware_core/fir_filter.h"
#include "02_firmware_core/tinyml_enhancer.h"
#include "02_firmware_core/uart_protocol.h"
#include <stdbool.h>
#include <stddef.h>

/* SCI0 Register Bitmasks */
#define SCI_SCR_TE       (1U << 5)
#define SCI_SCR_RE       (1U << 4)
#define SCI_SSR_TDRE     (1U << 7)
#define SCI_SSR_RDRF     (1U << 6)
#define SCI_SSR_ORER     (1U << 5)
#define SCI_SSR_FER      (1U << 4)
#define SCI_SSR_PER      (1U << 3)
#define SCI_SEMR_NFEN    (1U << 5)

/* Keep empty ISR symbols so ra_gen/vector_data.c still links cleanly */
void sci9_rxi_isr(void) {}
void sci9_txi_isr(void) {}
void ra6e2_baremetal_app(void);

/* =============================================================================
 * 1. ARM CORTEX-M33 DWT CYCLE COUNTER
 * ============================================================================= */
static inline void dwt_cycle_counter_init(void)
{
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}

static inline uint32_t dwt_get_cycles(void)
{
    return DWT->CYCCNT;
}

/* =============================================================================
 * 2. BARE-METAL SCI0 INITIALIZATION (NO INTERRUPTS)
 * ============================================================================= */
static void ra6e2_sci0_init(uint32_t baud)
{
    /* 1. Un-gate SCI0 peripheral clock (MSTPCRB bit 31 = 0) */
    R_MSTP->MSTPCRB_b.MSTPB31 = 0;

    /* 2. Unlock Pin Function Select (PFS) write-protection */
    R_PMISC->PWPR = 0x00U; /* Clear B0WI */
    R_PMISC->PWPR = 0x40U; /* Set PFSWE */

    /* Configure P410 (RXD0) and P411 (TXD0) for SCI0 (PSEL = 0x04, PMR = 1) */
    R_PFS->PORT[4].PIN[10].PmnPFS = (0x04UL << 24) | (1UL << 16);
    R_PFS->PORT[4].PIN[11].PmnPFS = (0x04UL << 24) | (1UL << 16);

    /* Re-lock PFS write-protection */
    R_PMISC->PWPR = 0x80U;

    /* 3. Configure SCI0 for 8N1 Asynchronous UART (Polling: no RIE/TIE) */
    R_SCI0->SCR  = 0x00U;
    R_SCI0->SMR  = 0x00U;          /* Async, 8-bit, no parity, 1 stop, PCLK/1 */
    R_SCI0->SEMR = SCI_SEMR_NFEN;  /* Enable digital noise filter */
    R_SCI0->BRR  = (baud >= 460800U) ? 6U : 26U; /* PCLKB = 50 MHz */

    for (volatile int i = 0; i < 2000; i++)
    {
        __NOP();
    }

    R_SCI0->SSR = 0x00U;
    R_SCI0->SCR = SCI_SCR_TE | SCI_SCR_RE;
}

/* =============================================================================
 * 3. POLLING UART TRANSMIT CALLBACK
 * ============================================================================= */
static void mcu_uart_tx_bytes(const uint8_t *data, size_t len)
{
    if (data == NULL || len == 0) return;

    for (size_t i = 0; i < len; i++)
    {
        while (!(R_SCI0->SSR & SCI_SSR_TDRE))
        {
            __NOP();
        }
        R_SCI0->TDR = data[i];
    }
}

/* =============================================================================
 * 4. BARE-METAL APPLICATION ENTRY POINT
 * ============================================================================= */
void ra6e2_baremetal_app(void)
{
    dwt_cycle_counter_init();
    ra6e2_sci0_init(115200);

    fir_filter_init();
    tinyml_enhancer_init();
    uart_proto_init(mcu_uart_tx_bytes, dwt_get_cycles);

    while (1)
    {
        uint8_t ssr = R_SCI0->SSR;
        if (ssr & (SCI_SSR_ORER | SCI_SSR_FER | SCI_SSR_PER))
        {
            R_SCI0->SSR &= (uint8_t)~(SCI_SSR_ORER | SCI_SSR_FER | SCI_SSR_PER);
        }
        if (ssr & SCI_SSR_RDRF)
        {
            uint8_t byte = R_SCI0->RDR;
            uart_proto_feed_byte(byte);
        }
    }
}
