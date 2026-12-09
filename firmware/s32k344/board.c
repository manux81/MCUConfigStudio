/*
 * S32K344 board initialization for FRDM FIRC polling profile.
 *
 * S32K3XXRM Rev11: SIUL2 ch16, MC_ME ch24, MC_CGM ch25, LPSPI ch69.
 * Polling implementation, FIRC 48 MHz only; synchronized system divider setup.
 * No RTD driver runs concurrently.
 */

#include "board.h"

#include <stdint.h>

#define REG32(addr)	(*(volatile uint32_t *) (uintptr_t) (addr))
#define REG8(addr)	(*(volatile uint8_t *) (uintptr_t) (addr))

#define MC_ME_BASE		0x402DC000u
#define MC_ME_CTL_KEY		(MC_ME_BASE + 0x000u)
#define MC_ME_PRTN1_COFB0_STAT	(MC_ME_BASE + 0x310u)
#define MC_ME_PRTN1_COFB0_CLKEN	(MC_ME_BASE + 0x330u)
#define MC_ME_PRTN2_COFB0_STAT	(MC_ME_BASE + 0x314u)
#define MC_ME_PRTN2_COFB0_CLKEN	(MC_ME_BASE + 0x334u)

#define MC_CGM_BASE		0x402D8000u
#define MC_CGM_MUX_0_CSS	(MC_CGM_BASE + 0x304u)
#define MC_CGM_MUX_0_DC(n)	(MC_CGM_BASE + 0x308u + 4u * (n))
#define MC_CGM_PCFS_DIVC8	(MC_CGM_BASE + 0x334u)
#define MC_CGM_PCFS_DIVE8	(MC_CGM_BASE + 0x338u)
#define MC_CGM_PCFS_DIVS8	(MC_CGM_BASE + 0x33Cu)

#define SIUL2_BASE		0x40290000u

#define SYST_CSR		0xE000E010u
#define SYST_RVR		0xE000E014u
#define SYST_CVR		0xE000E018u

#define CORE_CLOCK_HZ		48000000u
#define SYSTICK_HZ		1000u

/*
 * Register helpers
 */

static int reg32_wait_mask(uintptr_t addr, uint32_t mask, uint32_t expected)
{
	uint32_t i;

	for (i = 0; i < 1000000u; ++i) {
		if ((REG32(addr) & mask) == expected)
			return 0;
	}

	return -1;
}

static int reg32_masked_write(uintptr_t addr, uint32_t mask, uint32_t value)
{
	REG32(addr) = (REG32(addr) & ~mask) | (value & mask);
	if ((REG32(addr) & mask) != (value & mask))
		return -1;

	return 0;
}

static int mc_me_gate(unsigned collection, uint32_t bits)
{
	uintptr_t en;
	uintptr_t stat;

	en = MC_ME_PRTN1_COFB0_CLKEN + 4u * collection;
	stat = MC_ME_PRTN1_COFB0_STAT + 4u * collection;

	REG32(en) |= bits;
	REG32(MC_ME_BASE + 0x304u) |= 1u;
	REG32(MC_ME_CTL_KEY) = 0x5AF0u;
	REG32(MC_ME_CTL_KEY) = 0xA50Fu;

	if (reg32_wait_mask(MC_ME_BASE + 0x304u, 1u, 0u) != 0)
		return -1;
	if (reg32_wait_mask(stat, bits, bits) != 0)
		return -1;

	return 0;
}

/*
 * Clock
 */

static int board_clock_init(void)
{
	static const uint32_t divs[7] = {0u, 1u, 3u, 1u, 1u, 1u, 1u};
	unsigned i;

	/* RM Rev11 25.5.16-18: update ratios together, with AXBS halt handshake.
	 * Reset platform/slow dividers are 1/2, not our selected 2/4. */
	if (reg32_wait_mask(MC_CGM_MUX_0_CSS, 0x00010000u, 0u) != 0 ||
	    (REG32(MC_CGM_MUX_0_CSS) & 0x0F000000u) != 0u ||
	    reg32_wait_mask(MC_CGM_PCFS_DIVS8, 1u, 0u) != 0)
		return -1;

	REG32(MC_CGM_PCFS_DIVC8) = 0x80000001u; /* HHEN and common trigger */
	for (i = 0; i < 7u; ++i)
		REG32(MC_CGM_MUX_0_DC(i)) = 0x80000000u | (divs[i] << 16);
	REG32(MC_CGM_PCFS_DIVE8) = 0u;
	__asm volatile("dsb\nisb" ::: "memory");

	if (reg32_wait_mask(MC_CGM_PCFS_DIVS8, 1u, 0u) != 0)
		return -1;
	for (i = 0; i < 7u; ++i) {
		uint32_t v;

		v = REG32(MC_CGM_MUX_0_DC(i));
		if ((v & 0x80000000u) == 0u || ((v >> 16) & 15u) != divs[i])
			return -1;
	}

	return 0;
}

/*
 * Pin mux / GPIO
 */

static int board_pin_init(void)
{
@PIN_INIT@
	return 0;
}

/*
 * SysTick
 */

static void board_systick_init(void)
{
	REG32(SYST_RVR) = (CORE_CLOCK_HZ / SYSTICK_HZ) - 1u;
	REG32(SYST_CVR) = 0u;
	REG32(SYST_CSR) = 7u;
}

#if S32_HAS_FATFS
#include "board_spi.h"
#endif

/*
 * Board init
 */

int board_clock_config(void)
{
	if (board_clock_init() != 0)
		return -1;

	if (mc_me_gate(1u, 1u << 10) != 0)
		return -2;

	return 0;
}

int board_gpio_config(void)
{
	int rc;

	rc = board_pin_init();
	if (rc != 0)
		return rc;

	board_systick_init();

	return 0;
}

#if S32_HAS_FATFS
int board_spi_config(void)
{
	if (mc_me_gate(2u, 1u << @SPI_GATE@) != 0)
		return -4;

	return board_spi_init();
}
#endif

int board_init(void)
{
	int rc;

	rc = board_clock_config();
	if (rc != 0)
		return rc;

	rc = board_gpio_config();
	if (rc != 0)
		return rc;

#if S32_HAS_FATFS
	rc = board_spi_config();
	if (rc != 0)
		return rc;
#endif

	return 0;
}
