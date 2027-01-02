// SPDX-License-Identifier: GPL-3.0-or-later
// One client, one queue, one ordinary shared buffer. Do not wrap either ring.
#pragma once

constexpr uint64_t ringBytes = 64 * 1024;
constexpr uint64_t completeAt = 2 * ringBytes;
constexpr uint64_t dataAt = 4 * ringBytes;
constexpr uint64_t length = 65536;
static_assert(dataAt + length <= (32u << 20));

struct Fill {
    RgfxCommandBuffer batch;
    RgfxOpHeader begin, operation;
    RgfxBlitOpFillBuffer fill;
    RgfxOpHeader end;
};

static void finish(RgfxRingHeader *complete, uint64_t seq, uint64_t object) {
    uint64_t pos = __atomic_load_n(&complete->consumer, __ATOMIC_ACQUIRE);
    for (int i = 0; i < 4000; i++) {
        uint64_t end = __atomic_load_n(&complete->producer, __ATOMIC_ACQUIRE);
        check(pos <= end && end <= ringBytes, "completion count");
        if (pos == end) {
            usleep(1000);
            continue;
        }
        auto *raw = reinterpret_cast<uint8_t *>(complete + 1) + pos;
        RgfxMsgHeader header{};
        check(end - pos >= sizeof header, "event size");
        memcpy(&header, raw, sizeof header);
        check(header.size >= sizeof header && header.size <= end - pos, "event bounds");
        pos += header.size;
        if (header.type == RGFX_EVT_CB_COMPLETE) {
            RgfxCbComplete event{};
            check(header.size >= sizeof event && header.seqno == seq, "event number");
            memcpy(&event, raw, sizeof event);
            check(event.cb_obj_id == object && event.status == RGFX_CB_OK && event.error_code == 0,
                  "completion");
            __atomic_store_n(&complete->consumer, pos, __ATOMIC_RELEASE);
            return;
        }
        __atomic_store_n(&complete->consumer, pos, __ATOMIC_RELEASE);
    }
    check(false, "no GPU completion");
}

struct Transfer {
    RgfxCommandBuffer batch;
    RgfxOpHeader begin, upload;
    RgfxBlitOpCopyBufferToTexture to;
    RgfxOpHeader clear;
    RgfxBlitOpFillBuffer erase;
    RgfxOpHeader download;
    RgfxBlitOpCopyTextureToBuffer from;
    RgfxOpHeader end;
};

struct Render {
    RgfxCommandBuffer batch;
    RgfxOpHeader begin;
    RgfxRenderPassDesc pass;
    RgfxRenderPassColorAttachment attachment;
    RgfxOpHeader end, blit, download;
    RgfxBlitOpCopyTextureToBuffer from;
    RgfxOpHeader done;
};

template <class Message>
static void run(Client &client, uint64_t offset, RgfxRingHeader *submit, RgfxRingHeader *complete,
                const Message &msg) {
    const auto bytes = __atomic_load_n(&submit->producer, __ATOMIC_ACQUIRE);
    check(bytes <= ringBytes - sizeof msg, "submission bounds");
    memcpy(reinterpret_cast<uint8_t *>(submit + 1) + bytes, &msg, sizeof msg);
    __atomic_store_n(&submit->producer, bytes + sizeof msg, __ATOMIC_RELEASE);
    client.call(GSI_GPU_CALL, kRgfxAccelMethodDoorbell, 0, 0, {offset});
    finish(complete, msg.batch.header.seqno, msg.batch.cb_obj_id);
}

static uint32_t color(uint32_t x, uint32_t y, unsigned frame) {
    return 0xff000000u | ((x * 31u + frame * 59) & 255) | ((y * 19u & 255) << 8) |
           ((((x >> 8) * 17u) ^ (y >> 8) ^ frame) & 255) << 16;
}

static void texture(Client &client, uint64_t offset, uint64_t base, uint64_t addr, uint64_t resource,
                    uint64_t buffer, uint64_t queue, RgfxRingHeader *submit, RgfxRingHeader *complete,
                    unsigned index, uint32_t width, uint32_t height) {
    const unsigned seed = index + 8 * (client.id - 1);
    constexpr uint64_t start = 65536;
    const uint64_t pitch = (width * 4 + 255u) & ~255u;
    const uint64_t stride = pitch + 256;
    // With one slot the GPU must consume the upload before clearing it.
    const uint64_t readAt = client.blockSize == (32u << 20) ? start : start + pitch * height;
    check(readAt + stride * height <= client.blockSize - dataAt, "texture size");
    RgfxTextureCreate t{};
    t.header.type = RGFX_CMD_TEXTURE_CREATE;
    t.obj_id = base + 8 + index;
    t.resource_id = resource;
    t.gpu_address = addr + (uint64_t(index) << 27);
    t.desc.pixel_format = 80;
    t.desc.texture_type = 2;
    t.desc.width = width;
    t.desc.height = height;
    t.desc.depth = t.desc.mipmap_level_count = t.desc.array_length = t.desc.sample_count = 1;
    t.desc.usage = 5;
    t.desc.options = 32;         // private storage
    t.desc.swizzle = 0x05040302; // Metal identity
    client.call(GSI_GPU_CALL, kRgfxAccelMethodSubmit, 1, 0, {}, &t, sizeof t);
    auto *data = client.block + dataAt;
    memset(data + start, 0x63, pitch * height);
    memset(data + readAt, 0x71, stride * height);
    for (uint32_t y = 0; y < height; y++) {
        auto *row = reinterpret_cast<uint32_t *>(data + start + pitch * y);
        for (uint32_t x = 0; x < width; x++)
            row[x] = color(x, y, seed);
    }
    const unsigned seq = 4 + (index - 4) * 2;
    Transfer msg{};
    msg.batch.header = {RGFX_CMD_COMMAND_BUFFER, sizeof msg, seq};
    msg.batch.queue_obj_id = queue;
    msg.batch.cb_obj_id = base + 2 + index;
    msg.batch.op_bytes = sizeof msg - sizeof msg.batch;
    msg.begin = {RGFX_OP_ENCODER_BEGIN_BLIT, 0, sizeof(RgfxOpHeader)};
    msg.upload = {RGFX_OP_BLIT_COPY_BUFFER_TO_TEXTURE, 0, sizeof(RgfxOpHeader) + sizeof msg.to};
    msg.to.source_buffer_obj_id = buffer;
    msg.to.destination_texture_obj_id = t.obj_id;
    msg.to.source_offset = start;
    msg.to.source_bytes_per_row = pitch;
    msg.to.source_bytes_per_image = pitch * height;
    msg.to.source_size_width = width;
    msg.to.source_size_height = height;
    msg.to.source_size_depth = 1;
    msg.clear = {RGFX_OP_BLIT_FILL_BUFFER, 0, sizeof(RgfxOpHeader) + sizeof msg.erase};
    msg.erase.buffer_obj_id = buffer;
    msg.erase.range_location = readAt;
    msg.erase.range_length = stride * height;
    msg.erase.value = 0x4a;
    msg.download = {RGFX_OP_BLIT_COPY_TEXTURE_TO_BUFFER, 0, sizeof(RgfxOpHeader) + sizeof msg.from};
    msg.from.source_texture_obj_id = t.obj_id;
    msg.from.destination_buffer_obj_id = buffer;
    msg.from.destination_offset = readAt;
    msg.from.destination_bytes_per_row = stride;
    msg.from.destination_bytes_per_image = stride * height;
    msg.from.source_size_width = width;
    msg.from.source_size_height = height;
    msg.from.source_size_depth = 1;
    msg.end = {RGFX_OP_ENCODER_END, 0, sizeof(RgfxOpHeader)};
    run(client, offset, submit, complete, msg);
    if (corrupt && index == 5) data[readAt + (height - 1) * stride + 4 * width - 1] ^= 1;
    for (uint32_t y = 0; y < height; y++) {
        auto *row = reinterpret_cast<const uint32_t *>(data + readAt + stride * y);
        for (uint32_t x = 0; x < width; x++)
            check(row[x] == color(x, y, seed), "texture pixel");
        for (uint32_t x = width * 4; x < stride; x++)
            check(data[readAt + stride * y + x] == 0x4a, "texture stride");
    }
    printf("texture %u %u %u %u\n", width, height, unsigned(pitch), unsigned(stride));

    // Reuse the same texture as a render target. Check that clearing it
    // replaces the previous image and preserves the row tail on readback.
    constexpr uint32_t colors[4] = {0x80402010, 0xffff0000, 0x00000000, 0xff00ffff};
    const uint32_t pixel = colors[(client.id - 1) * 2 + index - 4];
    Render render{};
    render.batch.header = {RGFX_CMD_COMMAND_BUFFER, sizeof render, seq + 1};
    render.batch.queue_obj_id = queue;
    render.batch.cb_obj_id = base + 4 + index;
    render.batch.op_bytes = sizeof render - sizeof render.batch;
    render.begin = {RGFX_OP_ENCODER_BEGIN_RENDER, 0,
                    sizeof(RgfxOpHeader) + sizeof render.pass + sizeof render.attachment};
    render.pass.color_count = 1;
    render.attachment.texture_obj_id = t.obj_id;
    render.attachment.load_action = 2;  // clear
    render.attachment.store_action = 1; // store
    const uint32_t shifts[] = {16, 8, 0, 24};
    for (unsigned i = 0; i < 4; i++) {
        const double channel = ((pixel >> shifts[i]) & 255) / 255.0;
        memcpy(&render.attachment.clear_color_bits[i], &channel, sizeof(channel));
    }
    render.end = render.done = msg.end;
    render.blit = msg.begin;
    render.download = msg.download;
    render.from = msg.from;
    run(client, offset, submit, complete, render);
    for (uint32_t y = 0; y < height; y++) {
        auto *row = reinterpret_cast<const uint32_t *>(data + readAt + stride * y);
        for (uint32_t x = 0; x < width; x++)
            check(row[x] == pixel, "render pixel");
        for (uint32_t x = width * 4; x < stride; x++)
            check(data[readAt + stride * y + x] == 0x4a, "render stride");
    }
    RgfxObjectDestroy drop{};
    drop.header.type = RGFX_CMD_OBJECT_DESTROY;
    drop.obj_id = t.obj_id;
    client.call(GSI_GPU_CALL, kRgfxAccelMethodSubmit, 1, 0, {}, &drop, sizeof drop);
    printf("render %u %u %08x\n", width, height, pixel);
}

#include "layers.hpp"

static void blit(Client &client, const gsi_gpu_msg &ctx, uint64_t grant) {
    auto alloc = client.call(GSI_GPU_CALL, kRgfxAccelMethodAlloc, 1, 0, {client.blockSize, 65536});
    check(client.block && client.blockOffset == alloc.a[0], "client block");
    auto *submit = reinterpret_cast<RgfxRingHeader *>(client.block);
    auto *complete = reinterpret_cast<RgfxRingHeader *>(client.block + completeAt);
    auto *data = client.block + dataAt;
    const uint64_t base = ctx.a[1], offset = client.blockOffset;
    const uint64_t buffer = base + 1, queue = base + 2;
    check(offset <= UINT32_MAX && sizeof(RgfxRingHeader) == RGFX_RING_HEADER_SIZE, "ring layout");
    memset(data, 0x45, length);
    RgfxBufferOverHostMemory create{};
    create.header.type = RGFX_CMD_BUFFER_OVER_HOST_MEMORY;
    create.obj_id = buffer;
    create.gpu_address = ctx.a[2] + (1 << 20);
    create.region_offset = offset + dataAt;
    create.length = client.blockSize - dataAt;
    client.call(GSI_GPU_CALL, kRgfxAccelMethodSubmit, 1, 0, {}, &create, sizeof create);
    auto made = client.call(GSI_GPU_CALL, kRgfxAccelMethodQueueCreate, 1, 0,
                            {queue, offset, offset + completeAt, ringBytes, ringBytes, 0});
    check(made.a[0] == RGFX_STATUS_OK, "create queue");
    if (composition) {
        layers(client, ctx, grant, buffer, queue, submit, complete);
    } else {
        for (unsigned index = 1; index <= 3; index++) {
            Fill msg{};
            msg.batch.header = {RGFX_CMD_COMMAND_BUFFER, sizeof msg, index};
            msg.batch.queue_obj_id = queue;
            msg.batch.cb_obj_id = base + 2 + index;
            msg.batch.op_bytes = sizeof msg - sizeof msg.batch;
            msg.begin = {RGFX_OP_ENCODER_BEGIN_BLIT, 0, sizeof(RgfxOpHeader)};
            msg.operation = {RGFX_OP_BLIT_FILL_BUFFER, 0, sizeof(RgfxOpHeader) + sizeof msg.fill};
            msg.fill.buffer_obj_id = buffer;
            msg.fill.range_location = 256;
            msg.fill.range_length = length - 512;
            msg.fill.value = uint8_t(0x20 * index);
            msg.end = {RGFX_OP_ENCODER_END, 0, sizeof(RgfxOpHeader)};
            run(client, offset, submit, complete, msg);
            for (unsigned i = 0; i < length; i++) {
                uint8_t expected = (i >= 256 && i < length - 256) ? msg.fill.value : 0x45;
                check(data[i] == expected, "fill readback");
            }
        }
        texture(client, offset, base, ctx.a[2], grant, buffer, queue, submit, complete, 4, 3408, 2272);
        texture(client, offset, base, ctx.a[2], grant + 1, buffer, queue, submit, complete, 5, 2272, 3408);
    }
    client.call(GSI_GPU_CALL, kRgfxAccelMethodQueueDestroy, 0, 0, {queue});
    RgfxObjectDestroy destroy{};
    destroy.header.type = RGFX_CMD_OBJECT_DESTROY;
    destroy.obj_id = buffer;
    client.call(GSI_GPU_CALL, kRgfxAccelMethodSubmit, 1, 0, {}, &destroy, sizeof destroy);
    client.call(GSI_GPU_CALL, kRgfxAccelMethodFree, 0, 0, {offset});
    check(!client.block, "client free");
    if (!composition) printf("blit 3 65024 512\n");
}
