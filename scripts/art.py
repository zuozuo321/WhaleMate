"""用 SVG 路径绘制原创蓝鲸，Qt 负责栅格化，Pillow 负责 GIF/ICO 编码。"""

import json
from pathlib import Path

from PIL import Image
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "assets"
(OUT / "stickers").mkdir(parents=True, exist_ok=True)


def save(name, body, box="0 0 240 180"):
    xml = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}">{body}</svg>'
    (OUT / name).write_text(xml, encoding="utf8")
    return xml


def render(xml, w=360, h=270):
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(0)
    p = QPainter(img)
    QSvgRenderer(xml.encode()).render(p)
    p.end()
    return Image.frombytes("RGBA", (w, h), bytes(img.bits()))


def whale(face=0, dy=0):
    eyes = [
        "M61 100q7 -13 14 0M123 100q7 -13 14 0",
        "M63 88l12 -4M122 84l12 4",
        "M59 99q9 8 17 0M121 99q9 8 17 0",
        "M57 84l11 -4M125 80l11 4",
        "M59 94l15 -4M123 90l15 4",
        "",
        "M60 96l14 4M121 100l14 -4",
        "M60 98h15M122 98h15",
        "M59 94l15 -6M122 88l15 6",
        "",
    ]
    eye = eyes[face]
    if face not in (0, 2, 6, 7):
        for x in (68, 129):
            eye += f'<ellipse cx="{x}" cy="101" rx="6" ry="8" fill="#163569" stroke="none"/><circle cx="{x - 2}" cy="98" r="2.4" stroke="none" fill="white"/>'
    if eye.startswith("M"):
        a, _, b = eye.partition("<")
        eye = f'<path d="{a}"/>' + ("<" + b if b else "")
    mouth = [
        "M89 106Q98 126 108 106Z",
        "M94 109q5 -5 10 0",
        "M94 108h9",
        "M96 106a4 5 0 1 0 1 0",
        "M90 108q9 9 17 0",
        "M90 106q9 12 17 0",
        "M93 110q9 4 15 -4",
        "M93 108h11",
        "M92 113q7 -8 14 0",
        "M90 107q9 11 17 0",
    ][face]
    return f"""<defs><linearGradient id="o" x2=".38" y2="1"><stop stop-color="#9beaff"/><stop offset=".48" stop-color="#509ffc"/><stop offset="1" stop-color="#3068dc"/></linearGradient></defs>
    <g transform="translate(0 {dy})">
    <path fill="url(#o)" d="M156 110Q201 112 195 79Q171 72 176 50Q200 44 210 68Q219 46 237 51Q239 79 212 83Q207 151 132 150Z"/>
    <path fill="url(#o)" d="M25 107C21 21 162 5 178 98Q189 152 114 159Q32 166 25 107Z"/>
    <path fill="#f4fcff" d="M30 121Q49 108 86 120T171 126Q157 160 102 160Q47 161 30 121"/>
    <path d="M45 71Q53 56 73 52" fill="none" stroke="#dcf8ff" stroke-width="8" stroke-linecap="round"/>
    <circle cx="83" cy="49" r="4" fill="#dcf8ff"/>
    <path fill="#3880ee" d="M145 116Q191 133 165 142Q146 148 137 126Z"/>
    <path fill="#3abef5" d="M99 38Q101 17 83 14C67 10 72 0 86 4Q103 8 103 23Q110 3 125 8C143 14 126 23 119 20Q107 19 105 38Z"/>
    <circle cx="65" cy="24" r="4" fill="#61cfff"/>
    <g fill="#ffa9b9"><ellipse cx="55" cy="112" rx="10" ry="5"/><ellipse cx="141" cy="112" rx="10" ry="5"/></g>
    <g fill="none" stroke="#183567" stroke-linecap="round" stroke-width="4">{eye}<path d="{mouth}" fill="#ff899a" stroke-width="3"/></g></g>"""


logo = save("whale.svg", whale(9))
render(
    save(
        "avatar.svg",
        '<circle fill="#ddf2ff" cx="100" cy="93" r="108"/>' + whale(9),
        "-8 -15 216 216",
    ),
    256,
    256,
).save(OUT / "whale.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
sea = """<defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#dcefff"/><stop offset="1" stop-color="#f3fcff"/></linearGradient></defs>
<rect width="320" height="192" rx="20" fill="url(#sky)"/>
<circle cx="252" cy="44" r="21" fill="#ffdc8b"/>
<path fill="#fff" d="M204 62q-3 -13 12 -13q11 -27 32 -2q21 -7 22 15Z M14 83q0 -11 15 -10q9 -23 26 -3q22 0 20 13Z"/>
<path fill="#94dffc" d="M0 142Q42 124 114 141T250 138T320 133V192H0Z"/>
<path fill="#69bafa" d="M0 145Q32 164 96 150T225 147T320 145V192H0Z"/>
<path fill="#5299f4" d="M0 159Q50 148 126 166T265 164T320 165V192H0Z"/>
<path d="M26 167h22m6 0h6m203 8h33m-160 5h18M225 155h17" stroke="#b6edff" stroke-width="3" stroke-linecap="round"/>
<g stroke="white" stroke-width="2.5" fill="none"><circle cx="57" cy="112" r="6"/><circle cx="84" cy="50" r="4"/><circle cx="264" cy="120" r="5"/></g>
<path fill="#ffbd43" d="M62 24l4 10 9 4-9 3-4 10-4-10-9-3 9-4Z M284 87l3 6 6 3-6 2-3 7-2-7-7-2 7-3Z"/>"""
save(
    "sea.svg",
    sea + '<g transform="translate(67 18) scale(.86)">' + whale(0) + "</g>",
    "0 0 320 192",
)
records = []
for i, (name, keys) in enumerate(
    zip(
        "开心 疑惑 疲惫 惊讶 安慰 期待 得意 无语 委屈 平静".split(),
        "开心/高兴/好耶 什么/为什么/疑惑 累/困/晚安 哇/惊讶 难过/伤心/烦 明天/期待 成功/终于 无语 唉/委屈 你好/早安".split(),
    )
):
    deco = [
        '<path fill="#ffb537" d="M35 29l5 13 12 4-12 5-5 13-5-13-12-5 12-4Z"/>',
        '<path d="M31 40q1-18 15-11t-1 20v7m0 9v1" stroke="#457eea" stroke-width="6" fill="none" stroke-linecap="round"/>',
        '<path d="M21 49h19L21 66h19m7-35h14L47 42h14" stroke="#3876ca" stroke-width="5" fill="none"/>',
        '<path stroke="#f9a943" stroke-width="6" d="M19 44l14 9M29 23l14 18"/>',
        '<path d="M163 50C138 33 164 19 165 34C181 15 192 39 163 50" fill="#ff8fa6"/>',
        '<circle cx="34" cy="40" r="10" fill="#ffd162"/>',
        '<path fill="#ffbd45" d="M136 44l9 -26 6 14 13 -10 -2 18 16 -5 -13 22Z"/>',
        '<path d="M31 60V30m9 25V27m10 18V25" stroke="#6586c2" stroke-width="4"/>',
        '<circle cx="64" cy="113" r="6" fill="#93e8ff"/>',
        '<circle cx="32" cy="39" r="9" stroke="#91dafc" fill="none" stroke-width="4"/>',
    ][i]
    frames = [
        render(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 180">'
            + whale(i, y)
            + deco
            + "</svg>"
        )
        for y in (6, 2, -1, 2)
    ]
    filename = str(i) + (".gif" if i in [0, 4, 5] else ".png")
    if i in [0, 4, 5]:
        frames[0].save(
            OUT / "stickers" / filename,
            save_all=True,
            append_images=frames[1:],
            duration=210,
            loop=0,
            disposal=2,
        )
    else:
        frames[0].save(OUT / "stickers" / filename)
    records.append(
        dict(
            id=str(i),
            filename=filename,
            emotion=name,
            keywords=keys.split("/"),
            description="蓝鲸 · " + name,
            weight=1,
            enabled=True,
        )
    )
(BASE / "config/stickers.json").write_text(
    json.dumps(records, ensure_ascii=False, indent=2), encoding="utf8"
)
