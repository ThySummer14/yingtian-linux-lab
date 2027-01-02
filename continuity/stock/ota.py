"""Checked requests and AOSP manifest fields for one public Xiaomi full OTA."""

import base64
import hashlib
import http.client
import io
import re
import struct
from contextlib import closing

from deploy.common import regular, require

HOST = "bn.d.miui.com"
PATH = "/OS4.0.100.3.XBMCNXM/yingtian-ota_full-OS4.0.100.3.XBMCNXM-user-17.0-b8f299d0e6.zip"
TOTAL = 10839978592
# ZIP byte offset, byte count, SHA-256. No partition selector or arbitrary download.
SPANS = {
    "header": (0, 379394, "2cb77918e6b902fca794411b78c0ffad0ea2c1e36fd292fd5b9905b07b44962c"),
    "properties": (10839974977, 157, "cfb8a8e25b0ea35c63d954c7f6083041dac83394c802ec1ee7c0b8d8befcccde"),
}
METADATA = "5f43dcd86ab4a2054bbe13ac00bec0367249afb700d265629ad37ed7dcf4f161"
BLOCK = 4096


def digest(data):
    return hashlib.sha256(data).hexdigest()


def get_range(start, count):
    end = start + count - 1
    require(0 <= start <= end < TOTAL and count < TOTAL, "Expected a partial OTA byte range")
    # Only time out a stalled connection, not an active transfer over a slow link.
    with closing(http.client.HTTPSConnection(HOST, timeout=60)) as connection:
        connection.request("GET", PATH, headers={"Range": f"bytes={start}-{end}"})
        response = connection.getresponse()
        require(
            response.status == 206
            and response.getheader("Content-Range") == f"bytes {start}-{end}/{TOTAL}"
            and response.getheader("Content-Length") == str(count)
            and response.getheader("Transfer-Encoding") is None,
            "Server did not provide the requested range",
        )
        data = response.read(count)
    require(len(data) == count, "Incomplete OTA range")
    return data


def read_span(name, directory=None):
    start, count, pin = SPANS[name]
    if directory is not None:
        path = directory / (name + ".src")
        require(regular(path) and path.stat().st_size == count, "Need pinned OTA span " + name)
        data = path.read_bytes()
    else:
        data = get_range(start, count)
    require(len(data) == count and digest(data) == pin, "Unexpected OTA bytes for " + name)
    return data


def varint(stream):
    value = 0
    for shift in range(0, 64, 7):
        byte = stream.read(1)
        require(byte, "Truncated protobuf integer")
        value |= (byte[0] & 127) << shift
        if not byte[0] & 128:
            require(value < 2**64, "Invalid protobuf integer")
            return value
    raise ValueError("Invalid protobuf integer")


def fields(payload, index):
    # This full OTA uses only varint and length-delimited fields in the messages below.
    source = io.BytesIO(payload)
    while source.tell() < len(payload):
        tag = varint(source)
        value = varint(source)
        require(tag >> 3 and tag & 7 in (0, 2), "Unexpected protobuf field")
        if tag & 7 == 2:
            require(value <= len(payload) - source.tell(), "Truncated protobuf field")
            value = source.read(value)
        if tag >> 3 == index:
            yield value


def one(payload, index):
    (value,) = fields(payload, index)
    return value


def manifest(header, properties):
    # AOSP update_metadata.proto, CrAU header followed by DeltaArchiveManifest.
    table = re.search(
        rb"ota-property-files=payload_metadata\.bin:(\d+):(\d+),payload\.bin:(\d+):(\d+),"
        rb"payload_properties\.txt:(\d+):(\d+)",
        header,
    )
    require(table and b"\npre-device=yingtian\n" in header, "Expected a yingtian full OTA")
    start, size, begin, length, prop, count = map(int, table.groups())
    require(
        start == begin and start + size == len(header) and (prop, count) == SPANS["properties"][:2],
        "Unexpected ZIP layout",
    )
    magic, version, n, trailer = struct.unpack_from(">4sQQI", header, start)
    require((magic, version, 24 + n + trailer) == (b"CrAU", 2, size), "Unexpected full OTA manifest")
    meta = header[start : start + 24 + n]
    attrs = dict(line.split("=", 1) for line in properties.decode("ascii").splitlines())
    require(
        digest(meta) == METADATA == base64.b64decode(attrs["METADATA_HASH"], validate=True).hex()
        and int(attrs["METADATA_SIZE"]) == len(meta)
        and int(attrs["FILE_SIZE"]) == length,
        "Inconsistent payload properties",
    )
    payload = meta[24:]
    require(one(payload, 3) == BLOCK, "Unexpected block size")
    return payload
