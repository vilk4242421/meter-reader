"""Генератор синтетических изображений разрядов барабанного счётчика.

Классы:
  0..9  — цифра в окне разряда;
  10    — переход (барабан между двумя цифрами);
  11    — «не цифра» (фон, надписи, половинки цифр, края окна).

Выход: серое изображение 32x20 (как у реальных данных jomjol).
"""
import glob
import os
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
FONTS = sorted(glob.glob(os.path.join(FONT_DIR, "*.tt*")) + glob.glob(os.path.join(FONT_DIR, "*.otf")))
OUT_H, OUT_W = 32, 20
CELL_H, CELL_W = 96, 60
LETTERS = "АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЭЮЯkWhм³ABCDEFHKLMNPRSTUVXYZ№-:.,/()"

_font_cache = {}


def _font(path, size):
    key = (path, size)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(path, size)
    return _font_cache[key]


def _colors():
    r = random.random()
    if r < 0.35:   # белые цифры на чёрном барабане
        bg, fg = random.randint(0, 60), random.randint(170, 255)
        return (bg, bg, bg), (fg, fg, fg)
    if r < 0.6:    # чёрные цифры на белом
        bg, fg = random.randint(160, 255), random.randint(0, 80)
        return (bg, bg, bg), (fg, fg, fg)
    if r < 0.8:    # белые на красном (дробная часть)
        return (random.randint(120, 220), random.randint(0, 50), random.randint(0, 50)), \
               (random.randint(200, 255),) * 3
    # случайные контрастные
    a = random.randint(0, 255)
    b = (a + random.randint(90, 165)) % 256
    return (a, a, a), (b, b, b)


def _glyph_strip(chars, font_path, size, pitch, fg, bg, width):
    """Вертикальная лента символов с шагом pitch (как на барабане)."""
    h = pitch * len(chars)
    img = Image.new("RGB", (width, h), bg)
    d = ImageDraw.Draw(img)
    f = _font(font_path, size)
    for i, ch in enumerate(chars):
        bbox = d.textbbox((0, 0), ch, font=f)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = (width - tw) / 2 - bbox[0]
        y = i * pitch + (pitch - th) / 2 - bbox[1]
        d.text((x, y), ch, font=f, fill=fg)
    return np.array(img)


def _augment(img):
    h, w = img.shape[:2]
    # перспектива/поворот/масштаб
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    j = 0.08
    dst = src + np.float32([[random.uniform(-j, j) * w, random.uniform(-j, j) * h] for _ in range(4)])
    m = cv2.getPerspectiveTransform(src, dst)
    img = cv2.warpPerspective(img, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
    # освещение
    alpha = random.uniform(0.5, 1.4)
    beta = random.uniform(-50, 50)
    img = cv2.convertScaleAbs(img, alpha=alpha, beta=beta)
    # градиент освещения / блик
    if random.random() < 0.4:
        g = np.linspace(random.uniform(0.5, 1.0), random.uniform(1.0, 1.4), w if random.random() < .5 else h)
        g = g[None, :, None] if len(g) == w else g[:, None, None]
        img = np.clip(img * g, 0, 255).astype(np.uint8)
    if random.random() < 0.5:
        k = random.choice([3, 5, 7])
        img = cv2.GaussianBlur(img, (k, k), 0)
    if random.random() < 0.5:
        n = np.random.normal(0, random.uniform(3, 18), img.shape)
        img = np.clip(img + n, 0, 255).astype(np.uint8)
    if random.random() < 0.5:
        q = random.randint(15, 70)
        _, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
        img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return img


def _to_out(img):
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) if img.ndim == 3 else img
    return cv2.resize(g, (OUT_W, OUT_H), interpolation=cv2.INTER_AREA)


def _add_frame(img, bg):
    """Тёмные/светлые перегородки между окнами разрядов."""
    h, w = img.shape[:2]
    if random.random() < 0.6:
        c = random.randint(0, 255)
        lw = random.randint(0, int(w * 0.12))
        rw = random.randint(0, int(w * 0.12))
        if lw:
            img[:, :lw] = c
        if rw:
            img[:, w - rw:] = c
    if random.random() < 0.3:
        c = random.randint(0, 255)
        th = random.randint(0, int(h * 0.08))
        if th:
            img[:th] = c
            img[h - th:] = c
    return img


def digit_sample(label=None):
    """Возвращает (img32x20, класс)."""
    font = random.choice(FONTS)
    bg, fg = _colors()
    size = int(CELL_H * random.uniform(0.55, 0.8))
    pitch = int(size * random.uniform(1.05, 1.5))
    width = int(size * random.uniform(0.7, 1.0))
    d = random.randint(0, 9)
    # смещение барабана: 0 — цифра d по центру, 1 — цифра d+1 по центру
    r = random.random()
    if label == 10 or (label is None and r < 0.15):
        off, cls = random.uniform(0.3, 0.7), 10
    else:
        off = random.choice([random.uniform(0, 0.17), random.uniform(0.83, 1.0)])
        cls = d if off < 0.5 else (d + 1) % 10
    chars = [str((d - 1) % 10), str(d), str((d + 1) % 10), str((d + 2) % 10)]
    strip = _glyph_strip(chars, font, size, pitch, fg, bg, width)
    y0 = int(pitch * (1 + off) + pitch / 2 - CELL_H / 2)
    y0 = max(0, min(strip.shape[0] - CELL_H, y0))
    win_h = int(min(CELL_H, pitch * random.uniform(0.95, 1.4)))
    cy = y0 + CELL_H // 2
    crop = strip[max(0, cy - win_h // 2): cy + win_h // 2]
    # окно немного шире/уже цифры, с небольшим горизонтальным сдвигом
    pad = int(width * random.uniform(0.0, 0.35))
    crop = cv2.copyMakeBorder(crop, 0, 0, pad, pad, cv2.BORDER_CONSTANT, value=bg)
    sx = int(crop.shape[1] * random.uniform(-0.08, 0.08))
    crop = np.roll(crop, sx, axis=1)
    crop = cv2.resize(crop, (CELL_W, CELL_H))
    crop = _add_frame(crop, bg)
    return _to_out(_augment(crop)), cls


def background_sample():
    """Класс 11: всё, что не является целой цифрой в окне."""
    bg, fg = _colors()
    r = random.random()
    font = random.choice(FONTS)
    if r < 0.2:
        # край окна счётчика: светлая панель / тёмная рамка / вертикальные перегородки во всю высоту
        a, b = (bg, fg) if random.random() < 0.5 else (fg, bg)
        crop = np.full((CELL_H, CELL_W, 3), a, np.uint8)
        x = random.randint(5, CELL_W - 5)
        if random.random() < 0.5:
            crop[:, x:] = b
        else:
            bw = random.randint(4, 16)
            crop[:, x:x + bw] = b
        if random.random() < 0.5:  # краешек соседней цифры
            img = Image.fromarray(crop)
            dd = ImageDraw.Draw(img)
            f = _font(font, int(CELL_H * random.uniform(0.55, 0.8)))
            side = random.choice([-1, 1])
            dd.text((side * CELL_W * random.uniform(0.6, 0.8) + 5, CELL_H * 0.12), str(random.randint(0, 9)),
                    font=f, fill=tuple(int(v) for v in fg))
            crop = np.array(img)
    elif r < 0.45:
        # половинки соседних цифр (сдвиг окна на полразряда) — важно для поиска строки
        size = int(CELL_H * random.uniform(0.55, 0.8))
        img = Image.new("RGB", (CELL_W * 3, CELL_H), bg)
        d = ImageDraw.Draw(img)
        f = _font(font, size)
        step = int(CELL_W * random.uniform(0.85, 1.1))
        for i in range(4):
            d.text((i * step, CELL_H * 0.12), str(random.randint(0, 9)), font=f, fill=fg)
        arr = np.array(img)
        x = int(step * random.uniform(0.4, 0.6)) + random.choice([0, step])
        crop = arr[:, x:x + CELL_W]
        if crop.shape[1] < CELL_W:
            crop = cv2.resize(crop, (CELL_W, CELL_H))
    elif r < 0.65:
        # буквы и надписи
        img = Image.new("RGB", (CELL_W, CELL_H), bg)
        d = ImageDraw.Draw(img)
        f = _font(font, int(CELL_H * random.uniform(0.3, 0.75)))
        s = "".join(random.choice(LETTERS) for _ in range(random.randint(1, 3)))
        d.text((random.randint(-10, 10), random.randint(0, 30)), s, font=f, fill=fg)
        crop = np.array(img)
    elif r < 0.82:
        # линии, рамки, винты, блики
        crop = np.full((CELL_H, CELL_W, 3), bg, np.uint8)
        for _ in range(random.randint(1, 4)):
            c = tuple(int(v) for v in fg)
            kind = random.random()
            if kind < 0.4:
                cv2.line(crop, (random.randint(0, CELL_W), random.randint(0, CELL_H)),
                         (random.randint(0, CELL_W), random.randint(0, CELL_H)), c, random.randint(2, 10))
            elif kind < 0.7:
                cv2.circle(crop, (random.randint(0, CELL_W), random.randint(0, CELL_H)),
                           random.randint(5, 40), c, random.choice([-1, 3]))
            else:
                cv2.rectangle(crop, (random.randint(0, 30), random.randint(0, 40)),
                              (random.randint(30, 60), random.randint(50, 96)), c, random.choice([-1, 4]))
    else:
        # шум/текстура/пустое окно
        crop = np.full((CELL_H, CELL_W, 3), bg, np.uint8)
        noise = np.random.normal(0, random.uniform(5, 50), crop.shape)
        crop = np.clip(crop + noise, 0, 255).astype(np.uint8)
        crop = cv2.GaussianBlur(crop, (9, 9), 0)
    return _to_out(_augment(crop)), 11


def sample():
    r = random.random()
    if r < 0.72:
        return digit_sample()
    return background_sample()


if __name__ == "__main__":
    ims = []
    for i in range(64):
        im, c = sample()
        im = cv2.cvtColor(cv2.resize(im, (60, 96), interpolation=cv2.INTER_NEAREST), cv2.COLOR_GRAY2BGR)
        cv2.putText(im, str(c), (2, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        ims.append(im)
    rows = [np.hstack(ims[i:i + 16]) for i in range(0, 64, 16)]
    cv2.imwrite("/tmp/synth.png", np.vstack(rows))
