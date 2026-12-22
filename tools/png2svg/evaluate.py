#!/usr/bin/env python3
"""
evaluate.py — проверка качества: насколько SVG похож на исходную картинку (в цифрах).

SVG рисуется настоящим браузером (Chromium через Playwright) поверх того же гладкого фона,
который оценивает конвертер, и сравнивается с картинкой, из которой он сделан.

  python evaluate.py logo.svg logo_x3.png
  python evaluate.py mark.svg logo_x3.png --crop 150 60 1800 620      # если при конвертации был --crop
  python evaluate.py logo.svg logo_x3.png --png compare.png            # слева исходник, по центру SVG, справа ошибка

Метрики (по зоне логотипа = логотип + 15 px вокруг):
  MAE      средняя абсолютная ошибка цвета, 0..255 (меньше = лучше)
  MAEбуквы  то же, только по телу логотипа
  MAEтень  то же, только по тени вокруг
  SSIM     структурное сходство по яркости, 0..1 (больше = лучше)

Нужно:  pip install playwright scikit-image   (и браузер: playwright install chromium)
"""
import argparse
import glob
import os
import re
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import png2svg as P  # noqa: E402


def launch(pw, chromium_path):
    if chromium_path:
        return pw.chromium.launch(executable_path=chromium_path, args=['--no-sandbox'])
    try:
        return pw.chromium.launch()
    except Exception:
        for cand in sorted(glob.glob('/opt/pw-browsers/chromium-*/chrome-linux*/chrome')):
            return pw.chromium.launch(executable_path=cand, args=['--no-sandbox'])
        raise


def render(svg_path, bg, W, H, chromium_path=None):
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as d:
        bgp = os.path.join(d, 'bg.png')
        cv2.imwrite(bgp, bg.astype(np.uint8))
        html = os.path.join(d, 'page.html')
        with open(html, 'w') as f:
            f.write('<body style="margin:0;width:%dpx;height:%dpx;background:url(file://%s) 0 0/%dpx %dpx no-repeat">'
                    '<img src="file://%s" style="width:%dpx;height:%dpx;display:block"></body>'
                    % (W, H, bgp, W, H, os.path.abspath(svg_path), W, H))
        out = os.path.join(d, 'out.png')
        with sync_playwright() as pw:
            b = launch(pw, chromium_path)
            page = b.new_page(viewport={'width': W, 'height': H})
            page.goto('file://' + html)
            page.wait_for_timeout(400)
            page.screenshot(path=out)
            b.close()
        return cv2.imread(out).astype(np.float32)


def metrics(T, R, bgc):
    from skimage.metrics import structural_similarity as ssim
    Lt = P.lum(T)
    zone = cv2.dilate((np.abs(T - bgc).max(axis=2) > 12).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))) > 0
    body = cv2.morphologyEx(((Lt - P.lum(bgc)) > 12).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    shadow = zone & (cv2.dilate(body.astype(np.uint8), np.ones((3, 3), np.uint8)) == 0)
    mae = np.abs(T - R).mean(axis=2)
    _, smap = ssim(Lt, P.lum(R), data_range=255, win_size=7, full=True)
    return dict(mae=mae[zone].mean(), mae_body=mae[body].mean(), mae_shadow=mae[shadow].mean(),
                ssim=smap[zone].mean(), ssim_body=smap[body].mean())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('svg'); ap.add_argument('image')
    ap.add_argument('--crop', type=int, nargs=4, metavar=('X0', 'Y0', 'X1', 'Y1'), help='та же область, что была при конвертации')
    ap.add_argument('--png', help='сохранить картинку сравнения')
    ap.add_argument('--chromium', help='путь к chrome, если Playwright не нашёл браузер сам')
    a = ap.parse_args()

    img = cv2.imread(a.image, cv2.IMREAD_COLOR)
    if img is None:
        sys.exit('Не удалось открыть ' + a.image)
    if a.crop:
        x0, y0, x1, y1 = a.crop
        img = img[y0:y1, x0:x1]
    img = img.astype(np.float32)
    txt = open(a.svg, encoding='utf-8').read()
    m = re.search(r'viewBox="0 0 (\d+) (\d+)"', txt)
    o = re.search(r'data-origin="(\d+) (\d+)"', txt)
    if not m or not o:
        sys.exit('В SVG нет viewBox/data-origin: он сделан не этим конвертером.')
    W, H = int(m.group(1)), int(m.group(2))
    ox, oy = int(o.group(1)), int(o.group(2))
    bg = P.estimate_background(img)
    T, bgc = img[oy:oy + H, ox:ox + W], bg[oy:oy + H, ox:ox + W]
    R = render(a.svg, bgc, W, H, a.chromium)
    r = metrics(T, R, bgc)
    print('%s  (%.0f КБ)' % (os.path.basename(a.svg), os.path.getsize(a.svg) / 1024))
    print('  MAE        %.2f   (по зоне логотипа)' % r['mae'])
    print('  MAE буквы  %.2f   MAE тень  %.2f' % (r['mae_body'], r['mae_shadow']))
    print('  SSIM       %.3f   SSIM буквы %.3f' % (r['ssim'], r['ssim_body']))
    if a.png:
        d = P.lum(R) - P.lum(T)
        vis = np.zeros((H, W, 3), np.uint8)
        vis[..., 2] = np.clip(-d * 8, 0, 255); vis[..., 0] = np.clip(d * 8, 0, 255)
        cv2.imwrite(a.png, np.hstack([T.astype(np.uint8), R.astype(np.uint8), vis]))
        print('  картинка сравнения:', a.png, '(справа: красное — SVG темнее, синее — светлее)')


if __name__ == '__main__':
    main()
