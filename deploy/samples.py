"""Original, portable test inputs. No personal files, device access or executable models."""

import hashlib
import io
import math
import struct
import zipfile
import zlib
from importlib.resources import files

from .common import file_sha, new_dir, publish, require

WIDTH, HEIGHT = 960, 640
BACKGROUND = (245, 245, 239, 255)
PALETTE = {
    "Pine": (22, 59, 53),
    "Jade": (40, 151, 124),
    "Ivory": (249, 243, 213),
    "Coral": (230, 92, 66),
    "Honey": (248, 188, 66),
    "Blue": (44, 94, 196),
}
README = """Yingtian  /  同一组素材，三个观察点

1   在浏览器打开 screen.html，拖动彩色卡片，松手后观察重叠处和圆角。
    在空白处试笔。浏览器报告的压力变化和画面回调不能代替应用内的笔压和实际显示帧率。

2   用 Krita 打开 layers.ora。画稿有底板、彩环两个图层。
    隐藏彩环后，底板上的细线和六种色块应该保留。重新显示，再和 reference.png 对照。
    新建图层，用自己的笔沿着圆弧试轻重、慢速和斜线。另存新文件，再打开确认。

3   保持 studio.obj 和 studio.mtl 在同一目录。在 Blender 的空场景里导入 Wavefront OBJ。
    切换材质预览。中央是一颗珊瑚色球，周围是三圈小球。转动、停住、切换应用再返回。
    记录你用的入口和窗口大小。米粒菜单、系统图标、命令行可能使用不同程序和驱动。

切换系统前另存文件并试恢复。回到安卓后检查触摸、网络和导出的文件。
这些测试不包含系统镜像和第三方素材。请勿分享含有个人内容的截图、原始日志或画稿。
"""


def png(rows):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
        + chunk(b"IEND", b"")
    )


def drawing():
    # Scanlines have a one-byte filter code. The opaque base provides an exact RGB reference.
    colors = [bytes(c + (255,)) for c in PALETTE.values()]
    paper, grid, center = bytes(BACKGROUND), bytes((219, 225, 216, 255)), bytes((159, 181, 167, 255))
    guides = b"".join(grid if i % 32 == 0 else paper for i in range(WIDTH))
    base, ink, composite = [], [], []
    for y in range(HEIGHT):
        row = bytearray(grid * WIDTH if y % 32 == 0 else guides)
        row[480 * 4 : 481 * 4] = center
        if y == 288:
            row[:] = center * WIDTH
        if 544 <= y < 592:
            for i, color in enumerate(colors):
                x = 64 + 140 * i
                row[x * 4 : (x + 132) * 4] = color * 132
        base.append(b"\0" + row)
        layer = bytearray(4 * WIDTH)
        for cx, cy, radius, color in (
            (350, 287, 182, colors[5]),
            (610, 287, 182, colors[3]),
            (480, 287, 102, colors[1]),
        ):
            delta = abs(y - cy)
            if delta > radius:
                continue
            far = math.isqrt(radius**2 - delta**2)
            near = math.isqrt((radius - 34) ** 2 - delta**2) if delta < radius - 34 else 0
            for start, end in ((cx - far, cx - near + 1), (cx + near, cx + far + 1)):
                layer[start * 4 : end * 4] = row[start * 4 : end * 4] = color * (end - start)
        ink.append(b"\0" + layer)
        composite.append(b"\0" + row)
    merged = png(composite)
    stack = (
        f'<image w="{WIDTH}" h="{HEIGHT}" version="0.0.3"><stack>'
        '<layer name="彩环" src="data/rings.png" opacity="1.0"/>'
        '<layer name="底板" src="data/base.png" opacity="1.0"/>'
        "</stack></image>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, value in (
            ("mimetype", b"image/openraster"),
            ("stack.xml", stack.encode()),
            ("data/base.png", png(base)),
            ("data/rings.png", png(ink)),
            ("mergedimage.png", merged),
        ):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            archive.writestr(info, value)
    return {"layers.ora": buf.getvalue(), "reference.png": merged}


def model():
    # Y up. Shared vertices at the poles avoid zero-area triangles.
    lines = ["mtllib studio.mtl"]
    count = 0

    def vertex(x, y, z):
        nonlocal count
        count += 1
        lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
        return count

    def face(*indices):
        lines.append("f " + " ".join(map(str, indices)))

    def bead(label, material, x, z, r, n):
        lines.extend(["o " + label, "usemtl " + material, "s 1"])
        bottom = vertex(x, 0, z)
        prev = None
        for j in range(1, n // 2):
            phi = 2 * math.pi * j / n
            ring = [
                vertex(
                    x + r * math.sin(phi) * math.cos(i * 2 * math.pi / n),
                    r * (1 - math.cos(phi)),
                    z + r * math.sin(phi) * math.sin(i * 2 * math.pi / n),
                )
                for i in range(n)
            ]
            for i, a in enumerate(ring):
                if prev:
                    face(prev[i - 1], ring[i - 1], a, prev[i])
                else:
                    face(bottom, ring[i - 1], a)
            prev = ring
        top = vertex(x, 2 * r, z)
        for i, a in enumerate(prev):
            face(prev[i - 1], top, a)

    bead("Center", "Coral", 0, 0, 0.66, 80)
    palette = ("Jade", "Honey", "Blue", "Ivory", "Pine")
    for j, (d, n, r) in enumerate(((1.03, 12, 0.24), (1.62, 20, 0.20), (2.10, 28, 0.16))):
        for i in range(n):
            a = (i + 0.37 * j) * 2 * math.pi / n
            bead(f"Bead_{j}_{i}", palette[(i + 2 * j) % 5], d * math.cos(a), d * math.sin(a), r, 32)
    materials = []
    for name, color in PALETTE.items():
        rgb = " ".join(f"{(v / 255) ** 2.2:.6f}" for v in color)
        materials.extend(["newmtl " + name, "Kd " + rgb, "Ks 0.24 0.24 0.24", "Ns 96", "illum 2", ""])
    return {"studio.obj": ("\n".join(lines) + "\n").encode(), "studio.mtl": "\n".join(materials).encode()}


def generate(dest):
    inputs = {
        **drawing(),
        **model(),
        "screen.html": files("deploy").joinpath("screen.html").read_bytes(),
        "使用说明.txt": README.encode(),
    }
    new_dir(dest)
    manifest = {}
    for name, body in inputs.items():
        expected = hashlib.sha256(body).hexdigest()
        publish(dest / name, body)
        require(file_sha(dest / name) == expected, "样例输出未能通过回读核对。")
        manifest[name] = expected
    return {
        "sha256": manifest,
        "canvas": [WIDTH, HEIGHT],
        "objects": 61,
        "notice": "已在新目录生成六个离线样例文件。先打开使用说明，练习时另存副本。不会读取设备或个人作品。",
    }
