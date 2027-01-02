// SPDX-License-Identifier: GPL-3.0-or-later
// Offscreen Metal composition via the same checked transport as the texture copies.
#pragma once
#include "pattern.hpp"
namespace composition_test {
template <class Header, class Answer>
static Answer submit(Client &client, const Header &cmd, const void *tail, size_t size) {
    alignas(8) uint8_t bytes[GSI_GPU_STRUCT_MAX]{};
    check(size <= sizeof bytes - sizeof cmd, "command size");
    memcpy(bytes, &cmd, sizeof cmd);
    memcpy(bytes + sizeof cmd, tail, size);
    Answer result{};
    uint32_t len = (sizeof cmd + size + 7u) & ~7u;
    auto sent = client.call(GSI_GPU_CALL, kRgfxAccelMethodSubmit, 1, sizeof result, {}, bytes, len, &result);
    check(result.header.seqno == sent.a[0] && result.header.size >= sizeof result, "answer header");
    return result;
}

static void library(Client &client, uint64_t lib) {
    uint8_t data[32768]{};
    auto *f = fopen(!strcmp(composition, "air") ? "layers.air" : "layers.metallib", "rb");
    check(f, "shader file");
    size_t n = fread(data, 1, sizeof data, f);
    check(n && n < sizeof data && feof(f) && !ferror(f), "shader size");
    fclose(f);
    RgfxLibraryCreate l{};
    l.header.type = RGFX_CMD_LIBRARY_CREATE;
    l.obj_id = lib;
    l.byte_length = n;
    auto r = submit<RgfxLibraryCreate, RgfxComplete>(client, l, data, n);
    check(r.header.type == RGFX_EVT_COMPLETE && r.status == RGFX_STATUS_OK, "create library");
    puts("lib ok");
}

static void pipeline(Client &client, uint64_t lib, uint64_t id, const char *name, bool blend) {
    RgfxRenderPipelineCreate p{};
    p.header.type = RGFX_CMD_RENDER_PIPELINE_CREATE;
    p.obj_id = id;
    p.vertex_library_obj_id = p.fragment_library_obj_id = lib;
    char names[32] = "cover";
    check(strlen(name) <= 24, "shader entry");
    memcpy(names + 8, name, strlen(name));
    p.vertex_name_offset = sizeof p;
    p.vertex_name_len = 5;
    p.fragment_name_offset = sizeof p + 8;
    p.fragment_name_len = strlen(name);
    p.raster_sample_count = p.color_attachment_count = p.max_vertex_amplification_count = 1;
    p.flags = RGFX_RENDER_PIPELINE_RASTERIZATION_ENABLED;
    auto &c = p.colors[0];
    c.pixel_format = 80;
    c.write_mask = 15;
    c.blending_enabled = blend;
    c.source_rgb_blend_factor = c.source_alpha_blend_factor = 1;
    c.destination_rgb_blend_factor = c.destination_alpha_blend_factor = blend ? 5 : 0;
    const auto r =
        submit<RgfxRenderPipelineCreate, RgfxPipelineReflection>(client, p, names, 8 + strlen(name));
    check(r.header.type == RGFX_EVT_PIPELINE_REFLECTION && r.obj_id == id && r.status == RGFX_PIPELINE_OK &&
              r.kind == RGFX_PIPELINE_KIND_RENDER,
          "create pipeline");
    printf("pipe %s\n", name);
}

static uint64_t target(Client &client, const gsi_gpu_msg &ctx, uint64_t grant, unsigned index, unsigned width,
                       unsigned height) {
    RgfxTextureCreate t{};
    t.header.type = RGFX_CMD_TEXTURE_CREATE;
    t.obj_id = ctx.a[1] + 8 + index;
    t.resource_id = grant + index;
    t.gpu_address = ctx.a[2] + (uint64_t(index + 2) << 27);
    t.desc.pixel_format = 80;
    t.desc.texture_type = 2;
    t.desc.width = width;
    t.desc.height = height;
    t.desc.depth = t.desc.mipmap_level_count = t.desc.array_length = t.desc.sample_count = 1;
    t.desc.usage = 5;
    t.desc.options = 32;
    // A zero-initialised swizzle returns four literal zeros on shader reads.
    t.desc.swizzle = !strcmp(composition, "zero") ? 0 : 0x05040302;
    if (panel && index == 2) {
        RgfxTextureFromIOSurface io{};
        io.header.type = RGFX_CMD_TEXTURE_FROM_IOSURFACE;
        io.obj_id = t.obj_id;
        io.resource_id = t.resource_id;
        io.buffer_obj_id = ctx.a[1] + 1;
        io.offset = 32u << 20;
        check(io.offset + uint64_t(width) * height * 4 <= client.blockSize - dataAt, "surface bounds");
        io.bytes_per_row = width * 4;
        io.iosurface_id = surfaceId;
        io.desc = t.desc;
        io.desc.options = 0;
        io.writers_offset = RGFX_SURFACE_NO_WRITERS;
        client.call(GSI_GPU_CALL, kRgfxAccelMethodSubmit, 1, 0, {}, &io, sizeof io);
        return io.obj_id;
    }
    client.call(GSI_GPU_CALL, kRgfxAccelMethodSubmit, 1, 0, {}, &t, sizeof t);
    return t.obj_id;
}

// Fixed operation order. The sampler is only bound for a snapshot pass.
struct DrawStart {
    RgfxCommandBuffer batch;
    RgfxOpHeader begin;
    RgfxRenderPassDesc pass;
    RgfxRenderPassColorAttachment attachment;
    RgfxOpHeader pipe;
    RgfxOpSetPipelineState pipeline;
    RgfxOpHeader clip;
    RgfxOpScissorRect box;
};
struct Binding {
    RgfxOpHeader set;
    RgfxOpSetTexture texture;
};
struct DrawEnd {
    RgfxOpHeader draw;
    RgfxOpDrawPrimitives vertices;
    RgfxOpHeader end, blit, download;
    RgfxBlitOpCopyTextureToBuffer from;
    RgfxOpHeader done;
};
struct Draw : DrawStart {
    DrawEnd tail;
};
struct Sample : DrawStart {
    Binding binding;
    DrawEnd tail;
};

struct Scene {
    Client &client;
    const gsi_gpu_msg &ctx;
    uint64_t queue, buffer;
    RgfxRingHeader *submitRing, *complete;
    unsigned width, height, stride;
    uint64_t sequence = 0;
    FILE *frames = nullptr;

    // A new pass after completion: keep the previous backing or redraw the background.
    template <class Command>
    void send(Command &d, uint64_t dest, uint64_t pipe, uint32_t color, bool load, bool fetch) {
        check(uint64_t(stride) * height <= (panel ? (32u << 20) : client.blockSize - dataAt), "draw size");
        memset(client.block + dataAt, 0x5a, stride * height);
        ++sequence;
        d.batch.header = {RGFX_CMD_COMMAND_BUFFER, sizeof d, sequence};
        d.batch.queue_obj_id = queue;
        d.batch.cb_obj_id = ctx.a[1] + 80 + sequence;
        d.batch.op_bytes = sizeof d - sizeof d.batch;
        d.begin = {RGFX_OP_ENCODER_BEGIN_RENDER, 0,
                   sizeof(RgfxOpHeader) + sizeof d.pass + sizeof d.attachment};
        d.pass.color_count = 1;
        d.attachment.texture_obj_id = dest;
        d.attachment.load_action = load ? 1 : 2;
        d.attachment.store_action = 1;
        const uint32_t shifts[] = {16, 8, 0, 24};
        for (unsigned i = 0; i < 4; i++) {
            const double v = ((color >> shifts[i]) & 255) / 255.0;
            memcpy(&d.attachment.clear_color_bits[i], &v, sizeof v);
        }
        d.pipe = {RGFX_OP_RENDER_SET_RENDER_PIPELINE_STATE, 0, sizeof(RgfxOpHeader) + sizeof d.pipeline};
        d.pipeline.pipeline_obj_id = pipe;
        d.clip = {RGFX_OP_RENDER_SET_SCISSOR_RECT, 0, sizeof(RgfxOpHeader) + sizeof d.box};
        d.box = fetch ? RgfxOpScissorRect{12, 16, 99, 67} : RgfxOpScissorRect{0, 0, width, height};
        auto &t = d.tail;
        t.draw = {RGFX_OP_RENDER_DRAW_PRIMITIVES, 0, sizeof(RgfxOpHeader) + sizeof t.vertices};
        t.vertices = {3, 0, 3};
        t.end = t.done = {RGFX_OP_ENCODER_END, 0, sizeof(RgfxOpHeader)};
        t.blit = {RGFX_OP_ENCODER_BEGIN_BLIT, 0, sizeof(RgfxOpHeader)};
        t.download = {RGFX_OP_BLIT_COPY_TEXTURE_TO_BUFFER, 0, sizeof(RgfxOpHeader) + sizeof t.from};
        t.from.source_texture_obj_id = dest;
        t.from.destination_buffer_obj_id = buffer;
        t.from.destination_bytes_per_row = stride;
        t.from.destination_bytes_per_image = stride * height;
        t.from.source_size_width = width;
        t.from.source_size_height = height;
        t.from.source_size_depth = 1;
        run(client, client.blockOffset, submitRing, complete, d);
    }
    void card(uint64_t dest, uint64_t pipe, uint32_t color, bool fetch = false) {
        Draw d{};
        send(d, dest, pipe, color, fetch, fetch);
    }
    void sample(uint64_t dest, uint64_t pipe, uint64_t source, uint32_t color) {
        Sample d{};
        d.binding.set = {RGFX_OP_RENDER_SET_FRAGMENT_TEXTURE, 0,
                         sizeof(RgfxOpHeader) + sizeof d.binding.texture};
        d.binding.texture = {source, 0};
        send(d, dest, pipe, color, false, false);
    }
    unsigned differences(uint32_t background, bool fetched = false) const {
        unsigned err = 0;
        const uint8_t *data = client.block + dataAt;
        for (unsigned y = 0; y < height; y++) {
            auto *row = reinterpret_cast<const uint32_t *>(data + stride * y);
            for (unsigned x = 0; x < width; x++) {
                unsigned expected = reference(x, y, background, fetched);
                if (row[x] != expected) ++err;
            }
            for (unsigned i = 4 * width; i < stride; i++)
                check(data[y * stride + i] == 0x5a, "padding");
        }
        return err;
    }
    void verify(const char *name, uint32_t color, bool output = false, bool fetched = false) {
        unsigned err = differences(color, fetched);
        printf("layer %s %u\n", name, err);
        check(!err, "pixels");
        if (frames && output)
            check(fwrite(client.block + dataAt, stride, height, frames) == height, "export pixels");
    }
};
} // namespace composition_test

static void layers(Client &client, const gsi_gpu_msg &ctx, uint64_t grant, uint64_t buffer, uint64_t queue,
                   RgfxRingHeader *s, RgfxRingHeader *f) {
    using namespace composition_test;
    bool wide = !strcmp(composition, "wide") || !strcmp(composition, "panel-wide"),
         tall = !strcmp(composition, "tall");
    const unsigned width = wide    ? 3408
                           : tall  ? 2272
                           : panel ? 320
                                   : 163,
                   height = wide    ? 2272
                            : tall  ? 3408
                            : panel ? 192
                                    : 99;
    const unsigned stride = ((4 * width + 255u) & ~255u) + 256u;
    Scene draw{client, ctx, queue, buffer, s, f, width, height, stride};
    uint64_t base = ctx.a[1], lib = base + 40;
    library(client, lib);
    pipeline(client, lib, lib + 1, "card", true);
    auto live = target(client, ctx, grant, 0, width, height);
    if (!strcmp(composition, "fetch")) {
        pipeline(client, lib, lib + 2, "fetch", false);
        draw.card(live, lib + 1, blue);
        draw.verify("original", blue);
        draw.card(live, lib + 2, 0, true);
        draw.verify("in-place", blue, false, true);
    } else {
        pipeline(client, lib, lib + 2, "snapshot", false);
        pipeline(client, lib, lib + 3, "snapshot", true);
        auto saved = target(client, ctx, grant, 1, width, height);
        auto screen = target(client, ctx, grant, 2, width, height);
        if (!strcmp(composition, "export")) {
            draw.frames = fopen("frames.bgra", "wbx");
            check(draw.frames, "new frame output");
        }
        draw.card(live, lib + 1, 0);
        draw.verify("transparent", 0, true);
        draw.sample(saved, lib + 2, live, green);
        draw.verify("snapshot", 0);
        draw.card(live, lib + 1, blue);
        draw.verify("changed", blue);
        if (panel) {
            // Only the surface's producer orders the presents. This is not Apple userspace.
            auto show = [&](unsigned step) {
                const auto reply = client.call(GSI_GPU_CALL, panelSelector, 1, 0, {step});
                check(reply.a[0] == 0, "panel");
                printf("display %u\n", step);
            };
            pipeline(client, lib, lib + 4, "fetch", false);
            draw.sample(screen, lib + 3, saved, blue);
            draw.verify("display-blue", blue);
            show(1);
            draw.card(screen, lib + 4, 0, true);
            draw.verify("display-fetch", blue, false, true);
            show(2);
            usleep(40000);
            draw.sample(screen, lib + 3, saved, green);
            draw.verify("display-green", green);
            show(3);
            draw.sample(screen, lib + 3, saved, blue);
            draw.verify("display-resume", blue);
            show(4);
            show(0);
            return;
        }
        draw.sample(screen, lib + 2, saved, blue);
        draw.verify("preserved", 0, true);
        draw.sample(screen, lib + 3, saved, blue);
        draw.verify("composed", blue, true);
        usleep(40000);
        draw.sample(screen, lib + 3, saved, blue);
        draw.verify("still", blue);
        draw.sample(screen, lib + 3, saved, green);
        draw.verify("resumed", green, true);
        if (draw.frames) check(!fclose(draw.frames), "close frame output");
    }
}
