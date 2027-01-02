"""Recover the fixed GPL Linux Image only. No filesystem images or device access."""

import bz2
import hashlib
import lzma
import os
import struct
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from continuity.stock import ota
from continuity.stock.ota import digest, fields, one
from deploy.common import regular, require

START = 17071182
LENGTH = 12816428
COMPRESSED = "dac432417bb0d56c0dab63d7d54a4d0a886262f31f61157cb7c3fb4df8b65cb9"
PARTITION = "86383c5cc52d4b82c9fbfe09370d704e49b6d91c812469c6fcd5f520568a8409"
IMAGE = "8dcd2b4782eafa636ba5644df0f37f45c68f3af2c5cca6789778dfb51cb68593"
IMAGE_SIZE = 43006464
CHUNK = ota.BLOCK * 512


def operations(header, properties):
    manifest = ota.manifest(header, properties)
    (boot,) = (part for part in fields(manifest, 13) if one(part, 1) == b"boot")
    info = one(boot, 7)
    require(one(info, 1) == 48 * CHUNK and one(info, 2).hex() == PARTITION, "Unexpected boot identity")
    cursor = 0
    ops = []
    for idx, op in enumerate(fields(boot, 8)):
        extent = one(op, 6)
        kind, pos, size = (one(op, key) for key in (1, 2, 3))
        require(
            kind in (1, 8)
            and pos + len(header) == START + cursor
            and size > 0
            and one(extent, 1) == idx * 512
            and one(extent, 2) == 512,
            "Unexpected boot operation",
        )
        ops.append((kind, cursor, size, one(op, 8)))
        cursor += size
    require(len(ops) == 48 and cursor == LENGTH, "Boot operations do not cover the known range")
    return ops


def decode(raw, operation):
    kind, start, size, expected = operation
    data = raw[start : start + size]
    require(hashlib.sha256(data).digest() == expected, "Boot operation does not match its digest")
    block = (lzma.decompress if kind == 8 else bz2.decompress)(data)
    require(len(block) == CHUNK, "Unexpected decoded block length")
    return block


def collect(blocks, pool):
    # Hash every byte in the partition while retaining only the Linux Image.
    checksum = hashlib.sha256()
    image = bytearray()
    verified_image = None
    for idx, block in enumerate(blocks):
        checksum.update(block)
        begin = 0
        if idx == 0:
            require(
                struct.unpack_from("<8s9I", block) == (b"ANDROID!", IMAGE_SIZE, 0, 0, 1584, 0, 0, 0, 0, 4)
                and not any(block[44:1584]),
                "Unexpected Android boot header, ramdisk or options",
            )
            begin = ota.BLOCK
        if len(image) < IMAGE_SIZE:
            image.extend(block[begin : begin + IMAGE_SIZE - len(image)])
            if len(image) == IMAGE_SIZE:
                # The Image is now complete. Hash it alongside the remaining partition bytes.
                verified_image = pool.submit(digest, image)
    require(
        checksum.hexdigest() == PARTITION and verified_image and verified_image.result() == IMAGE,
        "Kernel identity mismatch",
    )
    return image


def load(directory):
    ops = operations(ota.read_span("header", directory), ota.read_span("properties", directory))
    if directory is None:
        data = ota.get_range(START, LENGTH)
    else:
        path = directory / "boot.src"
        require(regular(path) and path.stat().st_size == LENGTH, "Unexpected private boot span")
        data = path.read_bytes()
    require(digest(data) == COMPRESSED, "Unrecognized compressed range")
    # The 48 operations are independent. Consume them in manifest order to verify the full digest.
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
        return collect(pool.map(partial(decode, data), ops), pool)
