# Renesas RA6E2 Hardware Port & Bare-Metal Driver

This folder contains the physical hardware driver and board support files for the **Renesas RA6E2** microcontroller. It handles clock gating, pin configuration, bare-metal UART communication, and hardware execution timing.

---

## 1. Hardware Platform Details

* **Microcontroller:** Renesas RA6E2 (`R7FA6E2BB3CFM`)
  * Core: ARM Cortex-M33 @ 200 MHz
  * Internal RAM: 40 KB SRAM
  * Internal Flash: 256 KB Code Flash
* **Development Board:** Renesas QuickConnect Beginners Kit V2.0 (`BGK-RA6E2` / `QC-BEKITPOC2Z`)
* **Host Connection:** Single Micro-USB cable connected directly to the on-board SEGGER J-Link OB debugger / Virtual COM Port.
* **Serial Port on PC:** Recognized in Windows Device Manager as **`COM10`** (115,200 baud, 8 data bits, no parity, 1 stop bit).

---

## 2. Pin Mapping & Hardware Serial Wiring

On the QuickConnect Beginners Kit V2.0, the on-board J-Link debugger connects its serial bridge directly to Serial Communication Interface **SCI0**:

| Signal Name | MCU Pin | Peripheral Function | Notes |
| :--- | :--- | :--- | :--- |
| **MCU RX** | **`P410`** | `RXD0` (SCI Channel 0) | Receives audio chunks from PC via J-Link VCOM |
| **MCU TX** | **`P411`** | `TXD0` (SCI Channel 0) | Transmits cleaned audio & cycle counts to PC |

*(Note: Older app notes occasionally referenced SCI9; on this specific physical board, the virtual COM port lines are hardwired to SCI0 pins P410 and P411).*

---

## 3. Pure Bare-Metal Driver Design (`ra6e2_baremetal_main.c`)

The driver is implemented in pure bare-metal C without using vendor HAL libraries or an RTOS.

### 3.1 Un-gating Clocks & Unlocking Pin Multiplexing
Before configuring the pins, the driver wakes up SCI0 and unlocks the write-protected Pin Function Select (PFS) registers:
```c
/* Un-gate SCI0 peripheral clock (MSTPCRB bit 31 = 0) */
R_MSTP->MSTPCRB_b.MSTPB31 = 0;

/* Unlock PFS write-protection */
R_PMISC->PWPR = 0x00U; /* Clear B0WI */
R_PMISC->PWPR = 0x40U; /* Set PFSWE */

/* Configure P410 (RXD0) and P411 (TXD0) for SCI0 function (PSEL = 0x04, PMR = 1) */
R_PFS->PORT[4].PIN[10].PmnPFS = (0x04UL << 24) | (1UL << 16);
R_PFS->PORT[4].PIN[11].PmnPFS = (0x04UL << 24) | (1UL << 16);

/* Re-lock PFS write-protection */
R_PMISC->PWPR = 0x80U;
```

### 3.2 Direct Register Polling (Zero Interrupts)
Instead of enabling NVIC interrupts that risk trapping in an unhandled vector table loop (`Default_Handler`), the driver polls hardware status registers directly:
* **Receiving:** When `R_SCI0->SSR & SCI_SSR_RDRF` is true, a byte has arrived in `R_SCI0->RDR` and is fed straight to the packet decoder.
* **Transmitting:** When `R_SCI0->SSR & SCI_SSR_TDRE` is true, the transmit buffer is empty and accepts the next output byte.
* **Error Resilience:** Overrun (`ORER`), Framing (`FER`), and Parity (`PER`) flags are automatically cleared in the polling loop to prevent the receiver from stalling.

### 3.3 Hardware Execution Cycle Counter (DWT)
To measure execution time with zero software overhead, the driver turns on the ARM Cortex-M33 Data Watchpoint and Trace (DWT) cycle counter:
```c
CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
DWT->CYCCNT = 0;
DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
```
Every audio chunk records `DWT->CYCCNT` before and after processing, giving exact cycle counts down to 5-nanosecond resolution (at 200 MHz).

---

## 4. Building & Running in Renesas e² studio

1. **Project Setup:** Import or open the project in e² studio with the GNU Arm Embedded toolchain.
2. **Entry Point:** The generated startup code in [`src/hal_entry.c`](src/hal_entry.c) immediately transfers control to our bare-metal application:
   ```c
   #include "hal_data.h"
   extern void ra6e2_baremetal_app(void);

   void hal_entry(void)
   {
       ra6e2_baremetal_app();
   }
   ```
3. **Memory Footprint (Verified from GCC Build):**
   * **Text (Flash):** **11,120 bytes** (~11.1 KB out of 256 KB Flash, **< 4.5% used**)
   * **Data:** **1 byte**
   * **BSS (SRAM):** **13,151 bytes** (~13.1 KB out of 40 KB RAM, **> 67% free**)
   * **Total Footprint:** **24,272 bytes**

