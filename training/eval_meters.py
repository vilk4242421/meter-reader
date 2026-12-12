"""Оценка распознавания на папке фото с truth.json (точность целого показания и по разрядам)."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.services.recognition import recognize_file  # noqa: E402


def main(folder):
    truth = json.load(open(os.path.join(folder, "truth.json")))
    ok = dig_ok = dig_all = 0
    t0 = time.time()
    for name, t in sorted(truth.items()):
        r = recognize_file(os.path.join(folder, name), t["digits_int"], t["digits_frac"])
        exp = t["value"].replace(".", "")
        got = r.digits.replace(".", "")
        good = got == exp
        ok += good
        dig_all += len(exp)
        dig_ok += sum(a == b for a, b in zip(got, exp)) if got else 0
        print(f"{'OK ' if good else 'ERR'} {name}: ожидалось {t['value']}, получено {r.digits or '-'} "
              f"(уверенность {r.confidence:.2f}) {r.error[:50]}")
    n = len(truth)
    print(f"\nПоказание целиком: {ok}/{n} = {ok / n:.1%};  по разрядам: {dig_ok / dig_all:.1%};  "
          f"среднее время {1000 * (time.time() - t0) / n:.0f} мс/фото")


if __name__ == "__main__":
    main(sys.argv[1])
