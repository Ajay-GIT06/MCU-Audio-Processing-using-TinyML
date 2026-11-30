/**
 * @file src/ra6e2_baremetal_main.c
 * @brief Pure Bare-Metal C Application Driver for Renesas RA6E2 (QuickConnect BGK-RA6E2).
 *        Interrupt-driven SCI0 (P410 RXD0 / P411 TXD0) -> On-Board J-Link VCOM.
 */

#include "bsp_api.h"
#include "vector_data.h"
#include "02_firmware_core/tinyml_enhancer.h"
#include "02_firmware_core/uart_protocol.h"
#include <stdbool.h>
#include <string.h>
#include <stddef.h>

/* SCI0 Register Bitmasks */
#define SCI_SCR_RIE      (1U << 6)
#define SCI_SCR_TE       (1U << 5)
#define SCI_SCR_RE       (1U << 4)
#define SCI_SSR_ORER     (1U << 5)
#define SCI_SSR_FER      (1U << 4)
#define SCI_SSR_PER      (1U << 3)
#define SCI_SEMR_NFEN    (1U << 5)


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
 * 2. SCI0 INITIALIZATION
 * ============================================================================= */
static void ra6e2_sci0_init(void)
{
    /* 1. Un-gate SCI0 peripheral clock (MSTPCRB bit 31 = 0) */
    R_MSTP->MSTPCRB_b.MSTPB31 = 0;

    /* 2. Unlock Pin Function Select (PFS) write-protection */
    R_PMISC->PWPR = 0x00U; /* Clear B0WI */
    R_PMISC->PWPR = 0x40U; /* Set PFSWE */

    /* The BGK template can leave SCI0 mapped to P100/P101 after warm-start.
     * Release just those alternate SCI functions before selecting P410/P411.
     * Preserve pins already assigned to IIC or another peripheral. */
    for (unsigned pin = 0; pin < 2U; ++pin)
    {
        if (R_PFS->PORT[1].PIN[pin].PmnPFS_b.PSEL == 0x04U)
        {
            R_PFS->PORT[1].PIN[pin].PmnPFS_b.PMR = 0U;
            R_PFS->PORT[1].PIN[pin].PmnPFS = 0U;
        }
    }

    /* Configure P410 (RXD0) and P411 (TXD0) for SCI0 (PSEL = 0x04, PMR = 1) */
    R_PFS->PORT[4].PIN[10].PmnPFS = (0x04UL << 24) | (1UL << 16);
    R_PFS->PORT[4].PIN[11].PmnPFS = (0x04UL << 24) | (1UL << 16);

    /* Re-lock PFS write-protection */
    R_PMISC->PWPR = 0x80U;

    /* 3. Configure SCI0 for 8N1 Asynchronous UART (RX/TX interrupts enabled below) */
    R_SCI0->SCR  = 0x00U;
    R_SCI0->SMR  = 0x00U;          /* Async, 8-bit, no parity, 1 stop, PCLK/1 */
    R_SCI0->SEMR = SCI_SEMR_NFEN;
    R_SCI0->BRR  = 26U; /* RA6E2 SCI0 uses PCLKA: 100 MHz / (32 * 27) = 115741 baud */

    for (volatile int i = 0; i < 2000; i++)
    {
        __NOP();
    }

    R_SCI0->SSR = 0x00U;
    /* Arm reception only after the IRQ handlers and the idle line are ready. */
}

/* RX has one ISR producer and one foreground consumer. 2047 usable bytes
 * can absorb both full 530-byte requests while the CPU runs one inference. */
#define RX_MASK 2047U
static uint8_t rx_ring[RX_MASK + 1U];
static volatile unsigned rx_head, rx_tail;
static volatile bool link_fault;
static volatile bool received_byte;
static volatile bool waiting_for_idle = true;
static volatile uint32_t startup_framing_errors;
static volatile uint8_t last_error_ssr;

/* At 8N1 an idle line is high. Wait at least one character time before
 * enabling RX. Requiring continuous high also avoids rearming into a break. */
static void arm_on_idle_line(void)
{
    uint32_t since = DWT->CYCCNT;
    const uint32_t character_cycles = (SystemCoreClock + 11519U) / 11520U;
    while ((uint32_t)(DWT->CYCCNT - since) < character_cycles)
    {
        if (!R_PFS->PORT[4].PIN[10].PmnPFS_b.PIDR)
            since = DWT->CYCCNT;
    }
    waiting_for_idle = false;
    R_SCI0->SCR = SCI_SCR_TE | SCI_SCR_RE | SCI_SCR_RIE;
}

/* Two outgoing frame slots. Foreground publishes only complete copies; the
 * TX interrupt owns the current offset and releases a slot after its last byte. */
typedef struct {
    uint8_t data[UART_MAX_PACKET_BYTES];
    size_t length;
} tx_slot_t;
static tx_slot_t tx_slots[2];
static volatile unsigned tx_written, tx_read;
static volatile size_t tx_offset;
static volatile unsigned tx_primes, tx_irq_entries;

void pipeline_rx_isr(void)
{
    uint8_t byte = R_SCI0->RDR;
    received_byte = true;
    unsigned next = (rx_head + 1U) & RX_MASK;
    if (next == rx_tail)
        link_fault = true;
    else
    {
        rx_ring[rx_head] = byte;
        __DMB();
        rx_head = next;
    }
    R_BSP_IrqStatusClear(PIPE_RX_IRQ);
}

void pipeline_error_isr(void)
{
    const uint8_t errors = SCI_SSR_ORER | SCI_SSR_FER | SCI_SSR_PER;
    last_error_ssr = R_SCI0->SSR;
    R_SCI0->SCR = 0U;
    if (!received_byte && (last_error_ssr & errors) == SCI_SSR_FER)
    {
        /* No accepted data to lose: discard the bad startup character only. */
        startup_framing_errors++;
        waiting_for_idle = true;
    }
    else
    {
        link_fault = true;
    }
    R_SCI0->SSR &= (uint8_t)~errors;
    R_BSP_IrqStatusClear(PIPE_ERR_IRQ);
}

/* Called with IRQs masked by the producer or from the TX ISR. Advance each
 * slot exactly once, regardless of who writes its first byte. */
static void write_next_tx_byte(void)
{
    tx_slot_t *slot = &tx_slots[tx_read % 2U];
    R_SCI0->TDR = slot->data[tx_offset++];
    if (tx_offset == slot->length)
    {
        tx_offset = 0;
        __DMB();
        tx_read++;
    }
}

void pipeline_tx_isr(void)
{
    tx_irq_entries++;
    R_BSP_IrqStatusClear(PIPE_TX_IRQ);
    if (tx_read == tx_written || link_fault)
    {
        R_SCI0->SCR_b.TIE = 0U;
        return;
    }
    /* A pending interrupt must not overwrite a still-occupied TDR. */
    if (R_SCI0->SSR_b.TDRE)
        write_next_tx_byte();
}

static void queue_reply(const uint8_t *data, size_t length)
{
    while (tx_written - tx_read == 2U && !link_fault)
    {
        /* Only backpressure when both slots are busy. IRQs keep draining. */
    }
    if (link_fault) return;
    tx_slot_t *slot = &tx_slots[tx_written % 2U];
    memcpy(slot->data, data, length);
    slot->length = length;
    uint32_t saved_mask = __get_PRIMASK();
    __disable_irq();
    __DMB();
    tx_written++;
    if (!link_fault && !R_SCI0->SCR_b.TIE)
    {
        /* Non-FIFO SCI0: TE is already on. Prime the idle transmitter by
         * writing byte zero, then let subsequent empty events drive TXI.
         * With TIE still on between slots, the ISR already owns the stream. */
        R_SCI0->SCR_b.TIE = 1U;
        if (R_SCI0->SSR_b.TDRE)
        {
            write_next_tx_byte();
            tx_primes++;
        }
    }
    __set_PRIMASK(saved_mask);
}

void ra6e2_baremetal_app(void)
{
    dwt_cycle_counter_init();
    ra6e2_sci0_init();
    tinyml_enhancer_init();
    uart_proto_init(queue_reply, dwt_get_cycles);
    SystemCoreClockUpdate();
    uart_proto_set_core_clock(SystemCoreClock);
    R_BSP_IrqCfgEnable(PIPE_ERR_IRQ, 2U, NULL);
    R_BSP_IrqCfgEnable(PIPE_RX_IRQ, 3U, NULL);
    R_BSP_IrqCfgEnable(PIPE_TX_IRQ, 4U, NULL);


    for (;;)
    {
        if (!link_fault && waiting_for_idle)
            arm_on_idle_line();
        if (!link_fault && rx_tail != rx_head)
        {
            __DMB();
            uint8_t byte = rx_ring[rx_tail];
            rx_tail = (rx_tail + 1U) & RX_MASK;
            /* Only foreground touches the parser, neural history and replay cache. */
            uart_proto_feed_byte(byte);
        }
    }
}
