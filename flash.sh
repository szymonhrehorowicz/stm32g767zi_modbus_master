#!/bin/bash

/opt/st/stm32cubeclt_1.21.0/STM32CubeProgrammer/bin/STM32_Programmer_CLI \
    -c port=SWD mode=UR freq=4000 \
    -w ./build/Debug/vscp_stm32.elf \
    -hardRst \
    -rst \
    -run
