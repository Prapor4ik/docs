#!/usr/bin/env python3
"""shadow_check — сравнение тени SVG-логотипа с тенью оригинала по направлениям.

Для каждого направления (вниз, вправо, влево, вверх) печатает, насколько фон темнее на расстоянии
d px от кромки букв: у оригинала и у отрисованного SVG. Видно, где тень слабее/сильнее и есть ли
она вообще там, где должна быть (сверху её обычно нет).

    python shadow_check.py logo.svg original_x3.png --chromium /путь/к/chrome

SVG должен быть собран png2svg.py (в нём записана область входа, data-origin).
"""
import argparse
import math
import os
import re
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evaluate as E        # noqa: E402
import png2svg as P         # noqa: E402
import shadowfit as SF      # noqa: E402

DS = (2, 3, 4, 6, 8, 10, 15, 20, 30, 40)


def profiles(img, bg, body, s):
    px, py, dd, dk, _ = SF.measure_rays(img, bg, body, s, 14.0)
    ang = np.degrees(np.arctan2(np.gradient(py, axis=1)[:, 0], np.gradient(px, axis=1)[:, 0]))
    out = {}
    for name, a in (('вниз', 90), ('вправо', 0), ('влево', 180), ('вверх', -90)):
        m = np.abs((ang - a + 180) % 360 - 180) < 31
        out[name] = dk[m].mean(0)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('svg'); ap.add_argument('reference')
    ap.add_argument('--chromium', default=None, help='путь к chrome/chromium (если не находится сам)')
    ap.add_argument('--scale', type=float, default=3.0)
    a = ap.parse_args()
    ref = cv2.imread(a.reference, cv2.IMREAD_COLOR).astype(np.float32)
    bg = P.estimate_background(ref)
    L, bL = P.lum(ref), P.lum(bg)
    c = L - bL
    body = (c > 0.58 * np.percentile(c[c > 20], 50)).astype(np.uint8)
    body = cv2.morphologyEx(body, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    t = open(a.svg, encoding='utf-8').read()
    W, H = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', t).groups())
    ox, oy = map(int, re.search(r'data-origin="(\d+) (\d+)"', t).groups())
    canvas = bg.copy()
    canvas[oy:oy + H, ox:ox + W] = E.render(a.svg, bg[oy:oy + H, ox:ox + W], W, H, a.chromium)
    po, pr = profiles(ref, bg, body, a.scale), profiles(canvas, bg, body, a.scale)
    print('затемнение фона (доля яркости) на расстоянии d px от кромки (px входа)')
    print('%-8s %-9s ' % ('', '') + ' '.join('%5d' % d for d in DS))
    for n in po:
        print('%-8s %-9s ' % (n, 'оригинал') + ' '.join('%5.2f' % po[n][d - 1] for d in DS))
        print('%-8s %-9s ' % ('', 'SVG') + ' '.join('%5.2f' % pr[n][d - 1] for d in DS))
    print('среднее |SVG − оригинал| на d = 4…40: %.4f' % np.mean([np.abs(pr[n][3:40] - po[n][3:40]).mean() for n in po]))


if __name__ == '__main__':
    main()
