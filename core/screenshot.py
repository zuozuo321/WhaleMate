"""从微信浅色截图定位气泡，只将气泡交给 Windows 本地 OCR。"""

import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image
from app.paths import ROOT


def bubbles(image):
    # 气泡上下边缘各有一段连续的纯色。按左右边界聚合，忽略头像和联系人栏。
    colors = [("我", (157, 242, 159)), ("大肥鱼", (238, 238, 240))]
    found = []
    for name, color in colors:
        channels = [
            band.point(lambda v, target=t: 255 if abs(v - target) <= 2 else 0)
            for band, t in zip(image.split(), color)
        ]
        from PIL import ImageChops

        mask = ImageChops.darker(ImageChops.darker(*channels[:2]), channels[2])
        data = mask.tobytes()
        width = image.width
        groups = {}
        for y in range(image.height):
            for match in re.finditer(b"\\xff{65,}", data[y * width : (y + 1) * width]):
                left, right = match.span()
                if right - left > width * 0.94:
                    continue
                groups.setdefault((left, right), []).append(y)
        for (left, right), ys in groups.items():
            top = last = ys[0]
            for y in ys[1:] + [ys[-1] + 100]:
                if y - last > 26:
                    if last - top >= 22:
                        found.append((top, left, right, last + 1, name))
                    top = y
                last = y
    # 完整窗口左侧的联系人列表是连续的灰色区域。
    barrier = 0
    for x in range(0, image.width // 2, 3):
        pixels = [image.getpixel((x, y)) for y in range(0, image.height, 10)]
        if (
            sum(215 <= r < 245 and abs(r - g) < 5 and abs(r - b) < 7 for r, g, b in pixels)
            > len(pixels) * 0.58
        ):
            barrier = x
    result = []
    for box in sorted(found):
        top, left, right, bottom, name = box
        if left < barrier or any(
            t <= top and l <= left and r >= right and b >= bottom for t, l, r, b, _ in result
        ):
            continue
        result.append(box)
    return result


def recognize(path):
    with Image.open(path) as source:
        if max(source.size) > 5000 or source.width * source.height > 12000000:
            raise ValueError("请裁剪截图后重试")
        image = source.convert("RGB")
    boxes = bubbles(image)
    if not boxes or len(boxes) > 100:
        raise ValueError("请使用微信浅色主题的原始聊天截图")
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for index, (top, left, right, bottom, name) in enumerate(boxes):
            crop = image.crop((left, top, right, bottom))
            file = Path(tmp) / f"{index}.png"
            crop.resize((crop.width * 2, crop.height * 2)).save(file)
            files.append((name, file))
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-File", str(ROOT / "scripts/ocr.ps1")],
            cwd=tmp,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=True,
            timeout=60,
        )
        lines = []
        for name, file in files:
            text = Path(str(file) + ".txt").read_text("utf-8-sig").replace(" ", "")
            if text and not re.fullmatch(r".{0,2}\d{1,2}[\"”″’']*", text):
                lines.append(name + "：" + text)
        return "\n".join(lines)
