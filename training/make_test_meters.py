"""Генерация синтетических фотографий счётчиков с известным показанием
для проверки всего пайплайна распознавания (tests/ и docs/).

python make_test_meters.py --out ../tests/meters --n 40
"""
import argparse
import json
import os
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import synth


def _font(size, bold=True):
    f = random.choice([p for p in synth.FONTS if ("Bold" in p) == bold] or synth.FONTS)
    return ImageFont.truetype(f, size)


def render_meter(kind, digits_int, digits_frac, value_str, seed=None):
    rnd = random.Random(seed)
    random.seed(seed)
    W, H = 1200, 900
    wall = np.full((H, W, 3), [rnd.randint(90, 220)] * 3, np.uint8)
    wall = np.clip(wall + np.random.normal(0, 12, wall.shape), 0, 255).astype(np.uint8)
    img = Image.fromarray(wall)
    d = ImageDraw.Draw(img)
    n = digits_int + digits_frac
    cell_w, cell_h, gap = 52, 78, 8
    win_w = n * cell_w + (n - 1) * gap + 30
    cx, cy = W // 2, H // 2
    if kind == "water":
        r = 330
        d.ellipse([cx - r - 30, cy - r - 30, cx + r + 30, cy + r + 30], fill=(rnd.randint(150, 200),) * 3)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(245, 245, 240) if rnd.random() < .6 else (215, 230, 245))
        d.text((cx - 60, cy - 220), "СВК-15", font=_font(48), fill=(30, 30, 30))
        d.text((cx + win_w // 2 + 10, cy - 20), "м³", font=_font(44), fill=(20, 20, 20))
        d.text((cx - 120, cy + 120), f"№ {rnd.randint(10**7, 10**8 - 1)}", font=_font(36, False), fill=(40, 40, 40))
        for a in range(0, 360, 36):  # мелкие стрелочные шкалы
            px = int(cx + 150 * np.cos(np.radians(a)) * 0.0) - 80
        d.ellipse([cx - 60, cy + 180, cx + 20, cy + 260], outline=(40, 40, 40), width=3)
        d.line([cx - 20, cy + 220, cx + 5, cy + 195], fill=(200, 0, 0), width=4)
        body_bg = (20, 20, 20)
    else:
        d.rectangle([cx - 420, cy - 330, cx + 420, cy + 330], fill=(rnd.randint(200, 235),) * 3, outline=(60, 60, 60), width=6)
        d.text((cx - 200, cy - 280), "СО-505 ~220В 10-40А", font=_font(40), fill=(20, 20, 20))
        d.text((cx + win_w // 2 + 10, cy - 20), "кВт·ч", font=_font(40), fill=(20, 20, 20))
        d.text((cx - 300, cy + 150), f"№ {rnd.randint(10**6, 10**7 - 1)}  1600 imp/kWh", font=_font(34, False), fill=(30, 30, 30))
        body_bg = (240, 240, 240) if rnd.random() < .5 else (25, 25, 25)
    x0 = cx - win_w // 2
    d.rectangle([x0, cy - cell_h // 2 - 15, x0 + win_w, cy + cell_h // 2 + 15], fill=(60, 60, 60))
    digits = value_str.replace(".", "")
    font = _font(64)
    for i, ch in enumerate(digits):
        x = x0 + 15 + i * (cell_w + gap)
        frac = i >= digits_int
        bg = (200, 20, 25) if frac else body_bg
        fg = (250, 250, 250) if (frac or sum(body_bg) < 300) else (15, 15, 15)
        d.rectangle([x, cy - cell_h // 2, x + cell_w, cy + cell_h // 2], fill=bg)
        bb = d.textbbox((0, 0), ch, font=font)
        d.text((x + (cell_w - (bb[2] - bb[0])) / 2 - bb[0], cy - (bb[3] - bb[1]) / 2 - bb[1]), ch, font=font, fill=fg)
    arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    # «фотография»: перспектива, поворот, масштаб, освещение, шум, размытие
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    j = 0.07
    dst = src + np.float32([[rnd.uniform(-j, j) * W, rnd.uniform(-j, j) * H] for _ in range(4)])
    m = cv2.getPerspectiveTransform(src, dst)
    rot = cv2.getRotationMatrix2D((W / 2, H / 2), rnd.uniform(-8, 8), rnd.uniform(0.7, 1.15))
    arr = cv2.warpPerspective(arr, m, (W, H), borderMode=cv2.BORDER_REFLECT)
    arr = cv2.warpAffine(arr, rot, (W, H), borderMode=cv2.BORDER_REFLECT)
    g = np.linspace(rnd.uniform(0.6, 1.0), rnd.uniform(1.0, 1.3), W)[None, :, None]
    arr = np.clip(arr * g * rnd.uniform(0.7, 1.1), 0, 255).astype(np.uint8)
    arr = cv2.GaussianBlur(arr, (rnd.choice([1, 3, 5]),) * 2, 0)
    arr = np.clip(arr + np.random.normal(0, rnd.uniform(2, 9), arr.shape), 0, 255).astype(np.uint8)
    return arr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    truth = {}
    random.seed(a.seed)
    for i in range(a.n):
        kind = "water" if i % 2 == 0 else "electricity"
        di, df = (5, 3) if kind == "water" else (random.choice([5, 6]), 1)
        v = "".join(str(random.randint(0, 9)) for _ in range(di)) + ("." + "".join(str(random.randint(0, 9)) for _ in range(df)) if df else "")
        img = render_meter(kind, di, df, v, seed=a.seed + i)
        name = f"{kind}_{i:02d}.jpg"
        cv2.imwrite(os.path.join(a.out, name), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        truth[name] = {"kind": kind, "digits_int": di, "digits_frac": df, "value": v}
    with open(os.path.join(a.out, "truth.json"), "w") as f:
        json.dump(truth, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
