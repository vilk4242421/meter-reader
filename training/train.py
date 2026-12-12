"""Обучение CNN распознавания разряда счётчика и экспорт в ONNX.

Данные:
  * реальные кропы разрядов из открытого датасета jomjol/neural-network-digital-counter-readout
    (MIT), путь передаётся аргументом --real;
  * синтетические разряды (synth.py) — цифры разными шрифтами, переходы барабана, фон.

Запуск:
  python train.py --real ../../nn/03_data_resize_all-use_for_training --out ../app/ml/digits.onnx
"""
import argparse
import os
import random
import re

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

import synth

NUM_CLASSES = 12


class DigitNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.c1 = nn.Conv2d(1, 24, 3, padding=1)
        self.b1 = nn.BatchNorm2d(24)
        self.c2 = nn.Conv2d(24, 48, 3, padding=1)
        self.b2 = nn.BatchNorm2d(48)
        self.c3 = nn.Conv2d(48, 64, 3, padding=1)
        self.b3 = nn.BatchNorm2d(64)
        self.fc1 = nn.Linear(64 * 4 * 3, 128)
        self.drop = nn.Dropout(0.3)
        self.fc2 = nn.Linear(128, NUM_CLASSES)

    def forward(self, x):
        x = F.max_pool2d(F.relu(self.b1(self.c1(x))), 2)   # 16x10
        x = F.max_pool2d(F.relu(self.b2(self.c2(x))), 2)   # 8x5
        x = F.max_pool2d(F.relu(self.b3(self.c3(x))), 2, ceil_mode=True)  # 4x3
        x = torch.flatten(x, 1)
        return self.fc2(self.drop(F.relu(self.fc1(x))))


def label_from_name(name):
    m = re.match(r"\s*(NaN|N|\d)", name)
    if not m:
        return None
    t = m.group(1)
    return 10 if t in ("NaN", "N") else int(t)


def load_real(path):
    X, Y = [], []
    for f in sorted(os.listdir(path)):
        y = label_from_name(f)
        im = cv2.imread(os.path.join(path, f), cv2.IMREAD_GRAYSCALE)
        if y is None or im is None:
            continue
        X.append(cv2.resize(im, (20, 32), interpolation=cv2.INTER_AREA))
        Y.append(y)
    return np.array(X), np.array(Y)


def aug_real(im):
    """Лёгкая аугментация реальных кропов."""
    h, w = im.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), random.uniform(-6, 6), random.uniform(0.9, 1.1))
    m[:, 2] += [random.uniform(-1.5, 1.5), random.uniform(-1.5, 1.5)]
    im = cv2.warpAffine(im, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
    im = cv2.convertScaleAbs(im, alpha=random.uniform(0.6, 1.4), beta=random.uniform(-40, 40))
    if random.random() < 0.3:
        im = 255 - im  # инверсия: белое на чёрном <-> чёрное на белом
    return im


def normalize(batch):
    x = batch.astype(np.float32) / 255.0
    return torch.from_numpy(x[:, None])


def make_epoch(real_x, real_y, n_synth, real_rep):
    xs, ys = [], []
    for _ in range(n_synth):
        im, c = synth.sample()
        xs.append(im)
        ys.append(c)
    for _ in range(real_rep):
        for im, c in zip(real_x, real_y):
            xs.append(aug_real(im))
            ys.append(c)
    xs, ys = np.array(xs), np.array(ys)
    p = np.random.permutation(len(xs))
    return xs[p], ys[p]


def evaluate(model, x, y):
    model.eval()
    with torch.no_grad():
        pred = model(normalize(x)).argmax(1).numpy()
    return float((pred == y).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=14)
    ap.add_argument("--synth", type=int, default=12000)
    args = ap.parse_args()

    torch.set_num_threads(2)
    random.seed(1)
    np.random.seed(1)
    torch.manual_seed(1)

    rx, ry = load_real(args.real)
    idx = np.random.permutation(len(rx))
    nval = len(rx) // 6
    vx, vy = rx[idx[:nval]], ry[idx[:nval]]
    tx, ty = rx[idx[nval:]], ry[idx[nval:]]
    print(f"real: train {len(tx)}, val {len(vx)}")

    sx, sy = zip(*[synth.sample() for _ in range(3000)])
    sx, sy = np.array(sx), np.array(sy)

    model = DigitNet()
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-3, total_steps=args.epochs * 200)
    for ep in range(args.epochs):
        model.train()
        ex, ey = make_epoch(tx, ty, args.synth, real_rep=6)
        bs = len(ex) // 200
        tot = 0.0
        for i in range(200):
            xb = normalize(ex[i * bs:(i + 1) * bs])
            yb = torch.from_numpy(ey[i * bs:(i + 1) * bs]).long()
            loss = F.cross_entropy(model(xb), yb, label_smoothing=0.05)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            tot += loss.item()
        print(f"epoch {ep + 1}: loss {tot / 200:.3f}  real-val {evaluate(model, vx, vy):.3f}  "
              f"synth-val {evaluate(model, sx, sy):.3f}", flush=True)

    model.eval()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    dummy = torch.zeros(1, 1, 32, 20)
    torch.onnx.export(model, dummy, args.out, input_names=["input"], output_names=["logits"],
                      dynamic_axes={"input": {0: "n"}, "logits": {0: "n"}}, opset_version=13, dynamo=False)
    print("saved", args.out, os.path.getsize(args.out), "bytes")


if __name__ == "__main__":
    main()
