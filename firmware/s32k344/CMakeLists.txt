cmake_minimum_required(VERSION 3.22)
project(@BASE@ C ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
add_executable(${PROJECT_NAME}
    Core/Src/main.c
    Core/Src/s32k344_it.c
    Core/Src/s32k344_hal_msp.c
    Core/Src/system_s32k344.c
    Core/Src/board.c
    Core/Src/runtime.c
    Core/Src/s32k344_it_handlers.S
    Drivers/NXP/Startup/startup_cm7.S
    Drivers/NXP/Startup/Vector_Table.S
    Drivers/RTD/Dio/src/Siul2_Dio_Ip.c
    Drivers/RTD/Rte/src/SchM_Dio.c)
target_include_directories(${PROJECT_NAME} PRIVATE
    Core/Inc
    generated/RTD
    Drivers/RTD/BaseNXP/include
    Drivers/RTD/BaseNXP/header
    Drivers/RTD/Dio/include
    Drivers/RTD/Rte/include)
target_compile_options(${PROJECT_NAME} PRIVATE -Wall -Wextra -ffunction-sections -fdata-sections)
target_link_options(${PROJECT_NAME} PRIVATE -nostartfiles --specs=nano.specs --specs=nosys.specs
    -T${CMAKE_CURRENT_SOURCE_DIR}/Drivers/NXP/Startup/S32K344_FLASH.ld
    -Wl,--gc-sections -Wl,-Map=${PROJECT_NAME}.map)
set_target_properties(${PROJECT_NAME} PROPERTIES SUFFIX ".elf")
find_program(ARM_OBJCOPY arm-none-eabi-objcopy REQUIRED)
add_custom_command(TARGET ${PROJECT_NAME} POST_BUILD
    COMMAND ${ARM_OBJCOPY} -O ihex $<TARGET_FILE:${PROJECT_NAME}> ${PROJECT_NAME}.hex
    COMMAND ${ARM_OBJCOPY} -O binary $<TARGET_FILE:${PROJECT_NAME}> ${PROJECT_NAME}.bin)
