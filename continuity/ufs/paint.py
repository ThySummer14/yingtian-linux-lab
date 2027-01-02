"""Read the fixed two-layer sample and check what Sway actually presented to grim."""

import hashlib
import io
import os
import subprocess
import zipfile
from xml.etree import ElementTree

import pygame


def show(canvas, image, state):
    canvas.blit(image, (0, 0))
    pygame.display.flip()
    pixels = pygame.image.tobytes(canvas, "RGB")
    # A screencopy request completes on a compositor frame. The first can still be the terminal.
    while True:
        pygame.event.pump()
        frame = subprocess.check_output(["grim", "-o", "HEADLESS-1", "-t", "ppm", "-"])
        header = b"P6\n960 640\n255\n"
        if len(frame) != len(header) + len(pixels) or not frame.startswith(header):
            raise ValueError("Unexpected compositor frame")
        if frame.endswith(pixels):
            break
    print("YUFS", state, hashlib.sha256(pixels).hexdigest(), file=events, flush=True)


def wait_for(kind, field, value):
    while True:
        event = pygame.event.wait()
        if event.type == pygame.QUIT:
            raise ValueError("The viewer closed before the next input")
        if event.type == kind and getattr(event, field) == value:
            return


with open(os.environ["HOME"] + "/events", "w") as events:
    pygame.display.init()
    canvas = pygame.display.set_mode((960, 640), pygame.FULLSCREEN)
    if pygame.display.get_driver() != "wayland" or canvas.get_size() != (960, 640):
        raise ValueError("Expected a 1:1 Wayland surface")
    with zipfile.ZipFile("/home/studio/layers.ora") as sample:
        layers = ElementTree.fromstring(sample.read("stack.xml")).findall("./stack/layer")
        if [layer.get("name") for layer in layers] != ["彩环", "底板"]:
            raise ValueError("Unexpected drawing")
        rings, base = [pygame.image.load(io.BytesIO(sample.read(layer.attrib["src"]))) for layer in layers]
    merged = base.copy()
    merged.blit(rings, (0, 0))
    show(canvas, merged, "both")
    wait_for(pygame.MOUSEBUTTONDOWN, "button", 1)
    show(canvas, base, "base")
    wait_for(pygame.KEYDOWN, "key", pygame.K_q)
    pygame.display.quit()
    print("YUFS keyboard q", file=events)
