/* Compare a small set of display metadata calls used by this Vulkan client. */
#include <libdisplay-info/info.h>
#include <libdisplay-info/edid.h>
#include <libdisplay-info/cta.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void checksum(uint8_t *block) {
    for (int i = 0; i < 127; i++)
        block[127] -= block[i];
}

static int probe(int hdr) {
    /* Synthetic 52 x 29 cm sink. CTA-861 extension with optional HDR and BT.2020. */
    uint8_t data[256] = {0, 255, 255, 255, 255, 255, 255, 0, 0x30, 0x22,
                         1, 0, 0, 0, 0, 0, 1, 35, 1, 4, 0xa2, 52, 29, 120, 6,
                         0xee, 0x91, 0xa3, 0x54, 0x4c, 0x99, 0x26, 0x0f, 0x50, 0x54};
    for (int i = 38; i < 54; i++)
        data[i] = 1;
    uint8_t timing[] = {0x02,0x3a,0x80,0x18,0x71,0x38,0x2d,0x40,0x58,
                        0x2c,0x45,0,0x08,0x22,0x21,0,0,0x1e};
    memcpy(data + 54, timing, sizeof(timing));
    data[75] = 0xfc;
    memcpy(data + 77, "Lab Monitor\n ", 13);
    data[93] = data[111] = 0x10;
    data[126] = 1;
    checksum(data);
    uint8_t cta[] = {2, 3, 0, 0, 0x41, 0x90, 0xe3, 5, 0xe0, 0, 0xe6, 6, 0x0d, 1, 100, 75, 4};
    cta[2] = hdr ? sizeof(cta) : 6;
    memcpy(data + 128, cta, cta[2]);
    checksum(data + 128);
    struct di_info *info = di_info_parse_edid(data, sizeof(data));
    if (!info) return 1;
    const struct di_edid *edid = di_info_get_edid(info);
    if (!edid) return 1;
    const struct di_edid_screen_size *size = di_edid_get_screen_size(edid);
    const struct di_edid_chromaticity_coords *chroma = di_edid_get_chromaticity_coords(edid);
    char *make = di_info_get_make(info), *model = di_info_get_model(info);
    if (!size || !chroma || !make || !model) return 1;
    int pq = 0, hlg = 0, rgb = 0, type = 0;
    for (const struct di_edid_ext *const *ext = di_edid_get_extensions(edid); *ext; ext++) {
        const struct di_edid_cta *block = di_edid_ext_get_cta(*ext);
        if (!block) continue;
        for (const struct di_cta_data_block *const *entry = di_edid_cta_get_data_blocks(block); *entry; entry++) {
            const struct di_cta_colorimetry_block *color = di_cta_data_block_get_colorimetry(*entry);
            const struct di_cta_hdr_static_metadata_block *meta = di_cta_data_block_get_hdr_static_metadata(*entry);
            if (color) rgb = color->bt2020_rgb;
            if (meta && meta->eotfs && meta->descriptors) {
                pq = meta->eotfs->pq;
                hlg = meta->eotfs->hlg;
                type = meta->descriptors->type1;
            }
        }
    }
    printf("%s %s %dx%d red=%.4f rgb=%d pq=%d hlg=%d type1=%d warnings=%d\n",
           make, model, size->width_cm, size->height_cm, chroma->red_x,
           rgb, pq, hlg, type, di_info_get_failure_msg(info) != NULL);
    int ok = size->width_cm == 52 && size->height_cm == 29 && rgb == hdr && pq == hdr && hlg == hdr && type == hdr;
    free(make);
    free(model);
    di_info_destroy(info);
    return !ok;
}

int main(void) {
    return probe(0) || probe(1);
}
