"""Демонстрационные фото для видеоролика и тестов (синтетические счётчики с известными показаниями)."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from make_test_meters import render_meter  # noqa: E402
from app.services.recognition import recognize  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def make(path, kind, di, df, value, start_seed):
    for seed in range(start_seed, start_seed + 200):
        img = render_meter(kind, di, df, value, seed=seed)
        cv2.imwrite(path, img, [cv2.IMWRITE_JPEG_QUALITY, 82])
        r = recognize(cv2.imread(path), di, df)  # проверяем уже сжатый JPEG, как его увидит сервер
        if r.digits == value and not r.uncertain:
            print("ok", path, value, "seed", seed)
            return
    raise SystemExit(f"не удалось сгенерировать {path}")


make(os.path.join(ROOT, "tests/data/water_demo.jpg"), "water", 5, 3, "00123.456", 100)
rng = np.random.default_rng(0)
img = np.clip(np.full((900, 1200, 3), 150, np.uint8) + rng.normal(0, 12, (900, 1200, 3)), 0, 255).astype(np.uint8)
cv2.imwrite(os.path.join(ROOT, "tests/data/no_meter.jpg"), img)

# серия для демонстрации истории, графика и аномалий (вода: 30 дней между снятиями)
water = ["00123.456", "00133.512", "00143.904", "00172.118", "00181.950"]   # 4-е — резкий рост
for i, v in enumerate(water):
    make(os.path.join(ROOT, f"samples/water_{i + 1}_{v}.jpg"), "water", 5, 3, v, 300 + 50 * i)
for i, v in enumerate(["012345.6", "012498.2", "012650.9"]):
    make(os.path.join(ROOT, f"samples/electricity_{i + 1}_{v}.jpg"), "electricity", 6, 1, v, 700 + 50 * i)
cv2.imwrite(os.path.join(ROOT, "samples/no_meter.jpg"), img)
