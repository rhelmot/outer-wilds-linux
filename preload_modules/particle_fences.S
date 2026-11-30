.intel_syntax noprefix

.section  .note.GNU-stack, "", @progbits

.bss
.global manager_addr_addr
.hidden manager_addr_addr
.type manager_addr_addr, @common

.text

.global particle_fences_jumpout
.type particle_fences_jumpout, @function
particle_fences_jumpout:
    pop rdi

    push r15
    push r14
    push r12
    push rbx
    push rax

    mov rax, qword ptr [rip+manager_addr_addr]
    mov rax, qword ptr [rax]
    test rax, rax
    jz skip

    mov rax, rdi
    add rdi, 3		# the ret addr will be 0x372f3c, we want 0x372f3f (rip while 0x372f38 would be executing)
    mov rdi, qword ptr [rdi + 0x1cf7cd9]
    jmp rax

skip:
    pop rax
    pop rbx
    pop r12
    pop r14
    pop r15
    ret
