/**
 * @file 04_mcu_ra6e2_port/ra6e2_registers.h
 * @brief Complete Pure Bare-Metal C Register Map for Renesas RA6E2 (R7FA6E2BB3CFP).
 *
 * Provides direct memory-mapped register definitions for:
 *   - SYSTEM: Clock generation, protection registers (PRCR)
 *   - MSTP:   Module stop / low-power gating control (MSTPCRB for SCI9)
 *   - PFS:    Pin Function Select & write-protection (PWPR, P109PFS, P110PFS)
 *   - SCI9:   Serial Communication Interface Channel 9 (SMR, BRR, SCR, TDR, SSR, RDR, SEMR)
 *   - ICU:    Interrupt Controller Unit & Event Link Selector (IELSR)
 *   - DWT:    ARM Cortex-M33 Data Watchpoint and Trace Cycle Counter
 *   - NVIC:   ARM Cortex-M33 Nested Vectored Interrupt Controller
 *
 * NO HAL, NO FSP, NO EXTERNAL VENDOR LIBRARIES REQUIRED.
 */

#ifndef RA6E2_REGISTERS_H_
#define RA6E2_REGISTERS_H_

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* =============================================================================
 * 1. SYSTEM CONTROL & PROTECTION REGISTERS (SYSTEM)
 * ============================================================================= */
#define RA6E2_SYSTEM_BASE         (0x4001E000UL)

typedef struct
{
    volatile uint32_t SCKDIVCR;    /* 0x000: System Clock Division Control Register */
    volatile uint32_t SCKDIVCR2;   /* 0x004: System Clock Division Control Register 2 */
    volatile uint16_t SCKSCR;      /* 0x008: System Clock Source Control Register */
    uint8_t           RESERVED0[6];/* 0x00A - 0x00F */
    volatile uint32_t PLLCR;       /* 0x010: PLL Control Register */
    volatile uint32_t PLLCR2;      /* 0x014: PLL Control Register 2 */
    uint8_t           RESERVED1[1000];
    volatile uint16_t PRCR;        /* 0x3FE: Protect Register */
} ra6e2_system_t;

#define RA6E2_SYSTEM              ((ra6e2_system_t *)RA6E2_SYSTEM_BASE)

/* PRCR Magic Keys (Upper 8 bits must be 0xA5) */
#define PRCR_KEY                  (0xA500U)
#define PRCR_PRC0_ENABLE          (1U << 0) /* Enable writes to Clock registers (SCKDIVCR, etc.) */
#define PRCR_PRC1_ENABLE          (1U << 1) /* Enable writes to Low Power Mode registers (MSTPCRB) */
#define PRCR_PRC3_ENABLE          (1U << 3) /* Enable writes to LVD / battery backup */
#define PRCR_UNLOCK_ALL           (PRCR_KEY | PRCR_PRC0_ENABLE | PRCR_PRC1_ENABLE | PRCR_PRC3_ENABLE)
#define PRCR_LOCK_ALL             (PRCR_KEY | 0x0000U)

/* =============================================================================
 * 2. MODULE STOP CONTROL REGISTERS (MSTP - PERIPHERAL CLOCK GATING)
 * ============================================================================= */
#define RA6E2_MSTP_BASE           (0x40084000UL)

typedef struct
{
    uint8_t           RESERVED0[20];
    volatile uint32_t MSTPCRB;    /* 0x014: Module Stop Control Register B */
    volatile uint32_t MSTPCRC;    /* 0x018: Module Stop Control Register C */
    volatile uint32_t MSTPCRD;    /* 0x01C: Module Stop Control Register D */
} ra6e2_mstp_t;

#define RA6E2_MSTP                ((ra6e2_mstp_t *)RA6E2_MSTP_BASE)

/* MSTPCRB Bit 22: SCI9 Clock Stop (0 = Clock Active / Powered, 1 = Clock Stopped) */
#define MSTPCRB_MSTPB22_SCI9_POS  (22U)
#define MSTPCRB_MSTPB22_SCI9_MASK (1UL << MSTPCRB_MSTPB22_SCI9_POS)

/* =============================================================================
 * 3. PIN FUNCTION SELECT & WRITE PROTECTION (PFS / GPIO)
 * ============================================================================= */
#define RA6E2_PFS_BASE            (0x40080000UL)

typedef struct
{
    uint8_t           RESERVED0[0x848]; /* 0x0000 - 0x0847 */
    volatile uint32_t P109PFS;          /* 0x0848: Port 1 Pin 09 Pin Function Select */
    volatile uint32_t P110PFS;          /* 0x084C: Port 1 Pin 10 Pin Function Select */
    uint8_t           RESERVED1[0x4B6]; /* 0x0850 - 0x0D02 */
    volatile uint8_t  PWPR;             /* 0x0D03: PFS Write Protect Register */
} ra6e2_pfs_t;

#define RA6E2_PFS                 ((ra6e2_pfs_t *)RA6E2_PFS_BASE)

/* PWPR Bits */
#define PWPR_B0WI_POS             (7U) /* Bit 0 Write Inhibit (0=allow PFSWE write, 1=inhibit) */
#define PWPR_PFSWE_POS            (6U) /* PFS Write Enable (1=allow writes to PmnPFS) */
#define PWPR_UNLOCK_STEP1         (0x00U) /* Clear B0WI */
#define PWPR_UNLOCK_STEP2         (0x40U) /* Set PFSWE = 1 */
#define PWPR_LOCK                 (0x80U) /* Set B0WI = 1, PFSWE = 0 */

/* PmnPFS Bit Fields */
#define PFS_PSEL_SCI9_TXD_RXD     (0x05UL << 24) /* Peripheral Selection: SCI9 */
#define PFS_PMR_PERIPHERAL        (1UL << 16)    /* Port Mode: Peripheral function active */

/* =============================================================================
 * 4. SERIAL COMMUNICATION INTERFACE CHANNEL 9 (SCI9)
 * ============================================================================= */
#define RA6E2_SCI9_BASE           (0x40059200UL)

typedef struct
{
    volatile uint8_t SMR;         /* 0x00: Serial Mode Register */
    volatile uint8_t BRR;         /* 0x01: Bit Rate Register */
    volatile uint8_t SCR;         /* 0x02: Serial Control Register */
    volatile uint8_t TDR;         /* 0x03: Transmit Data Register */
    volatile uint8_t SSR;         /* 0x04: Serial Status Register */
    volatile uint8_t RDR;         /* 0x05: Receive Data Register */
    volatile uint8_t SCMR;        /* 0x06: Smart Card Mode Register */
    volatile uint8_t SEMR;        /* 0x07: Serial Extended Mode Register */
    volatile uint8_t SNFR;        /* 0x08: Noise Filter Setting Register */
    volatile uint8_t IICCR;       /* 0x09: I2C Mode Register */
    volatile uint8_t IICIC;       /* 0x0A: I2C Interrupt Control Register */
    volatile uint8_t CCR0;        /* 0x0B: Control Register 0 */
    volatile uint8_t CCR1;        /* 0x0C: Control Register 1 */
    volatile uint8_t CCR2;        /* 0x0D: Control Register 2 */
    volatile uint8_t MDDR;        /* 0x0E: Modulation Duty Register */
} ra6e2_sci9_t;

#define RA6E2_SCI9                ((ra6e2_sci9_t *)RA6E2_SCI9_BASE)

/* SMR (Serial Mode Register) Bits */
#define SMR_CKS_DIV1              (0x00U) /* PCLK/1 divisor */
#define SMR_STOP_1BIT             (0x00U) /* 1 Stop Bit */
#define SMR_PARITY_NONE           (0x00U) /* No Parity */
#define SMR_CHAR_8BIT             (0x00U) /* 8 Data Bits */
#define SMR_ASYNC_MODE            (0x00U) /* Asynchronous UART Mode */

/* SCR (Serial Control Register) Bits */
#define SCR_TE                    (1U << 5) /* Transmit Enable */
#define SCR_RE                    (1U << 4) /* Receive Enable */
#define SCR_TIE                   (1U << 7) /* Transmit Interrupt Enable */
#define SCR_RIE                   (1U << 6) /* Receive Interrupt Enable */
#define SCR_TEIE                  (1U << 2) /* Transmit End Interrupt Enable */

/* SSR (Serial Status Register) Bits */
#define SSR_TDRE                  (1U << 7) /* Transmit Data Empty (1=Ready for next byte) */
#define SSR_RDRF                  (1U << 6) /* Receive Data Full (1=New byte arrived) */
#define SSR_ORER                  (1U << 5) /* Overrun Error Flag */
#define SSR_FER                   (1U << 4) /* Framing Error Flag */
#define SSR_PER                   (1U << 3) /* Parity Error Flag */
#define SSR_TEND                  (1U << 2) /* Transmit End Flag */

/* SEMR (Serial Extended Mode Register) Bits */
#define SEMR_NFEN                 (1U << 5) /* Digital Noise Filter Enable */
#define SEMR_BGDM                 (1U << 4) /* Baud Rate Generator Double-Speed Mode */
#define SEMR_BRME                 (1U << 2) /* Bit Rate Modulation Enable */

/* =============================================================================
 * 5. INTERRUPT CONTROLLER UNIT (ICU / IELSR)
 * ============================================================================= */
#define RA6E2_ICU_BASE            (0x40006000UL)

typedef struct
{
    uint8_t           RESERVED0[0x300];
    volatile uint32_t IELSR[32];   /* 0x300: Interrupt Event Link Select Register [0..31] */
} ra6e2_icu_t;

#define RA6E2_ICU                 ((ra6e2_icu_t *)RA6E2_ICU_BASE)

/* Event Link Numbers for SCI9 (Renesas RA6E2) */
#define EVENT_SCI9_RXI            (0x04CUL) /* SCI9 Receive Data Full Event */
#define EVENT_SCI9_TXI            (0x04DUL) /* SCI9 Transmit Data Empty Event */
#define EVENT_SCI9_TEI            (0x04EUL) /* SCI9 Transmit End Event */
#define EVENT_SCI9_ERI            (0x04FUL) /* SCI9 Receive Error Event */

/* =============================================================================
 * 6. ARM CORTEX-M33 CORE REGISTERS (DWT & NVIC)
 * ============================================================================= */
#define ARM_CM_DEMCR              (*(volatile uint32_t *)0xE000EDFCUL)
#define ARM_CM_DWT_CTRL           (*(volatile uint32_t *)0xE0001000UL)
#define ARM_CM_DWT_CYCCNT         (*(volatile uint32_t *)0xE0001004UL)

#define ARM_NVIC_ISER0            (*(volatile uint32_t *)0xE000E100UL)
#define ARM_NVIC_ICER0            (*(volatile uint32_t *)0xE000E180UL)
#define ARM_NVIC_ICPR0            (*(volatile uint32_t *)0xE000E280UL)
#define ARM_NVIC_IPR(irq)         (*(volatile uint8_t  *)(0xE000E400UL + (irq)))

#ifdef __cplusplus
}
#endif

#endif /* RA6E2_REGISTERS_H_ */

