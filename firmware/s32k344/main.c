/*
 * FRDM-A-S32K344 FIRC polling profile application entry point.
 * Peripheral initialization is grouped into MX_*_Init()
 * functions in this file; low-level MCU hooks live in s32k344_hal_msp.c.
 */

#include "main.h"

#if S32_HAS_FATFS
#include "ff.h"

static FATFS filesystem;
#endif

volatile int s32_demo_status;

void Error_Handler(void)
{
	/* USER CODE BEGIN Error_Handler_Debug */
	__asm volatile("cpsid i" ::: "memory");
	for (;;) {
	}
	/* USER CODE END Error_Handler_Debug */
}

void MX_SystemClock_Config(void)
{
	/* USER CODE BEGIN MX_SystemClock_Config_0 */
	/* USER CODE END MX_SystemClock_Config_0 */
	s32_demo_status = board_clock_config();
	if (s32_demo_status != 0)
		Error_Handler();
	/* USER CODE BEGIN MX_SystemClock_Config_1 */
	/* USER CODE END MX_SystemClock_Config_1 */
}

void MX_GPIO_Init(void)
{
	/* USER CODE BEGIN MX_GPIO_Init_0 */
	/* USER CODE END MX_GPIO_Init_0 */
	s32_demo_status = board_gpio_config();
	if (s32_demo_status != 0)
		Error_Handler();
	/* USER CODE BEGIN MX_GPIO_Init_1 */
	/* USER CODE END MX_GPIO_Init_1 */
}

void MX_CAN_Init(void)
{
	/* USER CODE BEGIN MX_CAN_Init_0 */
	/* USER CODE END MX_CAN_Init_0 */
	/* The FRDM FIRC polling profile does not enable CAN. */
	/* USER CODE BEGIN MX_CAN_Init_1 */
	/* USER CODE END MX_CAN_Init_1 */
}

void MX_FatFs_Init(void)
{
	/* USER CODE BEGIN MX_FatFs_Init_0 */
	/* USER CODE END MX_FatFs_Init_0 */
#if S32_HAS_FATFS
	s32_demo_status = board_spi_config();
	if (s32_demo_status != 0)
		Error_Handler();
	/* Mount only. File creation/writes belong to the user's application. */
	s32_demo_status = (int) f_mount(&filesystem, "0:", 1);
#endif
	/* USER CODE BEGIN MX_FatFs_Init_1 */
	/* USER CODE END MX_FatFs_Init_1 */
}

void S32CFG_Init(void)
{
	S32_MspInit();
	SystemCoreClockUpdate();
	MX_SystemClock_Config();
	MX_GPIO_Init();
	MX_CAN_Init();
	MX_FatFs_Init();
}

int main(void)
{
	S32CFG_Init();

	/* USER CODE BEGIN application */
	for (;;) {
		__asm volatile("wfi");
	}
	/* USER CODE END application */
}
