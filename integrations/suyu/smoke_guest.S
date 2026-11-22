// Original AArch64 NRO for bridge validation. No firmware or title assets.
.section .text, "ax"
.p2align 2
.Limage:
    b .Lrun
    .word 0
    .ascii "HOMEBREW"
    .ascii "NRO0"
    .word 0
    .word .Lassets - .Limage
    .word 0
    .word 0, .Lrodata - .Limage
    .word .Lrodata - .Limage, .Ldata - .Lrodata
    .word .Ldata - .Limage, .Lassets - .Ldata
    .word 0
.org 0x80
.Lrun:
    adr x19, .Lcounter
    mov x20, #0
.Lloop:
    add x20, x20, #1
    str x20, [x19]
    movz x0, #0x4240
    movk x0, #0xf, lsl #16
    svc #0x0b // SleepThread, 1,000,000 ns.
    b .Lloop

.org 0x1000
.Lrodata:
    .ascii "MK8LAB-SUYU"
.org 0x2000
.Ldata:
.Lcounter:
    .quad 0

.org 0x3000
.Lassets:
    .ascii "ASET"
    .word 0
    .quad 0, 0
    .quad .Lnacp - .Lassets, 0x4000
    .quad 0, 0
.Lnacp:
    .asciz "MK8 Lab smoke guest"
.org 0x3038 + 0x3060
    .asciz "1.0.0"
.org 0x3038 + 0x4000
