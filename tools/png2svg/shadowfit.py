"""Параметрическая тень: подбор «контактной» и «рассеянной» теней по реальному затемнению вокруг логотипа.

Модель (как у дизайнера): тень = обведённый (spread), размытый и сдвинутый силуэт, цвет и прозрачность подобраны по картинке.
В SVG это стандартные эффекты (stroke + feGaussianBlur + feOffset + feFlood + feComposite), без ступенчатых слоёв.

Важно: модель считается на НАСТОЯЩЕМ силуэте (размытие реальной маски), а не на «бесконечном крае».
Тонкие буквы и засечки размываются иначе, чем большая форма, и это существенно.
Сравнение идёт с реальными пикселями вдоль лучей, выпущенных наружу от кромки.
"""
import math
import os
import numpy as np
import cv2


def _lum(a):
    return 0.299 * a[..., 2] + 0.587 * a[..., 1] + 0.114 * a[..., 0]


def _bilinear(m, x, y):
    x0 = np.floor(x).astype(np.int32); y0 = np.floor(y).astype(np.int32)
    fx = (x - x0).astype(np.float32); fy = (y - y0).astype(np.float32)
    x0 = np.clip(x0, 0, m.shape[1] - 2); y0 = np.clip(y0, 0, m.shape[0] - 2)
    a = m[y0, x0]; b = m[y0, x0 + 1]; c = m[y0 + 1, x0]; d = m[y0 + 1, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def measure_rays(img, bg, body, s, reach, step=3):
    """Лучи наружу от кромки по нормали. Возвращает (px, py, d, dark): точки лучей, расстояния, затемнение (доля яркости фона)."""
    h, w = body.shape
    L, bL = _lum(img), _lum(bg)
    dark = ((bL - L) / np.maximum(bL, 1)).astype(np.float32)
    g = cv2.GaussianBlur(body.astype(np.float32), (0, 0), 1.5 * s)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3); gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    edge = (body > 0) & (cv2.erode(body, np.ones((3, 3), np.uint8)) == 0)
    ys, xs = np.where(edge)
    keep = np.arange(len(ys)) % step == 0
    ys, xs = ys[keep], xs[keep]
    nrm = np.stack([-gx[ys, xs], -gy[ys, xs]], 1)
    ln = np.linalg.norm(nrm, axis=1)
    ok = ln > 1e-4
    ys, xs, nrm, ln = ys[ok], xs[ok], nrm[ok], ln[ok]
    nrm = nrm / ln[:, None]
    R = int(reach * s)
    dd = np.arange(1, R + 1, dtype=np.float32)
    px = (xs[:, None] + 0.5 + nrm[:, 0:1] * dd[None, :]).astype(np.float32)
    py = (ys[:, None] + 0.5 + nrm[:, 1:2] * dd[None, :]).astype(np.float32)
    dist = cv2.distanceTransform((body == 0).astype(np.uint8), cv2.DIST_L2, 5)
    good = ((px > 1) & (px < w - 2) & (py > 1) & (py < h - 2)).all(1)
    ds_ = _bilinear(dist, px - 0.5, py - 0.5)
    good &= (ds_ >= 0.7 * dd[None, :]).all(1)                          # луч не заходит в соседние буквы
    return px[good], py[good], dd, _bilinear(dark, px[good] - 0.5, py[good] - 0.5), dist


def fit_shadow(img, bg, body, s, reach=14.0, d_min=1.3, col_min=2.0, weight_len=6.0, max_comps=3,
               k_min_gain=0.06, f=0.5, max_samples=45000):
    """Возвращает ([(sigma, расширение, dx, dy, (B,G,R), прозрачность)], ошибка без тени, ошибка модели) в px входа."""
    px, py, dd, Dk, dist = measure_rays(img, bg, body, s, reach)
    if len(px) < 40:
        return [], 0.0, 0.0
    use = dd >= d_min * s
    wcol = 1.0 / (1.0 + dd[use] / (weight_len * s))
    n_rays = len(px)
    # детерминированная выборка точек
    flat_idx = np.arange(n_rays * int(use.sum()))
    stride = max(1, len(flat_idx) // max_samples)
    take = flat_idx[::stride]
    y = Dk[:, use].ravel()[take]
    wt = np.broadcast_to(wcol[None, :], (n_rays, int(use.sum()))).ravel()[take]
    qx = ((px[:, use].ravel()[take]) - 0.5) * f
    qy = ((py[:, use].ravel()[take]) - 0.5) * f
    dsel = np.broadcast_to(dd[use][None, :], (n_rays, int(use.sum()))).ravel()[take]
    base = float((np.abs(y) * wt).sum() / wt.sum())

    small = lambda a: cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    masks = {}

    def mask_r(r):
        k = round(r, 2)
        if k not in masks:
            m = (body > 0) if k <= 0.01 else (dist <= k)
            masks[k] = small(m.astype(np.float32))
        return masks[k]

    cache = {}

    def S(sg, r, dx, dy):
        key = (round(sg, 2), round(r, 2), round(dx, 2), round(dy, 2))
        if key not in cache:
            m = mask_r(r)
            m = cv2.warpAffine(m, np.float32([[1, 0, dx * f], [0, 1, dy * f]]), (m.shape[1], m.shape[0]),
                               flags=cv2.INTER_LINEAR, borderValue=0)
            m = cv2.GaussianBlur(m, (0, 0), max(sg * f, 0.4))
            cache[key] = _bilinear(m, qx, qy).astype(np.float64)
        return cache[key]

    contacts = [(sg * s, r * s, dx * s, dy * s) for sg in (0.5, 0.75, 1.0, 1.5) for r in (0, 0.5, 1.0, 1.5, 2.0)
                for dx in (-0.5, 0, 0.5) for dy in (0, 0.5, 1.0, 1.5, 2.5)]
    ambients = [(sg * s, r * s, dx * s, dy * s) for sg in (2.0, 3.0, 4.5, 6.5) for r in (0, 1.0, 2.0)
                for dx in (-1.0, 0, 1.0) for dy in (0, 1.0, 2.0, 4.0, 6.0)]
    pool = contacts + ambients
    sw = np.sqrt(wt)

    def solve(keys):
        A = np.stack([S(*k) for k in keys], 1)
        coef = np.linalg.lstsq(A * sw[:, None], y * sw, rcond=None)[0]
        if (coef < 0).any():
            return None
        e = float((np.abs(A @ coef - y) * wt).sum() / wt.sum())
        return e, coef

    chosen, cur_err, coefs = [], base, None
    for _ in range(max_comps):
        best = None
        for k in pool:
            if k in chosen:
                continue
            r = solve(chosen + [k])
            if r and (best is None or r[0] < best[0]):
                best = (r[0], k, r[1])
        if best is None or (cur_err - best[0]) < k_min_gain * cur_err and chosen:
            break
        chosen.append(best[1]); cur_err, coefs = best[0], best[2]
        # доводка: каждую уже выбранную компоненту заменить лучшей при остальных неизменных
        for _round in range(2):
            for i in range(len(chosen)):
                others = chosen[:i] + chosen[i + 1:]
                bi = None
                for k in pool:
                    if k in others:
                        continue
                    r = solve(others[:i] + [k] + others[i:])
                    if r and (bi is None or r[0] < bi[0]):
                        bi = (r[0], k, r[1])
                if bi and bi[0] < cur_err - 1e-9:
                    chosen[i] = bi[1]; cur_err, coefs = bi[0], bi[2]
    if not chosen:
        return [], base, base

    # --- цвет по каналам там, где модель даёт самое сильное затемнение (подальше от кромки: там подмешан белый металл)
    comps_amp = [(k, float(c)) for k, c in zip(chosen, coefs) if c >= 0.02]
    if not comps_amp:
        return [], base, cur_err
    mod = sum(c * S(*k) for k, c in comps_amp)
    sel = (mod > 0.5 * mod[dsel >= col_min * s].max()) & (dsel >= col_min * s)
    q, Bm = [], []
    for ci in range(3):
        Tt = _bilinear(img[..., ci].astype(np.float32), px[:, use].ravel()[take] - 0.5, py[:, use].ravel()[take] - 0.5)
        Bb = _bilinear(bg[..., ci].astype(np.float32), px[:, use].ravel()[take] - 0.5, py[:, use].ravel()[take] - 0.5)
        q.append(float(np.mean(((Bb - Tt) / np.maximum(Bb, 1))[sel])))
        Bm.append(float(np.mean(Bb[sel])))
    q = np.array(q)                                                      # относительное затемнение B, G, R
    qL = float(np.dot(q[::-1], [0.299, 0.587, 0.114]))
    rel = np.clip(q / max(qL, 1e-3), 0.3, 2.0)
    if os.environ.get('SHADOWFIT_DEBUG'):
        print('  relative darkening B,G,R: %s  (%d samples); error %.4f -> %.4f' % (np.round(q, 3), int(sel.sum()), base, cur_err))
    comps = []
    for (key, amp) in comps_amp:
        k = min(0.97, max(amp * float(rel.max()) / 0.85, 0.05))
        col = np.array(Bm) * np.clip(1 - amp * rel / k, 0.0, 1.0)
        comps.append((key[0], key[1], key[2], key[3], tuple(col), k))
    comps.sort(key=lambda c: -c[0])                                      # широкая — снизу
    return comps, base, cur_err
