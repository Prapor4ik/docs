#!/usr/bin/env python3
"""
upscale.py — увеличивает картинку в 2–4 раза перед переводом в SVG.

Чем чётче и крупнее вход, тем точнее контуры в png2svg.py.

  • С нейросетью EDSR (лучше всего): нужен opencv-contrib-python-headless версии 4.x
    и файл модели EDSR_x3.pb (≈38 МБ):
      https://raw.githubusercontent.com/Saafke/EDSR_Tensorflow/master/models/EDSR_x3.pb
    (для ×2 и ×4 — EDSR_x2.pb / EDSR_x4.pb из той же папки; масштаб указывайте --scale).
  • Без модели: обычное бикубическое увеличение + лёгкое повышение резкости.

Примеры:
  python upscale.py logo.jpg logo_x3.png --crop 600 200 1280 530 --model EDSR_x3.pb
  python upscale.py logo.png logo_x3.png --scale 3
"""
import argparse
import os
import sys
import cv2


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input')
    ap.add_argument('output')
    ap.add_argument('--scale', type=int, default=3, choices=[2, 3, 4])
    ap.add_argument('--crop', type=int, nargs=4, metavar=('X0', 'Y0', 'X1', 'Y1'), help='увеличить только эту область')
    ap.add_argument('--model', help='путь к EDSR_x{scale}.pb (необязательно)')
    a = ap.parse_args()

    img = cv2.imread(a.input, cv2.IMREAD_COLOR)
    if img is None:
        sys.exit('Не удалось открыть ' + a.input)
    if a.crop:
        x0, y0, x1, y1 = a.crop
        img = img[y0:y1, x0:x1]

    out = None
    if a.model and os.path.exists(a.model):
        try:
            sr = cv2.dnn_superres.DnnSuperResImpl_create()
            sr.readModel(a.model)
            sr.setModel('edsr', a.scale)
            out = sr.upsample(img)
            print('Нейросеть EDSR ×%d: готово' % a.scale)
        except Exception as e:                       # старый/новый OpenCV, битая модель и т. п.
            print('EDSR недоступен (%s), использую обычное увеличение' % str(e).splitlines()[0])
    if out is None:
        up = cv2.resize(img, None, fx=a.scale, fy=a.scale, interpolation=cv2.INTER_CUBIC)
        blur = cv2.GaussianBlur(up, (0, 0), 1.4)
        out = cv2.addWeighted(up, 1.5, blur, -0.5, 0)
        print('Обычное увеличение ×%d: готово' % a.scale)
    cv2.imwrite(a.output, out)
    print('Сохранено: %s  (%dx%d)' % (a.output, out.shape[1], out.shape[0]))


if __name__ == '__main__':
    main()
