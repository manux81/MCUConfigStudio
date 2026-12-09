/*
 * Minimal runtime for the locally supplied NXP S32K344 startup/linker.
 */

#include "board.h"

#include <stdint.h>

uint32_t RESET_CATCH_CORE;

extern const uint32_t __INIT_TABLE[];
extern const uint32_t __ZERO_TABLE[];

void Enable_FPU(void)
{
	*(volatile uint32_t *) 0xE000ED88u |= 0x00F00000u;
	__asm volatile("dsb\nisb" ::: "memory");
}

void init_data_bss(void)
{
	const uint32_t *table;
	uint32_t count;

	table = __INIT_TABLE;
	count = *table++;
	while (count-- != 0u) {
		volatile uint8_t *dst;
		const uint8_t *src;
		const uint8_t *end;

		dst = (volatile uint8_t *) (uintptr_t) *table++;
		src = (const uint8_t *) (uintptr_t) *table++;
		end = (const uint8_t *) (uintptr_t) *table++;
		while (src < end)
			*dst++ = *src++;
	}

	table = __ZERO_TABLE;
	count = *table++;
	while (count-- != 0u) {
		volatile uint8_t *dst;
		volatile uint8_t *end;

		dst = (volatile uint8_t *) (uintptr_t) *table++;
		end = (volatile uint8_t *) (uintptr_t) *table++;
		while (dst < end)
			*dst++ = 0u;
	}
}

void init_data_bss_core2(void)
{
	for (;;) {
	}
}

void SystemInit(void)
{
	/* Keep reset FIRC, caches and MPU disabled. */
}

void startup_go_to_user_mode(void)
{
	/* This backend runs privileged. */
}

static volatile uint32_t systick_ticks;

void SysTick_Handler(void)
{
	++systick_ticks;
}

uint32_t board_millis(void)
{
	return systick_ticks;
}

void board_delay(uint32_t ms)
{
	uint32_t start;

	start = systick_ticks;
	while ((uint32_t) (systick_ticks - start) < ms) {
	}
}
