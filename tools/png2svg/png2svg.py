#!/usr/bin/env python3
"""
png2svg — перевод логотипа/значка с картинки в настоящий векторный SVG.

Подходит для логотипов, которые лежат на ровном или плавно меняющемся фоне и имеют объём
(металл, тиснение, тень). Результат состоит ТОЛЬКО из векторных контуров и стандартных
SVG-эффектов (clipPath, feGaussianBlur, feOffset) — без вложенных растровых картинок.

Как это работает
  1. Фон оценивается медианой по краям/всей картинке и вычитается.
  2. Маска логотипа = «ярче фона» ИЛИ «бесцветное» (серебро на цветном фоне). Граница
     определяется с долей пикселя (изолиния «прозрачности»), поэтому тонкие линии и засечки не теряются.
  3. Контур превращается в гладкие кривые Безье (curvefit.py): точки выбираются с постоянным шагом,
     находятся настоящие углы (кончики, засечки), между углами контур сглаживается тем сильнее, чем
     плавнее изгиб (шум кромки JPEG убирается, закруглённые окончания остаются), затем под него
     подгоняются кубические кривые с малым допуском — мало узлов, как у дизайнера.
  4. Объём: внутри маски яркость делится на K тональных зон; каждая зона — тоже кривые Безье
     своего цвета; слои кладутся друг на друга и слегка размываются (внутри контура).
  5. Тень (shadowfit.py): подбирается параметрическая модель «обведённый, размытый и сдвинутый силуэт»
     (две составляющие: у кромки и рассеянная) по реальному затемнению вокруг логотипа вдоль лучей от кромки.
     В SVG это стандартные эффекты (stroke + feGaussianBlur + feOffset), а не ступенчатые слои.
  6. (необязательно) Рендер результата и сравнение с исходником (evaluate.py).

Зависимости: numpy, opencv-python(-headless), potracer (pip install potracer); curvefit.py и shadowfit.py лежат рядом.
Для лучшего результата подайте на вход картинку, увеличенную в 2–4 раза (см. upscale.py).
"""
import argparse
import os
import sys
import numpy as np
import cv2
import potrace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import curvefit            # noqa: E402  подгонка кривых Безье под контур
import shadowfit           # noqa: E402  параметрическая тень


# ----------------------------------------------------------------------------- helpers
def lum(a):
    return 0.299 * a[..., 2] + 0.587 * a[..., 1] + 0.114 * a[..., 0]


def chroma_ratio(a):
    """Насыщенность относительно яркости (размах каналов / яркость): 0 — серый, больше — цветной. Любой оттенок."""
    mx, mn = a.max(axis=2), a.min(axis=2)
    return (mx - mn) / np.maximum(lum(a), 20)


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


def path_data(plist, prec=0, ox=0.0, oy=0.0, div=1.0):
    """potrace-кривые -> компактный путь SVG (относительные координаты, без накопления ошибки)."""
    mul = 10 ** prec

    def Q(p):
        return (int(round((p.x / div - ox) * mul)), int(round((p.y / div - oy) * mul)))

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


def bez_path(contours, prec, ox, oy):
    """Кривые Безье -> компактный путь SVG: относительные координаты по уже округлённым абсолютным (ошибка не копится)."""
    mul = 10 ** prec

    def Q(p):
        return (int(round((p[0] - ox) * mul)), int(round((p[1] - oy) * mul)))

    def num(v):
        return fmt(v / mul) if prec else str(v)

    def join(vals):
        t = ''
        for v in vals:
            n = num(v)
            t += (' ' if t and not n.startswith('-') else '') + n
        return t

    out = []
    for bz in contours:
        cx, cy = Q(bz[0][0])
        out.append('M' + join([cx, cy]))
        for c in bz:
            p1, p2, e = Q(c[1]), Q(c[2]), Q(c[3])
            if (p1, p2, e) == ((cx, cy),) * 3:
                continue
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



def subpixel_contours(alpha, level, up):
    """Изолиния alpha == level с долей пикселя: бикубическое увеличение + findContours.
    Возвращает список замкнутых ломаных в координатах входной картинки (угол пикселя = целое число)."""
    big = cv2.resize(alpha.astype(np.float32), None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
    m = (big > level).astype(np.uint8)
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    for i, c in enumerate(cs):
        if len(c) < 24:
            continue
        is_hole = hier[0][i][3] != -1
        out.append(((c[:, 0, :].astype(np.float64) + 0.5) / up, is_hole, cv2.contourArea(c) / (up * up)))
    return out


def fill_polys(polys, shape, scale):
    """Чётно-нечётная заливка ломаных (дырки) в растр масштаба scale; координаты — в px входа."""
    h, w = shape
    acc = np.zeros((int(h * scale), int(w * scale)), np.uint8)
    for p in polys:
        one = np.zeros_like(acc)
        pts = np.round(p * scale * 16).astype(np.int32)
        cv2.fillPoly(one, [pts.reshape(-1, 1, 2)], 1, lineType=cv2.LINE_8, shift=4)
        acc ^= one
    return acc


def kmeans1d(values, k, iters=40):
    """Оптимальные k уровней для набора чисел (k-means в 1D); возвращает отсортированные центры.
    Детерминирован: начальные центры — квантили, выборка — каждое n-е значение."""
    v = np.asarray(values, np.float64).ravel()
    if len(v) > 60000:
        v = v[:: len(v) // 60000 + 1]
    c = np.quantile(v, (np.arange(k) + 0.5) / k)
    for _ in range(iters):
        idx = np.abs(v[:, None] - c[None, :]).argmin(1)
        for j in range(k):
            if (idx == j).any():
                c[j] = v[idx == j].mean()
        c = np.sort(c)
    return c


def validate_svg(svg):
    """Самопроверка: корректный XML, уникальные id, все ссылки (url(#..), href="#..") разрешаются.
    Дубли id раньше молча отключали размытие тени."""
    import collections
    import re
    import xml.dom.minidom
    xml.dom.minidom.parseString(svg)
    ids = re.findall(r' id="([^"]+)"', svg)
    dup = [k for k, v in collections.Counter(ids).items() if v > 1]
    refs = set(re.findall(r'url\(#([^)]+)\)', svg)) | set(re.findall(r'href="#([^"]+)"', svg))
    missing = sorted(refs - set(ids))
    if dup or missing:
        raise SystemExit('Ошибка в собранном SVG: повторяющиеся id %s, ссылки в никуда %s' % (dup, missing))


# ----------------------------------------------------------------------------- main
def convert(img, a):
    h, w = img.shape[:2]
    s = a.scale                                   # во сколько раз вход больше «исходного» размера
    bg = estimate_background(img)

    # ---- 1. маска тела
    L, bL = lum(img), lum(bg)
    c = L - bL
    bg_chroma = chroma_ratio(bg)
    silver = np.clip(1 - chroma_ratio(img) / np.maximum(bg_chroma, 0.05), 0, 1)
    # «бесцветное» отличает серебро от фона только на цветном фоне; на сером/белом фоне признак выключается
    hue_w = np.clip((bg_chroma - 0.07) / 0.08, 0, 1)
    m_lum = np.clip((c - a.lum_min) / a.lum_soft, 0, 1)
    m_hue = np.clip((silver - 0.50) / 0.30, 0, 1) * np.clip((c + 45) / 35, 0, 1) * hue_w
    soft = cv2.GaussianBlur(np.maximum(m_lum, m_hue), (0, 0), 0.3 * s)
    core = clean_binary(soft > 0.5, min_blob=int(230 * s * s), min_hole=int(28 * s * s), smooth=0)
    keep = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(3 * s) | 1, int(3 * s) | 1)))
    soft *= keep
    t = np.clip((soft - 0.42) / 0.22, 0, 1)
    ab = t * t * (3 - 2 * t)
    body0 = clean_binary(ab > 0.5, min_blob=int(230 * s * s), min_hole=int(28 * s * s), smooth=0)

    # --- «альфа» по соотношению яркости к фону и к ядру формы: граница ровно на половине перехода ---
    Ls0 = cv2.GaussianBlur(L, (0, 0), a.alpha_blur * s)
    core0 = cv2.erode(body0, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(2 * a.fg_erode * s) | 1, int(2 * a.fg_erode * s) | 1)))
    wc0 = core0.astype(np.float32)
    F0 = cv2.GaussianBlur(Ls0 * wc0, (0, 0), 2.5 * s) / np.maximum(cv2.GaussianBlur(wc0, (0, 0), 2.5 * s), 1e-4)
    okF = cv2.GaussianBlur(wc0, (0, 0), 2.5 * s) > 0.02
    F0 = np.where(okF, F0, np.median(Ls0[core0 > 0]) if core0.sum() else 235.0)
    alpha_m = np.clip((Ls0 - bL) / np.maximum(F0 - bL, 25.0), 0, 1.3)
    keep2 = cv2.dilate(body0, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(7 * s) | 1, int(7 * s) | 1)))
    alpha_m = alpha_m * cv2.GaussianBlur(keep2.astype(np.float32), (0, 0), 1.0 * s)
    # тёмные серебристые участки (бесцветные, но темнее фона) подмешиваем по цвету
    alpha_m = np.maximum(alpha_m, m_hue * keep2)

    # тонкие волоски: порог относительно ИХ собственного пика яркости (иначе волосок, у которого прозрачность не доходит до порога, рвётся);
    # у толстых форм пик равен 1 и ничего не меняется
    if a.thin_floor < 1.0:
        r = int(a.thin_radius * s)
        pk = cv2.dilate(np.minimum(alpha_m, 1.0), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
        alpha_m = alpha_m / np.maximum(pk, a.thin_floor)

    UP = a.contour_up
    raw = subpixel_contours(alpha_m, a.edge_level, UP)           # координаты в px входа
    outline = []                                                 # замкнутые контуры: списки кубических кривых Безье
    for p, is_hole, area in raw:
        if area < (28 if is_hole else 230) * s * s:
            continue
        bz = curvefit.build_outline(p, step=s / 6.0, corner_deg=a.corner_deg, corner_win=a.corner_win * s,
                                    light=0.67 * s, sig_min=a.edge_smooth * s, sig_max=a.edge_smooth_thick * s,
                                    ratio=a.edge_ratio, tol=a.edge_tol * s)
        if bz:
            outline.append(bz)
    RS = a.raster_scale
    polys = [curvefit.sample_beziers(bz, 2.0) for bz in outline]
    sil_raster = fill_polys(polys, (h, w), RS)                   # растр контура в масштабе RS
    sil_raster = clean_binary(sil_raster, min_blob=int(230 * s * s * RS * RS), min_hole=int(28 * s * s * RS * RS), smooth=0)
    body = cv2.resize(sil_raster.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA) > 0.5
    body = body.astype(np.uint8)

    ys, xs = np.where(body > 0)
    if len(xs) == 0:
        sys.exit('Логотип на картинке не найден: попробуйте уменьшить --lum-min')
    pad = int(14 * s)
    x0, y0 = max(xs.min() - pad, 0), max(ys.min() - pad, 0)
    x1, y1 = min(xs.max() + pad, w), min(ys.max() + pad, h)

    # ---- 2. тональные зоны внутри маски
    # Яркость берём только из «ядра» формы (отступив от кромки): на самой кромке пиксели смешаны с фоном,
    # и если их учесть, по краю появляется ложная тёмная полоса. Кромку рисует сам вектор.
    den = cv2.bilateralFilter(img.astype(np.float32), d=0, sigmaColor=14, sigmaSpace=2.5 * s / 3)
    Ls = cv2.GaussianBlur(lum(den), (0, 0), a.shade_smooth * s)
    fg = cv2.erode(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(2 * a.fg_erode * s) | 1, int(2 * a.fg_erode * s) | 1)))
    wf = fg.astype(np.float32)
    num = cv2.GaussianBlur(Ls * wf, (0, 0), 2.0 * s)
    dnm = cv2.GaussianBlur(wf, (0, 0), 2.0 * s)
    bled = num / np.maximum(dnm, 1e-3)
    Lext = np.where(fg > 0, Ls, np.where(dnm > 0.04, bled, Ls))        # тонкие волоски без ядра остаются как есть
    ext = cv2.dilate(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(9 * s) | 1, int(9 * s) | 1)))
    inner = fg if fg.sum() > 200 else body
    vals = Lext[body > 0]
    lo, hi = np.percentile(vals, [1, 99.7])
    if a.spacing == 'kmeans':                       # пороги между оптимальными уровнями яркости
        cen = kmeans1d(Lext[inner > 0] if (inner > 0).sum() > 500 else vals, a.levels)
        qs = np.concatenate([[lo], (cen[:-1] + cen[1:]) / 2])
    elif a.spacing == 'uniform':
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
    first = (Lext >= ths[0]) & (Lext < (ths[1] if len(ths) > 1 else 1e9)) & (inner > 0)
    base_col = den[first].mean(axis=0) if first.sum() > 50 else den[inner > 0].mean(axis=0)
    for i, th in enumerate(ths):
        hi_t = ths[i + 1] if i + 1 < len(ths) else 1e9
        band = (Lext >= th) & (Lext < hi_t) & (inner > 0)
        col = den[band].mean(axis=0) if band.sum() > 30 else base_col
        reg = clean_binary(((Lext >= th) & (ext > 0)), min_blob=int(a.min_area * s * s),
                           min_hole=int(a.min_area * s * s), smooth=a.layer_smooth * s)
        if reg.sum() < 50: continue
        layers.append((col, trace(reg, turd=int(a.min_area * s * s), alpha=a.alpha, opt=a.layer_opt)))


    # ---- 3. тень (под логотипом)
    drop = []                                       # параметрическая тень: (sigma, dx, dy, цвет BGR, прозрачность)
    shadows = []                                    # ступенчатые слои тени (режим layers): (цвет, прозрачность, путь)
    if a.shadow_model == 'param':
        if a.shadow_levels is None or len(a.shadow_levels) > 0:
            drop, _, _ = shadowfit.fit_shadow(img, bg, body, s, reach=a.shadow_reach_param, d_min=a.shadow_dmin)
            drop = [(sg, r, dx, dy, col, min(0.97, op * a.shadow_strength)) for (sg, r, dx, dy, col, op) in drop]
    else:
        dark = np.clip((bL - L) / np.maximum(bL, 1), 0, 1)
        dark = cv2.GaussianBlur(dark, (0, 0), a.shadow_smooth * s)
        outside = (body == 0)
        dist = cv2.distanceTransform(outside.astype(np.uint8), cv2.DIST_L2, 5)
        near = dist < a.shadow_reach * s
        D = np.where(outside & near, dark, 0.0)
        under = cv2.erode(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(3 * s) | 1, int(3 * s) | 1)))
        a_ref = 0.5
        ref = D >= a.shadow_ref
        if ref.sum() > 300:
            Tm, Bm, Dm = img[ref].mean(axis=0), bg[ref].mean(axis=0), float(D[ref].mean())
            shadow_col = np.clip((Tm - (1 - a_ref) * Bm) / a_ref, 0, 255)
        else:
            shadow_col, Dm = np.array(a.shadow_color, np.float32)[::-1], max(a.shadow_ref, 0.1)
        if a.shadow_levels is None:                     # авто: оптимальные ступени по самой карте затемнения
            dv = D[(D > 0.02) & near]
            if len(dv) > 400:
                g = a.shadow_tail                        # g > 1: больше ступеней на тёмном конце (контактная тень)
                cen = kmeans1d(dv ** g, a.shadow_count) ** (1.0 / g)
                lv = [0.02] + list((cen[:-1] + cen[1:]) / 2)
            else:
                lv = []
        else:
            lv = list(a.shadow_levels)
        shadows = []                                   # (цвет слоя, прозрачность слоя, путь)
        A_prev = 0.0
        prev_layers = []                               # (прозрачность, цвет) уже принятых слоёв
        for k, l in enumerate(lv):
            l_next = lv[k + 1] if k + 1 < len(lv) else 9.0
            sel = (D >= l) & (D < l_next)
            if sel.sum() < 150: continue
            A_k = min(0.92, a_ref * float(D[sel].mean()) / Dm * a.shadow_strength)
            o_k = 1 - (1 - A_k) / (1 - A_prev)
            if o_k < 0.008: continue
            # цвет слоя: чтобы после наложения всех предыдущих слоёв средний цвет полосы совпал с оригиналом
            Tb, Bb = img[sel].mean(axis=0), bg[sel].mean(axis=0)
            cur = Bb.copy()
            for (po, pc) in prev_layers:
                cur = cur * (1 - po) + pc * po
            col_k = np.clip((Tb - cur * (1 - o_k)) / o_k, 0, 255) if a.shadow_fit_colors else shadow_col
            reg = (D >= l).astype(np.uint8) | under
            reg = clean_binary(reg, min_blob=int(40 * s * s), min_hole=int(40 * s * s), smooth=a.shadow_region_smooth * s)
            if reg.sum() < 100: continue
            shadows.append((col_k, o_k, trace(reg, turd=int(30 * s * s), alpha=1.3, opt=a.shadow_opt)))
            prev_layers.append((o_k, col_k))
            A_prev = A_k

    # ---- 4. сборка SVG
    W, H = x1 - x0, y1 - y0
    prec = a.precision
    P = lambda pl: path_data(pl, prec, x0, y0)
    blur_body = a.shade_blur * s
    blur_sh = a.shadow_blur * s
    o = []
    o.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" data-origin="%d %d" role="img" aria-labelledby="t">'
             % (W, H, W / s, H / s, x0, y0))
    o.append('<title id="t">%s</title>' % a.title)
    o.append('<defs>')
    o.append('<path id="sil" fill-rule="evenodd" clip-rule="evenodd" d="%s"/>' % bez_path(outline, a.sil_precision, x0, y0))
    o.append('<clipPath id="clip"><use href="#sil"/></clipPath>')
    o.append('<filter id="f-body" x="-3%%" y="-3%%" width="106%%" height="106%%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="%s"/></filter>' % fmt(blur_body))
    if shadows:
        o.append('<filter id="f-shadow" x="-8%%" y="-8%%" width="116%%" height="116%%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="%s"/></filter>' % fmt(blur_sh))
    for i, (sg, r, dx, dy, col, op) in enumerate(drop):
        pad = int(abs(dx) + abs(dy) + r + 3 * sg + 6)
        o.append('<filter id="f-drop%d" filterUnits="userSpaceOnUse" x="%d" y="%d" width="%d" height="%d" color-interpolation-filters="sRGB">'
                 '<feGaussianBlur in="SourceAlpha" stdDeviation="%s"/><feOffset dx="%s" dy="%s" result="o"/>'
                 '<feFlood flood-color="%s" flood-opacity="%s"/><feComposite in2="o" operator="in"/></filter>'
                 % (i, -pad, -pad, W + 2 * pad, H + 2 * pad, fmt(sg), fmt(dx), fmt(dy), hexcol(col), fmt3(op)))
    if a.soften > 0:
        o.append('<filter id="f-soft" x="-2%%" y="-2%%" width="104%%" height="104%%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="%s"/></filter>' % fmt(a.soften))
    o.append('</defs>')
    for i, (sg, r, dx, dy, col, op) in enumerate(drop):
        o.append('<use href="#sil"%s filter="url(#f-drop%d)"/>' % (' stroke="#000" stroke-width="%s" stroke-linejoin="round"' % fmt(2 * r) if r > 0.2 else '', i))
    if shadows:
        o.append('<g filter="url(#f-shadow)" transform="translate(%s %s)">' % (fmt(a.shadow_dx * s), fmt(a.shadow_dy * s)))
        for col, op, pl in shadows:
            o.append('<path fill="%s" fill-opacity="%s" d="%s"/>' % (hexcol(col[::1]), fmt3(op), P(pl)))
        o.append('</g>')
    o.append('<g filter="url(#f-soft)">' if a.soften > 0 else '<g>')
    o.append('<use href="#sil" fill="%s"/>' % hexcol(base_col))
    o.append('<g clip-path="url(#clip)"><g filter="url(#f-body)">')
    for col, pl in layers:
        o.append('<path fill="%s" d="%s"/>' % (hexcol(col), P(pl)))
    o.append('</g></g>')
    o.append('</g>')
    o.append('</svg>')
    svg = '\n'.join(o) + '\n'
    validate_svg(svg)
    info = dict(size=(W, H), origin=(int(x0), int(y0)), layers=len(layers), shadows=len(shadows) + len(drop), bytes=len(svg.encode()), drop=drop)
    return svg, info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input'); ap.add_argument('output')
    ap.add_argument('--scale', type=float, default=3.0, help='во сколько раз вход увеличен относительно оригинала (для масштаба фильтров)')
    ap.add_argument('--levels', type=int, default=14, help='число тональных зон (больше = точнее объём, тяжелее файл)')
    ap.add_argument('--min-step', type=float, default=0.8, help='минимальный шаг яркости между зонами')
    ap.add_argument('--spacing', choices=['mix', 'uniform', 'quantile', 'kmeans'], default='uniform', help='как расставлять пороги яркости тела (uniform — ровно, чисто; kmeans — оптимальнее по цифрам, но на белом даёт пятнистость)')
    ap.add_argument('--shade-smooth', type=float, default=0.4, help='сглаживание яркости перед делением на зоны (px оригинала)')
    ap.add_argument('--layer-smooth', type=float, default=0.5, help='сглаживание границ зон (px оригинала)')
    ap.add_argument('--shade-blur', type=float, default=0.7, help='размытие между зонами, px оригинала')
    ap.add_argument('--min-area', type=float, default=6, help='минимальная площадь пятна зоны, px оригинала^2')
    ap.add_argument('--alpha', type=float, default=1.25, help='potrace alphamax для тональных зон: больше = круглее углы')
    ap.add_argument('--layer-opt', type=float, default=4.0, help='то же для тональных зон (они размыты — можно грубее)')
    ap.add_argument('--precision', type=int, default=0, help='знаков после запятой в координатах (0 = целые)')
    ap.add_argument('--edge-smooth', type=float, default=0.35, help='минимальное сглаживание контура, px оригинала (закруглённые окончания, засечки)')
    ap.add_argument('--thin-floor', type=float, default=1.0, help='порог тонких деталей считается от их пика, но не ниже этого (1 = выключить)')
    ap.add_argument('--thin-radius', type=float, default=1.5, help='радиус поиска пика яркости у тонких деталей, px оригинала')
    ap.add_argument('--edge-smooth-thick', type=float, default=5.0, help='максимальное сглаживание контура, px оригинала (длинные плавные края)')
    ap.add_argument('--edge-ratio', type=float, default=0.12, help='сила сглаживания = радиус кривизны * это число (между минимумом и максимумом)')
    ap.add_argument('--edge-tol', type=float, default=0.30, help='допуск подгонки кривых Безье, px оригинала (меньше = точнее, больше узлов)')
    ap.add_argument('--edge-level', type=float, default=0.58, help='на какой доле перехода к фону проводить границу (0.5 = середина)')
    ap.add_argument('--alpha-blur', type=float, default=0.3, help='лёгкое размытие перед поиском границы, px оригинала')
    ap.add_argument('--contour-up', type=int, default=3, help='во сколько раз увеличивать карту для точной (субпиксельной) границы')
    ap.add_argument('--raster-scale', type=int, default=2, help='масштаб растра контура перед обводкой potrace')
    ap.add_argument('--corner-deg', type=float, default=70.0, help='поворот контура сильнее этого — угол: он не сглаживается (кончики, засечки)')
    ap.add_argument('--corner-win', type=float, default=1.3, help='окно поиска углов вдоль контура, px оригинала')
    ap.add_argument('--sil-precision', type=int, default=1, help='знаков после запятой в координатах контура')
    ap.add_argument('--lum-min', type=float, default=9.0, help='насколько ярче фона должен быть пиксель логотипа')
    ap.add_argument('--lum-soft', type=float, default=20.0)
    ap.add_argument('--soften', type=float, default=1.25, help='лёгкое смягчение кромки, px входа (0 = совсем чёткая); ~1 похоже на фотографию')
    ap.add_argument('--fg-erode', type=float, default=1.3, help='отступ от кромки, откуда берётся яркость тела, px оригинала')
    ap.add_argument('--shadow-model', choices=['param', 'layers'], default='param', help='param: один фильтр-тень (смещение+размытие), подобранный по профилям; layers: ступенчатые слои')
    ap.add_argument('--shadow-dmin', type=float, default=1.0, help='с какого расстояния от кромки учитывать тень при подборе, px оригинала (у самой кромки мягкий край оригинала, а не тень)')
    ap.add_argument('--shadow-reach-param', type=float, default=14.0, help='на каком расстоянии от кромки измерять тень, px оригинала')
    ap.add_argument('--shadow-levels', type=float, nargs='*', default=None, help='пороги затемнения для слоёв тени; по умолчанию подбираются сами; пустой список — без тени')
    ap.add_argument('--shadow-tail', type=float, default=1.0, help='>1 — больше ступеней у самой тёмной части тени (у кромки)')
    ap.add_argument('--shadow-count', type=int, default=5, help='сколько слоёв тени при автоподборе')
    ap.add_argument('--shadow-ref', type=float, default=0.10, help='затемнение, по которому калибруется цвет тени')
    ap.add_argument('--shadow-fit-colors', type=int, default=1, help='подбирать цвет каждого слоя тени по оригиналу (1) или один общий цвет (0)')
    ap.add_argument('--shadow-strength', type=float, default=1.0, help='множитель силы тени')
    ap.add_argument('--shadow-region-smooth', type=float, default=0.6, help='сглаживание областей тени, px оригинала')
    ap.add_argument('--shadow-smooth', type=float, default=0.4)
    ap.add_argument('--shadow-reach', type=float, default=9)
    ap.add_argument('--shadow-blur', type=float, default=0.6, help='размытие тени, px оригинала (больше 0.5 уже ухудшает точность)')
    ap.add_argument('--shadow-opacity', type=float, default=0.085, help='прозрачность одного слоя тени (слоёв несколько)')
    ap.add_argument('--shadow-color', type=int, nargs=3, default=[128, 62, 84], metavar=('R', 'G', 'B'))
    ap.add_argument('--shadow-opt', type=float, default=2.0, help='упрощение контуров тени (она размыта, можно грубо)')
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
