#!/usr/bin/env python3
"""
png2svg — перевод логотипа/значка с картинки в настоящий векторный SVG.

Подходит для логотипов, которые лежат на ровном или плавно меняющемся фоне и имеют объём
(металл, тиснение, тень). Результат состоит ТОЛЬКО из векторных контуров и стандартных
SVG-эффектов (clipPath, feGaussianBlur) — без вложенных растровых картинок.

Как это работает
  1. Фон оценивается медианой по краям/всей картинке и вычитается.
  2. Маска логотипа = «ярче фона» ИЛИ «бесцветное» (серебро на цветном фоне). Граница
     определяется с долей пикселя, поэтому тонкие линии и засечки не теряются.
  3. Контур обводится potrace и превращается в гладкие кривые Безье.
  4. Объём: внутри маски яркость делится на K тональных зон; каждая зона — тоже кривые Безье
     своего цвета; слои кладутся друг на друга и слегка размываются (внутри контура).
  5. Тень: затемнение вокруг логотипа — несколько полупрозрачных слоёв, размытых и лежащих
     ПОД логотипом.
  6. (необязательно) Рендер результата и сравнение с исходником (--check).

Зависимости: numpy, opencv-python(-headless), potracer (pip install potracer).
Для лучшего результата подайте на вход картинку, увеличенную в 2–4 раза (см. upscale.py).
"""
import argparse
import sys
import numpy as np
import cv2
import potrace


# ----------------------------------------------------------------------------- helpers
def lum(a):
    return 0.299 * a[..., 2] + 0.587 * a[..., 1] + 0.114 * a[..., 0]


def chroma_ratio(a):
    return np.clip(a[..., 2] - (a[..., 1] + a[..., 0]) / 2, 0, 255) / np.maximum(lum(a), 20)


def estimate_background(img, size=700, kernel=61, blur=15):
    """Плавный фон: медиана уменьшенной копии, затем увеличение обратно."""
    h, w = img.shape[:2]
    k = max(w / size, 1.0)
    small = cv2.resize(img, (int(w / k), int(h / k)), interpolation=cv2.INTER_AREA).astype(np.uint8)
    bg = cv2.GaussianBlur(cv2.medianBlur(small, kernel), (0, 0), blur).astype(np.float32)
    return cv2.resize(bg, (w, h), interpolation=cv2.INTER_CUBIC)


def fmt(n):
    s = ('%.1f' % n).rstrip('0').rstrip('.')
    if s.startswith('0.'): s = s[1:]
    if s.startswith('-0.'): s = '-' + s[2:]
    return '0' if s in ('', '-') else s


def fmt3(n):
    s = ('%.3f' % n).rstrip('0').rstrip('.')
    return s[1:] if s.startswith('0.') else (s or '0')


def path_data(plist, prec=0, ox=0.0, oy=0.0):
    """potrace-кривые -> компактный путь SVG (относительные координаты, без накопления ошибки)."""
    mul = 10 ** prec

    def Q(p):
        return (int(round((p.x - ox) * mul)), int(round((p.y - oy) * mul)))

    def num(v):
        return fmt(v / mul) if prec else str(v)

    def join(vals):
        s = ''
        for v in vals:
            t = num(v)
            s += (' ' if s and not t.startswith('-') else '') + t
        return s

    out = []
    for curve in plist:
        cx, cy = Q(curve.start_point)
        out.append('M' + join([cx, cy]))
        for seg in curve.segments:
            if seg.is_corner:
                v, e = Q(seg.c), Q(seg.end_point)
                out.append('l' + join([v[0] - cx, v[1] - cy]))
                out.append('l' + join([e[0] - v[0], e[1] - v[1]]))
                cx, cy = e
            else:
                p1, p2, e = Q(seg.c1), Q(seg.c2), Q(seg.end_point)
                out.append('c' + join([p1[0] - cx, p1[1] - cy, p2[0] - cx, p2[1] - cy, e[0] - cx, e[1] - cy]))
                cx, cy = e
        out.append('z')
    return ''.join(out)


def trace(mask, turd=30, alpha=1.1, opt=0.6):
    bm = potrace.Bitmap(~mask.astype(bool))          # potracer рисует «тёмное»: инвертируем
    return bm.trace(turdsize=turd, turnpolicy=potrace.POTRACE_TURNPOLICY_MINORITY,
                    alphamax=alpha, opticurve=True, opttolerance=opt)


def clean_binary(m, min_blob, min_hole, smooth):
    m = m.astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] < min_blob: m[lab == i] = 0
    inv = (1 - m).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] < min_hole: m[lab == i] = 1
    if smooth > 0:
        m = (cv2.GaussianBlur(m.astype(np.float32), (0, 0), smooth) > 0.5).astype(np.uint8)
    return m


def hexcol(bgr):
    b, g, r = [int(round(float(v))) for v in bgr]
    return '#%02x%02x%02x' % (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))


# ----------------------------------------------------------------------------- main
def convert(img, a):
    h, w = img.shape[:2]
    s = a.scale                                   # во сколько раз вход больше «исходного» размера
    bg = estimate_background(img)

    # ---- 1. маска тела
    L, bL = lum(img), lum(bg)
    c = L - bL
    silver = np.clip(1 - chroma_ratio(img) / np.maximum(chroma_ratio(bg), 0.05), 0, 1)
    m_lum = np.clip((c - a.lum_min) / a.lum_soft, 0, 1)
    m_hue = np.clip((silver - 0.50) / 0.30, 0, 1) * np.clip((c + 45) / 35, 0, 1)
    soft = cv2.GaussianBlur(np.maximum(m_lum, m_hue), (0, 0), 0.3 * s)
    core = clean_binary(soft > 0.5, min_blob=int(230 * s * s), min_hole=int(28 * s * s), smooth=0)
    keep = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(3 * s) | 1, int(3 * s) | 1)))
    soft *= keep
    t = np.clip((soft - 0.42) / 0.22, 0, 1)
    ab = t * t * (3 - 2 * t)
    body0 = clean_binary(ab > 0.5, min_blob=int(230 * s * s), min_hole=int(28 * s * s), smooth=0)
    # Адаптивное сглаживание контура: чем толще форма, тем сильнее сглаживаем её кромку.
    # Широкая лента монограммы становится гладкой, а тонкие засечки и волоски не размываются.
    dt = cv2.distanceTransform(body0, cv2.DIST_L2, 5)
    T = cv2.dilate(dt, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(3 * s) | 1, int(3 * s) | 1)))
    wgt = np.clip((T - 2.0 * s) / (3.0 * s), 0, 1)
    m_small = cv2.GaussianBlur(body0.astype(np.float32), (0, 0), a.edge_smooth * s)
    m_big = cv2.GaussianBlur(body0.astype(np.float32), (0, 0), a.edge_smooth_thick * s)
    body = clean_binary(((wgt * m_big + (1 - wgt) * m_small) > 0.5), min_blob=int(230 * s * s), min_hole=int(28 * s * s), smooth=0)

    ys, xs = np.where(body > 0)
    if len(xs) == 0:
        sys.exit('Логотип на картинке не найден: попробуйте уменьшить --lum-min')
    pad = int(14 * s)
    x0, y0 = max(xs.min() - pad, 0), max(ys.min() - pad, 0)
    x1, y1 = min(xs.max() + pad, w), min(ys.max() + pad, h)

    # ---- 2. тональные зоны внутри маски
    den = cv2.bilateralFilter(img.astype(np.float32), d=0, sigmaColor=14, sigmaSpace=2.5 * s / 3)
    Lb = cv2.GaussianBlur(lum(den), (0, 0), a.shade_smooth * s)
    # продлеваем яркость за границу контура: слои уходят под обрезку, и размытие не «съедает» кромку
    wb = body.astype(np.float32)
    num = cv2.GaussianBlur(Lb * wb, (0, 0), 3.0 * s)
    den_w = cv2.GaussianBlur(wb, (0, 0), 3.0 * s)
    Lext = np.where(body > 0, Lb, num / np.maximum(den_w, 1e-3))
    ext = cv2.dilate(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(9 * s) | 1, int(9 * s) | 1)))
    inner = cv2.erode(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(2 * s) | 1, int(2 * s) | 1)))
    vals = Lb[inner > 0]
    lo, hi = np.percentile(vals, [2, 99.5])
    if a.spacing == 'uniform':
        qs = np.linspace(lo, hi, a.levels + 2)[1:-1]
    elif a.spacing == 'quantile':
        qs = np.percentile(vals, np.linspace(100.0 / (a.levels + 1), 100.0 * a.levels / (a.levels + 1), a.levels))
    else:                                           # mix: половина порогов равномерно, половина по квантилям
        n1 = a.levels // 2
        qs = np.sort(np.concatenate([
            np.linspace(lo, hi, n1 + 2)[1:-1],
            np.percentile(vals, np.linspace(100.0 / (a.levels - n1 + 1), 100.0 * (a.levels - n1) / (a.levels - n1 + 1), a.levels - n1))]))
    ths = [qs[0]]
    for q in qs[1:]:
        if q - ths[-1] >= a.min_step: ths.append(q)

    layers = []                                    # (цвет, путь)
    # подложка — цвет самой тёмной ЗОНЫ внутри логотипа (не самых краевых пикселей: в них примесь фона)
    first = (Lb >= ths[0]) & (Lb < (ths[1] if len(ths) > 1 else 1e9)) & (inner > 0)
    base_col = den[first].mean(axis=0) if first.sum() > 50 else den[inner > 0].mean(axis=0)
    for i, th in enumerate(ths):
        hi = ths[i + 1] if i + 1 < len(ths) else 1e9
        band = (Lb >= th) & (Lb < hi) & (inner > 0)
        col = den[band].mean(axis=0) if band.sum() > 30 else base_col
        reg = clean_binary(((Lext >= th) & (ext > 0)), min_blob=int(a.min_area * s * s),
                           min_hole=int(a.min_area * s * s), smooth=a.layer_smooth * s)
        if reg.sum() < 50: continue
        layers.append((col, trace(reg, turd=int(a.min_area * s * s), alpha=a.alpha, opt=a.layer_opt)))

    sil = trace(body, turd=int(10 * s * s), alpha=a.alpha, opt=a.opt)

    # ---- 3. тень (под логотипом)
    dark = np.clip((bL - L) / np.maximum(bL, 1), 0, 1)
    dark = cv2.GaussianBlur(dark, (0, 0), a.shadow_smooth * s)
    dist = cv2.distanceTransform((body == 0).astype(np.uint8), cv2.DIST_L2, 5)
    near = dist < a.shadow_reach * s
    under = cv2.dilate(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(2 * s) | 1, int(2 * s) | 1)))   # лишь ~1 px: закрыть зазор у края
    shadows = []
    for lvl in a.shadow_levels:
        reg = ((dark >= lvl) & near).astype(np.uint8) | under
        reg = clean_binary(reg, min_blob=int(60 * s * s), min_hole=int(60 * s * s), smooth=1.1 * s)
        if reg.sum() > 100:
            shadows.append(trace(reg, turd=int(40 * s * s), alpha=1.3, opt=a.shadow_opt))
    shadow_col = np.array(a.shadow_color, np.float32)[::-1]

    # ---- 4. сборка SVG
    W, H = x1 - x0, y1 - y0
    prec = a.precision
    P = lambda pl: path_data(pl, prec, x0, y0)
    blur_body = a.shade_blur * s
    blur_sh = a.shadow_blur * s
    o = []
    o.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-labelledby="t">'
             % (W, H, W / s, H / s))
    o.append('<title id="t">%s</title>' % a.title)
    o.append('<defs>')
    o.append('<path id="s" d="%s"/>' % P(sil))
    o.append('<clipPath id="c"><use href="#s"/></clipPath>')
    o.append('<filter id="b" x="-3%%" y="-3%%" width="106%%" height="106%%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="%s"/></filter>' % fmt(blur_body))
    o.append('<filter id="s" x="-8%%" y="-8%%" width="116%%" height="116%%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="%s"/></filter>' % fmt(blur_sh))
    o.append('</defs>')
    if shadows:
        o.append('<g filter="url(#s)" fill="%s" fill-opacity="%s" transform="translate(%s %s)">' %
                 (hexcol(shadow_col), fmt3(a.shadow_opacity), fmt(a.shadow_dx * s), fmt(a.shadow_dy * s)))
        for pl in shadows:
            o.append('<path d="%s"/>' % P(pl))
        o.append('</g>')
    o.append('<use href="#s" fill="%s"/>' % hexcol(base_col))
    o.append('<g clip-path="url(#c)"><g filter="url(#b)">')
    for col, pl in layers:
        o.append('<path fill="%s" d="%s"/>' % (hexcol(col), P(pl)))
    o.append('</g></g>')
    o.append('</svg>')
    svg = '\n'.join(o) + '\n'
    info = dict(size=(W, H), origin=(int(x0), int(y0)), layers=len(layers), shadows=len(shadows), bytes=len(svg.encode()))
    return svg, info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input'); ap.add_argument('output')
    ap.add_argument('--scale', type=float, default=3.0, help='во сколько раз вход увеличен относительно оригинала (для масштаба фильтров)')
    ap.add_argument('--levels', type=int, default=14, help='число тональных зон (больше = точнее объём, тяжелее файл)')
    ap.add_argument('--min-step', type=float, default=1.0, help='минимальный шаг яркости между зонами')
    ap.add_argument('--spacing', choices=['mix', 'uniform', 'quantile'], default='mix', help='как расставлять пороги яркости')
    ap.add_argument('--shade-smooth', type=float, default=0.6, help='сглаживание яркости перед делением на зоны (px оригинала)')
    ap.add_argument('--layer-smooth', type=float, default=0.7, help='сглаживание границ зон (px оригинала)')
    ap.add_argument('--shade-blur', type=float, default=1.5, help='размытие между зонами, px оригинала')
    ap.add_argument('--min-area', type=float, default=6, help='минимальная площадь пятна зоны, px оригинала^2')
    ap.add_argument('--alpha', type=float, default=1.25, help='potrace alphamax: больше = круглее углы')
    ap.add_argument('--opt', type=float, default=0.9, help='potrace opttolerance для контура: больше = меньше узлов')
    ap.add_argument('--layer-opt', type=float, default=2.0, help='то же для тональных зон (они размыты — можно грубее)')
    ap.add_argument('--precision', type=int, default=0, help='знаков после запятой в координатах (0 = целые)')
    ap.add_argument('--edge-smooth-thick', type=float, default=2.2, help='сглаживание кромки у ШИРОКИХ форм, px оригинала')
    ap.add_argument('--edge-smooth', type=float, default=0.45, help='сглаживание контура, px оригинала (больше = глаже, но тонкие засечки теряют остроту)')
    ap.add_argument('--lum-min', type=float, default=9.0, help='насколько ярче фона должен быть пиксель логотипа')
    ap.add_argument('--lum-soft', type=float, default=20.0)
    ap.add_argument('--shadow-levels', type=float, nargs='*', default=[0.06, 0.11, 0.17])
    ap.add_argument('--shadow-smooth', type=float, default=0.8)
    ap.add_argument('--shadow-reach', type=float, default=9)
    ap.add_argument('--shadow-blur', type=float, default=1.1)
    ap.add_argument('--shadow-opacity', type=float, default=0.085, help='прозрачность одного слоя тени (слоёв несколько)')
    ap.add_argument('--shadow-color', type=int, nargs=3, default=[128, 62, 84], metavar=('R', 'G', 'B'))
    ap.add_argument('--shadow-opt', type=float, default=2.5, help='упрощение контуров тени (она размыта, можно грубо)')
    ap.add_argument('--shadow-dx', type=float, default=0.0)
    ap.add_argument('--shadow-dy', type=float, default=0.0)
    ap.add_argument('--crop', type=int, nargs=4, metavar=('X0', 'Y0', 'X1', 'Y1'), help='взять только область входной картинки (например, одну монограмму)')
    ap.add_argument('--title', default='Logo')
    a = ap.parse_args()
    img = cv2.imread(a.input, cv2.IMREAD_COLOR)
    if img is None: sys.exit('Не удалось открыть ' + a.input)
    if a.crop:
        x0, y0, x1, y1 = a.crop
        img = img[y0:y1, x0:x1]
    svg, info = convert(img.astype(np.float32), a)
    open(a.output, 'w', encoding='utf-8').write(svg)
    print('OK  %s  %dx%d  зон: %d  теней: %d  %.0f КБ  (область входа: x=%d y=%d)' % (a.output, info['size'][0], info['size'][1], info['layers'], info['shadows'], info['bytes'] / 1024, info['origin'][0], info['origin'][1]))


if __name__ == '__main__':
    main()
