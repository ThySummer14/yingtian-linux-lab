// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the same GPU library as gpu-host without installing a bundle or starting a guest.
#include <stdio.h>
#include <dlfcn.h>
#include <reims_vgpu.h>

int main(void) {
    bool ok = rvg_check_gpu();
    typedef bool (*Layout)(uint32_t *);
    Layout layout=(Layout)dlsym(RTLD_DEFAULT,"rvg_graphics_linear_plane_layout");
    uint32_t words[4]={0};
    if (layout && layout(words))
        printf("LAB_PLANE %u %u %u %u\n",words[0],words[1],words[2],words[3]);
    bool clean=rvg_quiesce_for_exit(2500);
    printf("LAB_CHECK %d %d\n",(int)ok,(int)clean);
    return ok ? 0 : 1;
}
