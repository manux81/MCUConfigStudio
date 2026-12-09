/*
 * S32K344 LPSPI polling port for FatFs SD-SPI.
 *
 * S32K3XXRM Rev11 ch69. Polling mode 0, 8-bit, MSB first.
 */

#include "board_spi.h"

#if S32_HAS_FATFS

#include "sd_spi.h"
#include "middleware_config.h"

#include <stdint.h>

#define REG32(addr)	(*(volatile uint32_t *) (uintptr_t) (addr))
#define REG8(addr)	(*(volatile uint8_t *) (uintptr_t) (addr))

#define SPI			@SPI_BASE@u
#define SPI_CS_GPDO		@CS_ADDR@u
#define SPI_KERNEL_HZ		@KERNEL_HZ@u
#define SPI_GATE_BITS		(1u << @SPI_GATE@)

static int spi_wait_mask(uintptr_t addr, uint32_t mask, uint32_t expected)
{
	uint32_t i;

	for (i = 0; i < 1000000u; ++i) {
		if ((REG32(addr) & mask) == expected)
			return 0;
	}

	return -1;
}

static void spi_select_card(int selected)
{
	REG8(SPI_CS_GPDO) = selected ? 0u : 1u;
}

static int spi_set_hz(uint32_t hz)
{
	unsigned pre;
	unsigned setup;
	unsigned hold;
	int found;

	if (hz == 0u)
		return -1;
	if (spi_wait_mask(SPI + 0x14u, 1u << 24, 0u) != 0)
		return -1;

	setup = 0u;
	hold = 0u;
	found = 0;
	for (pre = 0u; pre < 8u; ++pre) {
		uint32_t source;
		uint32_t cycles;

		source = SPI_KERNEL_HZ / (1u << pre);
		cycles = (source + hz - 1u) / hz;
		if (cycles < 2u)
			cycles = 2u;
		if (cycles <= 512u) {
			setup = (cycles - 2u) / 2u;
			hold = cycles - 2u - setup;
			found = 1;
			break;
		}
	}
	if (found == 0)
		return -1;

	REG32(SPI + 0x10u) = 0u;
	REG32(SPI + 0x40u) = 0x01010000u;
	REG32(SPI + 0x44u) = setup | (hold << 8);
	REG32(SPI + 0x10u) = 0x301u; /* Flush FIFOs and enable. */
	REG32(SPI + 0x60u) = 7u | (pre << 27); /* 8-bit, MSB, mode 0. */

	return 0;
}

static int spi_transfer(uint8_t tx, uint8_t *rx)
{
	if (rx == NULL)
		return -1;
	if (spi_wait_mask(SPI + 0x14u, 1u, 1u) != 0)
		return -1;

	REG32(SPI + 0x64u) = tx;
	if (spi_wait_mask(SPI + 0x14u, 2u, 2u) != 0)
		return -1;

	*rx = (uint8_t) REG32(SPI + 0x74u);
	if ((REG32(SPI + 0x14u) & ((1u << 11) | (1u << 12))) != 0u)
		return -1;
	if (spi_wait_mask(SPI + 0x14u, 1u << 24, 0u) != 0)
		return -1;

	return 0;
}

int board_spi_init(void)
{
	const SdSpiPort port = {
		spi_transfer,
		spi_select_card,
		spi_set_hz,
		board_millis,
		board_delay
	};

	REG32(SPI + 0x10u) = 2u;
	REG32(SPI + 0x10u) = 0u;
	REG32(SPI + 0x18u) = 0u;
	REG32(SPI + 0x1Cu) = 0u;
	REG32(SPI + 0x20u) = 0u;
	REG32(SPI + 0x24u) = 1u;
	REG32(SPI + 0x58u) = 0u;
	spi_select_card(0);

	if (spi_set_hz(400000u) != 0)
		return -5;
	if (sd_spi_bind(&port, S32_SD_RUN_HZ) != 0)
		return -6;

	return 0;
}

#endif /* S32_HAS_FATFS */
