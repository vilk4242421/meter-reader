"""Распознавание показаний барабанного (роликового) счётчика по фотографии.

Алгоритм (блок-схема — docs/algorithm.md):
  1. Нормализация изображения: уменьшение до 1280 px, оттенки серого, CLAHE.
  2. Поиск кандидатов в цифры: MSER + контуры адаптивной бинаризации (обе полярности),
     фильтр по пропорциям и размеру.
  3. Группировка кандидатов в «строки» — цепочки рамок близкой высоты на одной линии.
  4. Для каждой строки: оценка шага разрядов и наклона, нарезка окон разрядов вдоль линии,
     классификация каждого окна нейросетью (ONNX, 12 классов: 0-9, переход, фон).
  5. Выбор непрерывного окна из N разрядов (N = разрядность прибора) с максимальной
     вероятностью «это цифра». Лучшая строка — ответ.
  6. Если цифры не найдены — понятная ошибка; пользователь может выделить область вручную
     (ROI), тогда область делится на N равных разрядов.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from ..config import MODEL_PATH

log = logging.getLogger(__name__)

NUM_CLASSES = 12
TRANSITION, BACKGROUND = 10, 11
MIN_SCORE = 0.45  # минимальная средняя «цифровость» найденной строки
HEIGHT_W = 0.8   # бонус строке за крупный шрифт (барабан — самые крупные цифры)


@dataclass
class RecognitionResult:
    value: float | None
    digits: str                      # например "00123.456"; "?" — неуверенный разряд
    confidence: float                # 0..1
    boxes: list[list[float]] = field(default_factory=list)  # [cx, cy, w, h, angle] в долях изображения
    error: str = ""
    uncertain: list[int] = field(default_factory=list)      # индексы неуверенных разрядов

    def __post_init__(self):  # numpy-типы -> обычные (для JSON и БД)
        self.value = None if self.value is None else float(self.value)
        self.confidence = float(self.confidence)
        self.boxes = [[float(v) for v in b] for b in self.boxes]
        self.uncertain = [int(i) for i in self.uncertain]

    def to_dict(self):
        return {
            "value": self.value, "digits": self.digits, "confidence": round(self.confidence, 3),
            "boxes": self.boxes, "error": self.error, "uncertain": self.uncertain,
        }


class _Model:
    def __init__(self, path):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.sess = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name

    def probs(self, crops: list[np.ndarray]) -> np.ndarray:
        if not crops:
            return np.zeros((0, NUM_CLASSES), np.float32)
        x = np.stack([cv2.resize(c, (20, 32), interpolation=cv2.INTER_AREA) for c in crops])
        x = (x.astype(np.float32) / 255.0)[:, None]
        logits = self.sess.run(None, {self.inp: x})[0]
        e = np.exp(logits - logits.max(1, keepdims=True))
        return e / e.sum(1, keepdims=True)


_model: _Model | None = None


def get_model() -> _Model:
    global _model
    if _model is None:
        _model = _Model(MODEL_PATH)
    return _model


# ---------- геометрия ----------

def _crop_rotated(gray, cx, cy, w, h, angle_deg):
    """Вырезает прямоугольник w×h с центром (cx, cy), повёрнутый на angle_deg, в вертикальное положение."""
    m = cv2.getRotationMatrix2D((cx, cy), angle_deg, 1.0)
    m[0, 2] += w / 2 - cx
    m[1, 2] += h / 2 - cy
    return cv2.warpAffine(gray, m, (max(4, int(round(w))), max(4, int(round(h)))),
                          flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _candidates(gray):
    """Рамки, похожие на цифры: [x, y, w, h]."""
    H, W = gray.shape
    min_h, max_h = max(10, H * 0.02), H * 0.85
    boxes = []
    try:
        mser = cv2.MSER_create(5, int(min_h * min_h * 0.15), int(max_h * max_h * 0.6))
        _, bbs = mser.detectRegions(gray)
        boxes.extend(bbs.tolist() if len(bbs) else [])
    except cv2.error:
        pass
    for inv in (False, True):
        g = 255 - gray if inv else gray
        bs = max(15, (min(H, W) // 20) | 1)
        th = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, bs, -5)
        cnts, _ = cv2.findContours(th, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        boxes.extend(cv2.boundingRect(c) for c in cnts)
    out = []
    for x, y, w, h in boxes:
        if not (min_h <= h <= max_h):
            continue
        if gray[y:y + h, x:x + w].std() < 22:  # шум и однотонные пятна
            continue
        r = h / max(w, 1)
        if 1.05 <= r <= 5.0 or (r > 5.0 and h < max_h * 0.6):  # «1» бывает очень узкой
            out.append((x, y, w, h))
    return _dedupe(out)


def _dedupe(boxes, iou_thr=0.6):
    boxes = sorted(set(boxes), key=lambda b: -b[3])
    kept = []
    for b in boxes:
        bx1, by1, bx2, by2 = b[0], b[1], b[0] + b[2], b[1] + b[3]
        ok = True
        for k in kept:
            ix = max(0, min(bx2, k[0] + k[2]) - max(bx1, k[0]))
            iy = max(0, min(by2, k[1] + k[3]) - max(by1, k[1]))
            inter = ix * iy
            if inter / (b[2] * b[3] + k[2] * k[3] - inter + 1e-6) > iou_thr:
                ok = False
                break
        if ok:
            kept.append(b)
        if len(kept) > 400:
            break
    return kept


def _rows(boxes):
    """Группирует рамки в цепочки (связные компоненты по «соседству в строке»)."""
    n = len(boxes)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    cs = [(b[0] + b[2] / 2, b[1] + b[3] / 2, b[3]) for b in boxes]
    order = sorted(range(n), key=lambda i: cs[i][0])
    for ai, i in enumerate(order):
        xi, yi, hi = cs[i]
        for j in order[ai + 1:]:
            xj, yj, hj = cs[j]
            if xj - xi > 1.8 * max(hi, hj):
                break
            if xj - xi < 0.3 * min(hi, hj):
                continue
            if not (0.72 <= hi / hj <= 1.39):
                continue
            if abs(yj - yi) > 0.3 * (hi + hj) / 2:
                continue
            parent[find(i)] = find(j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(boxes[i])
    rows = [sorted(g, key=lambda b: b[0]) for g in groups.values() if len(g) >= 2]
    rows.sort(key=len, reverse=True)
    return rows[:25]


def _clean_row(row):
    """Убирает из строки внутренние фрагменты цифр (дырки «0», «8») и дубликаты."""
    hmax = float(np.percentile([b[3] for b in row], 80))
    row = [b for b in row if b[3] >= 0.72 * hmax]
    row = sorted(row, key=lambda b: -b[3])
    kept = []
    for b in row:
        c = b[0] + b[2] / 2
        if all(abs(c - (k[0] + k[2] / 2)) > 0.35 * b[3] for k in kept):
            kept.append(b)
    return sorted(kept, key=lambda b: b[0])


def _estimate_pitch(cx, h, wmin=0.0):
    """Шаг разрядов: наибольший шаг, которому кратны расстояния между соседними цифрами
    (устойчиво к пропущенным цифрам и дублям рамок)."""
    dx = np.diff(np.sort(cx))
    if len(dx) == 0:
        return 0.8 * h
    best_p, best_cost = 0.8 * h, 9.0
    for p in np.linspace(1.5 * h, max(0.45 * h, wmin), 90):
        r = dx / p
        resid = np.where(r < 0.4, np.nan, np.where(r < 0.6, 0.5, np.abs(r - np.round(r))))
        resid = resid[~np.isnan(resid)]
        if len(resid) == 0:
            continue
        resid = np.sort(np.minimum(resid, 0.5))
        keep = max(1, int(math.ceil(0.75 * len(resid))))  # 25% «лишних» рамок (фрагменты цифр) не учитываем
        cost = float(np.mean(resid[:keep]))
        if cost < 0.09:
            return float(p)
        if cost < best_cost:
            best_p, best_cost = float(p), cost
    return best_p


def _row_geometry(row):
    cx = np.array([b[0] + b[2] / 2 for b in row], np.float64)
    cy = np.array([b[1] + b[3] / 2 for b in row], np.float64)
    h = float(np.median([b[3] for b in row]))
    if len(row) >= 3 and np.ptp(cx) > 1:
        k, c0 = np.polyfit(cx, cy, 1)
        k = float(np.clip(k, -0.35, 0.35))
        c0 = float(np.mean(cy - k * cx))
    else:
        k, c0 = 0.0, float(cy.mean())
    widths = np.array([b[2] for b in row], np.float64)
    wmin = float(np.percentile(widths, 75)) * 0.95 if len(widths) >= 3 else 0.0
    pitch = _estimate_pitch(cx, h, min(wmin, 1.2 * h))
    pitch = float(np.clip(pitch, 0.45 * h, 1.6 * h))
    return cx, k, c0, h, pitch


# ---------- основной алгоритм ----------

def _decode(probs: np.ndarray, digits_frac: int):
    """Вероятности разрядов -> строка цифр, значение, уверенность."""
    digs, conf, uncertain = [], [], []
    for i, p in enumerate(probs):
        d = int(np.argmax(p[:10]))
        pd = float(p[d] / max(p[:11].sum(), 1e-6))   # уверенность среди «цифровых» классов
        if p[TRANSITION] > p[d] or pd < 0.6:
            uncertain.append(i)
        digs.append(str(d))
        conf.append(pd * (1 - p[BACKGROUND]))
    n_int = len(digs) - digits_frac
    s = "".join(digs[:n_int]) + ("." + "".join(digs[n_int:]) if digits_frac else "")
    value = float(s)
    return s, value, float(np.mean(conf)), uncertain


def _scan(gray, geom, n, pitch_k=1.0, shift=0.0):
    """Нарезает окна разрядов вдоль строки и выбирает лучшее окно из n подряд идущих."""
    cx, k, c0, h, pitch = geom
    pitch = pitch * pitch_k
    angle = math.degrees(math.atan(k))
    cell_h = h * 1.32
    cell_w = float(np.clip(pitch * 0.98, 0.5 * cell_h, 0.85 * cell_h))
    x_start = cx.min() + shift * pitch
    span = int(round((cx.max() - cx.min()) / pitch)) + 1
    ux = math.cos(math.atan(k))
    H, W = gray.shape
    crops, centers = [], []
    for i in range(-n, span + n):
        xx = x_start + i * pitch * ux
        yy = k * xx + c0
        centers.append((xx, yy))
        if cell_w / 2 <= xx < W - cell_w / 2 and 0 <= yy < H:
            crops.append(_crop_rotated(gray, xx, yy, cell_w, cell_h, angle))
        else:
            crops.append(None)
    valid = [i for i, c in enumerate(crops) if c is not None]
    if len(valid) < n:
        return None
    probs = np.zeros((len(crops), NUM_CLASSES), np.float32)
    probs[:, BACKGROUND] = 1.0
    probs[valid] = get_model().probs([crops[i] for i in valid])
    digit_p = 1.0 - probs[:, BACKGROUND]
    # уверенность самой цифры (максимум среди 0-9) — отличает чёткие разряды от «похожего на цифру»
    sharp = probs[:, :10].max(1) / np.maximum(probs[:, :11].sum(1), 1e-6)
    quality = digit_p * (0.5 + 0.5 * sharp)
    best, best_i = -1.0, None
    for i in range(0, len(crops) - n + 1):
        sc = float(np.mean(quality[i:i + n]))
        if i > 0:
            sc -= 0.2 * digit_p[i - 1]
        if i + n < len(crops):
            sc -= 0.1 * digit_p[i + n]
        if sc > best:
            best, best_i = sc, i
    boxes = [[centers[j][0], centers[j][1], cell_w, cell_h, angle] for j in range(best_i, best_i + n)]
    return best, probs[best_i:best_i + n], boxes


def _best_reading(gray, rows, n):
    geoms = []
    for row in rows:
        row = _clean_row(row)
        if len(row) < 2:
            continue
        geoms.append(_row_geometry(row))
    if not geoms:
        return None
    hmax = max(g[3] for g in geoms)
    coarse = []
    for g in geoms:
        r = _scan(gray, g, n)
        if r:
            # барабан обычно содержит самые крупные цифры на циферблате
            coarse.append((r[0] + HEIGHT_W * g[3] / hmax, g))
    if not coarse:
        return None
    coarse.sort(key=lambda t: -t[0])
    best = None
    for _, g in coarse[:3]:
        bonus = HEIGHT_W * g[3] / hmax
        for pk in (0.9, 0.95, 1.0, 1.05, 1.1):
            for sh in (-0.3, -0.15, 0.0, 0.15, 0.3):
                r = _scan(gray, g, n, pk, sh)
                if r and (best is None or r[0] + bonus > best[0]):
                    best = (r[0] + bonus, r)
    return _refine_cells(gray, best[1])


def _refine_cells(gray, found):
    """Точная подстройка каждого окна разряда: небольшие сдвиги по x/y, выбирается самый «чёткий» вариант."""
    score, _probs, boxes = found
    new_probs, new_boxes = [], []
    for cx, cy, w, h, ang in boxes:
        variants, geo = [], []
        for dx in (-0.12, -0.06, 0.0, 0.06, 0.12):
            for dy in (-0.06, 0.0, 0.06):
                a = math.radians(ang)
                x = cx + dx * w * math.cos(a) - dy * h * math.sin(a)
                y = cy + dx * w * math.sin(a) + dy * h * math.cos(a)
                variants.append(_crop_rotated(gray, x, y, w, h, ang))
                geo.append([x, y, w, h, ang])
        pr = get_model().probs(variants)
        sharp = pr[:, :10].max(1) * (1 - pr[:, BACKGROUND])
        # голосование: усредняем вероятности трёх лучших вариантов — устойчивее одного кропа
        top = np.argsort(-sharp)[:3]
        new_probs.append(pr[top].mean(0))
        new_boxes.append(geo[int(top[0])])
    return score, np.array(new_probs), new_boxes


def _prep(img_bgr, max_side=1280):
    h, w = img_bgr.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    if max(h, w) < 700:  # маленький кроп — увеличиваем, чтобы цифры прошли фильтры по размеру
        scale = 1000 / max(h, w)
    if scale != 1.0:
        img_bgr = cv2.resize(img_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    return gray, scale


def recognize(img_bgr: np.ndarray, digits_int: int, digits_frac: int,
              roi: tuple[float, float, float, float] | None = None) -> RecognitionResult:
    """roi — (x, y, w, h) в долях изображения, если пользователь выделил область вручную."""
    n = digits_int + digits_frac
    if img_bgr is None or img_bgr.size == 0:
        return RecognitionResult(None, "", 0.0, error="Файл не является изображением")
    H0, W0 = img_bgr.shape[:2]
    if roi:
        return _recognize_roi(img_bgr, n, digits_frac, roi)

    auto = _recognize_auto(img_bgr, n, digits_frac)
    # узкий кадр (окно счётчика снято крупно) — пробуем считать весь кадр строкой разрядов
    if W0 / H0 >= 2.2:
        whole = _recognize_roi(img_bgr, n, digits_frac, (0.0, 0.0, 1.0, 1.0))
        if auto.value is None or whole.confidence > auto.confidence:
            return whole
    return auto


def _recognize_auto(img_bgr, n, digits_frac):
    H0, W0 = img_bgr.shape[:2]
    gray, scale = _prep(img_bgr)
    cands = _candidates(gray)
    rows = _rows(cands)
    best = _best_reading(gray, rows, n)
    if best is None or best[0] < MIN_SCORE:
        return RecognitionResult(None, "", 0.0 if best is None else max(0.0, best[0]),
                                 error="Не удалось найти циферблат с цифрами. Сфотографируйте окно счётчика "
                                       "ближе и ровнее или выделите область с цифрами вручную.")
    _, probs, boxes = best
    s, value, conf, unc = _decode(probs, digits_frac)
    rel = [[b[0] / scale / W0, b[1] / scale / H0, b[2] / scale / W0, b[3] / scale / H0, b[4]] for b in boxes]
    return RecognitionResult(value, s, conf, rel, uncertain=unc)


def _recognize_roi(img_bgr, n, digits_frac, roi):
    H0, W0 = img_bgr.shape[:2]
    x, y, w, h = roi
    x0, y0 = int(max(0, x) * W0), int(max(0, y) * H0)
    x1, y1 = int(min(1, x + w) * W0), int(min(1, y + h) * H0)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return RecognitionResult(None, "", 0.0, error="Выделенная область слишком мала")
    # берём область с запасом, чтобы окна крайних разрядов можно было сдвигать
    mx, my = int((x1 - x0) / n * 0.4), int((y1 - y0) * 0.15)
    ex0, ey0 = max(0, x0 - mx), max(0, y0 - my)
    ex1, ey1 = min(W0, x1 + mx), min(H0, y1 + my)
    crop = img_bgr[ey0:ey1, ex0:ex1]
    k = 1.0
    if crop.shape[0] < 120:  # мелкие цифры — увеличиваем
        k = 120 / crop.shape[0]
        crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gray)
    # область делится на n равных разрядов, затем каждое окно подстраивается локально
    cw = (x1 - x0) * k / n
    ch = (y1 - y0) * k
    ox, oy = (x0 - ex0) * k, (y0 - ey0) * k
    boxes = [[ox + (i + 0.5) * cw, oy + ch / 2, cw * 0.98, ch, 0.0] for i in range(n)]
    _, probs, boxes = _refine_cells(gray, (0.0, None, boxes))
    s, value, conf, unc = _decode(probs, digits_frac)
    rel = [[(ex0 + b[0] / k) / W0, (ey0 + b[1] / k) / H0, b[2] / k / W0, b[3] / k / H0, 0.0] for b in boxes]
    split = RecognitionResult(value, s, conf, rel, uncertain=unc)
    # внутри выделенной области пробуем и автоматический поиск строки (устойчив к наклону)
    sub = img_bgr[ey0:ey1, ex0:ex1]
    auto = _recognize_auto(sub, n, digits_frac)
    if auto.value is not None and auto.confidence > split.confidence:
        sh, sw = sub.shape[:2]
        auto.boxes = [[(ex0 + b[0] * sw) / W0, (ey0 + b[1] * sh) / H0, b[2] * sw / W0, b[3] * sh / H0, b[4]]
                      for b in auto.boxes]
        return auto
    return split


def recognize_file(path: str, digits_int: int, digits_frac: int, roi=None) -> RecognitionResult:
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        return RecognitionResult(None, "", 0.0, error="Не удалось прочитать изображение (формат не поддерживается)")
    try:
        return recognize(img, digits_int, digits_frac, roi)
    except Exception as e:  # распознавание не должно ронять сервер
        log.exception("recognition failed")
        return RecognitionResult(None, "", 0.0, error=f"Ошибка распознавания: {e}")
