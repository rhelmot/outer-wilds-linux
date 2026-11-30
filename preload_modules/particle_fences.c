#define _GNU_SOURCE
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <link.h>

unsigned char* manager_addr_addr;
void particle_fences_jumpout(void);

const unsigned char jumpout[] = "H\xbf\x00\x00\x00\x00\x00\x00\x00\x00\xff\xd7";

static int init(struct dl_phdr_info *image, size_t size, void *data) {
    const char* name = strrchr(image->dlpi_name, '/');
    if (strcmp(name ? name + 1 : image->dlpi_name, "UnityPlayer.so") != 0)
        return 0;
    unsigned char *entry = (unsigned char*)image->dlpi_addr + 0x372f30;
    unsigned char *page = (unsigned char*) ((uintptr_t)entry & ~0xfff);
    manager_addr_addr = (unsigned char*)image->dlpi_addr + 0x206ac18;
    if (mprotect(page, 0x1000, PROT_READ | PROT_WRITE) != 0) {
        _exit(2);
    }
    memcpy(entry, jumpout, 12);
    *(void**)(entry + 2) = particle_fences_jumpout;
    if (mprotect(page, 0x1000, PROT_READ | PROT_EXEC) != 0) {
        _exit(2);
    }
    return 1;
}

__attribute__((constructor)) static void entry() {
    dl_iterate_phdr(init, NULL);
}
