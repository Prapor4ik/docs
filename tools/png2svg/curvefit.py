"""Подгонка гладких кубических кривых Безье под ломаную (алгоритм Шнайдера, «Graphics Gems»).

Главное отличие от обводки potrace: результат — немного узлов и плавные кривые с заданным допуском,
как у дизайнера, а не вереница мелких поправок по каждому пикселю.
"""
import numpy as np


def _norm(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def bezier_q(c, t):
    t = np.asarray(t, np.float64)[..., None]
    return (1 - t) ** 3 * c[0] + 3 * (1 - t) ** 2 * t * c[1] + 3 * (1 - t) * t ** 2 * c[2] + t ** 3 * c[3]


def _q1(c, t):
    t = np.asarray(t, np.float64)[..., None]
    return 3 * (1 - t) ** 2 * (c[1] - c[0]) + 6 * (1 - t) * t * (c[2] - c[1]) + 3 * t ** 2 * (c[3] - c[2])


def _q2(c, t):
    t = np.asarray(t, np.float64)[..., None]
    return 6 * (1 - t) * (c[2] - 2 * c[1] + c[0]) + 6 * t * (c[3] - 2 * c[2] + c[1])


def _chord_param(pts):
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    return d / d[-1] if d[-1] > 0 else np.linspace(0, 1, len(pts))


def _generate(pts, u, lt, rt):
    p0, p3 = pts[0], pts[-1]
    b0, b3 = (1 - u) ** 3, u ** 3
    b1, b2 = 3 * (1 - u) ** 2 * u, 3 * (1 - u) * u ** 2
    a1, a2 = lt[None, :] * b1[:, None], rt[None, :] * b2[:, None]
    c00, c01, c11 = (a1 * a1).sum(), (a1 * a2).sum(), (a2 * a2).sum()
    tmp = pts - (np.outer(b0 + b1, p0) + np.outer(b2 + b3, p3))
    x0, x1 = (a1 * tmp).sum(), (a2 * tmp).sum()
    det = c00 * c11 - c01 * c01
    seg = np.linalg.norm(p3 - p0)
    if abs(det) > 1e-12:
        al, ar = (x0 * c11 - x1 * c01) / det, (c00 * x1 - c01 * x0) / det
    else:
        al = ar = 0.0
    eps = 1e-6 * seg
    if al < eps or ar < eps:
        al = ar = seg / 3.0
    return np.array([p0, p0 + lt * al, p3 + rt * ar, p3])


def _reparam(c, pts, u):
    d = bezier_q(c, u) - pts
    q1, q2 = _q1(c, u), _q2(c, u)
    num = (d * q1).sum(1)
    den = (q1 * q1).sum(1) + (d * q2).sum(1)
    ok = np.abs(den) > 1e-12
    out = u.copy()
    out[ok] = u[ok] - num[ok] / den[ok]
    return np.clip(out, 0, 1)


def _max_err(c, pts, u):
    d = ((bezier_q(c, u) - pts) ** 2).sum(1)
    i = int(np.argmax(d[1:-1])) + 1 if len(d) > 2 else 0
    return float(d[i]), i


def _fit(pts, lt, rt, err, depth=0):
    if len(pts) == 2:
        dist = np.linalg.norm(pts[1] - pts[0]) / 3.0
        return [np.array([pts[0], pts[0] + lt * dist, pts[1] + rt * dist, pts[1]])]
    u = _chord_param(pts)
    c = _generate(pts, u, lt, rt)
    e, split = _max_err(c, pts, u)
    if e < err:
        return [c]
    if e < err * 16:                               # близко — пробуем уточнить параметризацию
        for _ in range(12):
            u = _reparam(c, pts, u)
            c = _generate(pts, u, lt, rt)
            e, split = _max_err(c, pts, u)
            if e < err:
                return [c]
    if depth > 24 or len(pts) < 5:
        return [c]
    split = min(max(split, 2), len(pts) - 3)
    ct = _norm(pts[split - 1] - pts[split + 1])
    return _fit(pts[:split + 1], lt, ct, err, depth + 1) + _fit(pts[split:], -ct, rt, err, depth + 1)


def fit_open(pts, error, lt=None, rt=None, tan_n=6):
    """Подгонка незамкнутой ломаной; lt/rt — касательные на концах (иначе по первым точкам)."""
    pts = np.asarray(pts, np.float64)
    if len(pts) < 2:
        return []
    k = min(tan_n, len(pts) - 1)
    if lt is None:
        lt = _norm(pts[k] - pts[0])
    if rt is None:
        rt = _norm(pts[-1 - k] - pts[-1])
    return _fit(pts, np.asarray(lt, np.float64), np.asarray(rt, np.float64), error * error)


def resample(poly, step, closed=True):
    """Равномерная по длине дуги выборка ломаной."""
    p = np.vstack([poly, poly[:1]]) if closed else poly
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.r_[0, np.cumsum(seg)]
    n = max(int(s[-1] / step), 8)
    t = np.linspace(0, s[-1], n, endpoint=not closed)
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], 1)


def _turn(poly, k):
    n = len(poly)
    prev, nxt = np.roll(poly, k, axis=0), np.roll(poly, -k, axis=0)
    v1, v2 = poly - prev, nxt - poly
    cosang = (v1 * v2).sum(1) / (np.linalg.norm(v1, axis=1) * np.linalg.norm(v2, axis=1) + 1e-12)
    return np.degrees(np.arccos(np.clip(cosang, -1, 1)))


def find_corners(poly, win, deg):
    """Индексы углов замкнутой ломаной. Угол — поворот больше deg на малом окне ±win И заметный поворот на окне вдвое шире:
    настоящий кончик не пропадает при взгляде «издалека», а ступенька или зазубрина — пропадает."""
    n = len(poly)
    k = max(int(win), 2)
    turn = _turn(poly, k)
    wide = _turn(poly, int(2.2 * k))
    idx = []
    for i in range(n):
        if turn[i] < deg or wide[max(range(i - k, i + k + 1), key=lambda q: wide[q % n]) % n] < 0.75 * deg:
            continue
        w = np.arange(i - k, i + k + 1) % n
        if turn[i] >= turn[w].max() - 1e-9:
            idx.append(i)
    # подавить слабые углы рядом с заметно более сильным (у кончика штриха оба края близко и «углов» набирается гроздь)
    reach = 3 * k
    strong = []
    for i in idx:
        nb = [q for q in idx if q != i and min((q - i) % n, (i - q) % n) <= reach]
        if any(turn[q] >= 1.4 * turn[i] for q in nb):
            continue
        strong.append(i)
    idx = strong
    # убрать дубли рядом
    out = []
    for i in idx:
        if not out or (i - out[-1]) > k:
            out.append(i)
    if len(out) > 1 and (out[0] + n - out[-1]) <= k:
        out.pop()
    # «дребезг»: два угла рядом, а общий поворот небольшой — это одна зазубрина, а не угол
    span = 3 * k
    changed = True
    while changed and len(out) > 1:
        changed = False
        for t in range(len(out)):
            i, j = out[t], out[(t + 1) % len(out)]
            gap = (j - i) % n
            if gap == 0 or gap > span:
                continue
            a = poly[(i - span) % n]; b = poly[i]; c = poly[j]; d = poly[(j + span) % n]
            v1, v2 = b - a, d - c
            cosang = float(np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-12))
            net = np.degrees(np.arccos(np.clip(cosang, -1, 1)))
            if net < deg:
                for q in sorted({t, (t + 1) % len(out)}, reverse=True):
                    out.pop(q)
            else:
                out.pop(t if turn[i] < turn[j] else (t + 1) % len(out))
            changed = True
            break
    return out


def fit_closed(poly, corners, error):
    """Замкнутая ломаная -> список кубических Безье; в углах касательные разрываются, между углами гладко."""
    n = len(poly)
    if not corners:
        # гладкий замкнутый контур: режем в двух противоположных точках, касательные — по соседним точкам
        k = 6
        m = n // 2
        t0 = _norm(poly[k % n] - poly[-k])
        tm = _norm(poly[(m + k) % n] - poly[m - k])
        a = poly[:m + 1]
        b = np.vstack([poly[m:], poly[:1]])
        return fit_open(a, error, lt=t0, rt=-tm) + fit_open(b, error, lt=tm, rt=-t0)
    segs = []
    m = len(corners)
    for a in range(m):
        i, j = corners[a], corners[(a + 1) % m]
        idx = np.arange(i, j + 1) if j > i else np.r_[np.arange(i, n), np.arange(0, j + 1)]
        segs += fit_open(poly[idx], error)
    return segs


def sample_beziers(beziers, per_px=1.0):
    """Плотная ломаная по кривым — для заливки маски."""
    pts = []
    for c in beziers:
        L = np.linalg.norm(c[3] - c[0]) + np.linalg.norm(c[1] - c[0]) + np.linalg.norm(c[2] - c[3])
        n = max(int(L * per_px), 4)
        pts.append(bezier_q(c, np.linspace(0, 1, n, endpoint=False)))
    return np.vstack(pts) if pts else np.zeros((0, 2))


# ----------------------------------------------------------------------------- сглаживание контура
def _kernel(sigma):
    k = int(3 * sigma) + 1
    x = np.arange(-k, k + 1)
    w = np.exp(-x ** 2 / (2.0 * sigma * sigma))
    return k, w / w.sum()


def gauss_open(pts, sigma):
    """Гауссово сглаживание незамкнутой ломаной с неподвижными концами (нечётное отражение у концов)."""
    n = len(pts)
    if sigma < 0.3 or n < 5:
        return pts.copy()
    k, w = _kernel(sigma)
    k = min(k, n - 1)
    x = np.arange(-k, k + 1)
    w = np.exp(-x ** 2 / (2.0 * sigma * sigma)); w /= w.sum()
    head = 2 * pts[0] - pts[1:k + 1][::-1]
    tail = 2 * pts[-1] - pts[-k - 1:-1][::-1]
    ext = np.vstack([head, pts, tail])
    return np.stack([np.convolve(ext[:, i], w, mode='valid') for i in range(2)], 1)


def gauss_closed(pts, sigma):
    n = len(pts)
    if sigma < 0.3 or n < 8:
        return pts.copy()
    k, w = _kernel(sigma)
    k = min(k, n // 2 - 1)
    x = np.arange(-k, k + 1)
    w = np.exp(-x ** 2 / (2.0 * sigma * sigma)); w /= w.sum()
    ext = np.vstack([pts[-k:], pts, pts[:k]])
    return np.stack([np.convolve(ext[:, i], w, mode='valid') for i in range(2)], 1)


def _curvature(pts, step, closed):
    if closed:
        p = np.vstack([pts[-2:], pts, pts[:2]])
        d1 = (p[3:-1] - p[1:-3]) / (2 * step)
        d2 = (p[3:-1] - 2 * p[2:-2] + p[1:-3]) / (step * step)
        d1, d2 = d1[:len(pts)], d2[:len(pts)]
        d1 = (np.roll(pts, -1, 0) - np.roll(pts, 1, 0)) / (2 * step)
        d2 = (np.roll(pts, -1, 0) - 2 * pts + np.roll(pts, 1, 0)) / (step * step)
    else:
        d1 = np.gradient(pts, step, axis=0)
        d2 = np.gradient(d1, step, axis=0)
    den = (d1[:, 0] ** 2 + d1[:, 1] ** 2) ** 1.5 + 1e-12
    return np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / den


def adaptive_gauss(pts, step, closed, sig_min, sig_max, ratio):
    """Сглаживание, сила которого зависит от радиуса кривизны в точке: R * ratio, но не меньше sig_min и не больше sig_max
    (в единицах длины). Длинные плавные края выравниваются сильно, закруглённые окончания и засечки почти не трогаются."""
    g = gauss_closed if closed else gauss_open
    # радиус кривизны считаем по СИЛЬНО сглаженной копии: мелкие зазубрины (шум кромки) иначе выглядят как «настоящие» изгибы
    ref = g(pts, max(sig_max, 3.0) / step)
    R = 1.0 / np.maximum(_curvature(ref, step, closed), 1e-4)
    sig = np.clip(R * ratio, sig_min, sig_max)
    levels = np.unique(np.round(np.geomspace(max(sig_min, 0.4), max(sig_max, sig_min + 0.1), 7), 2))
    stack = np.stack([g(pts, s_ / step) for s_ in levels], 0)           # (L, n, 2)
    idx = np.clip(np.searchsorted(levels, sig) - 1, 0, len(levels) - 2)
    lo, hi = levels[idx], levels[idx + 1]
    t = np.clip((sig - lo) / (hi - lo + 1e-9), 0, 1)[:, None]
    r = np.arange(len(pts))
    return stack[idx, r] * (1 - t) + stack[idx + 1, r] * t


def build_outline(raw, step=0.5, corner_deg=40.0, corner_win=3.0, light=1.5,
                  sig_min=1.0, sig_max=8.0, ratio=0.12, tol=0.5):
    """Из «шумной» замкнутой ломаной (субпиксельная изолиния) — чистый контур:
    выборка с постоянным шагом -> поиск углов -> сглаживание каждой дуги между углами -> кубические кривые Безье.
    Возвращает (список кривых Безье в виде массивов 4x2)."""
    poly = resample(raw, step, closed=True)
    if len(poly) < 12:
        return []
    ref = gauss_closed(poly, light / step)
    corners = find_corners(ref, corner_win / step, corner_deg)
    n = len(poly)
    out = []
    if not corners:
        sm = adaptive_gauss(poly, step, True, sig_min, sig_max, ratio)
        return fit_closed(sm, [], tol)
    m = len(corners)
    for a_ in range(m):
        i, j = corners[a_], corners[(a_ + 1) % m]
        idx = np.arange(i, j + 1) if j > i else np.r_[np.arange(i, n), np.arange(0, j + 1)]
        arc = ref[idx] if len(idx) < 6 else poly[idx]
        if len(arc) >= 8:
            arc = adaptive_gauss(arc, step, False, sig_min, sig_max, ratio)
        out += fit_open(arc, tol) if len(arc) >= 3 else [np.array([arc[0], arc[0], arc[-1], arc[-1]])]
    return out
