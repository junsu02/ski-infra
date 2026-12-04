"""폰 기울기(카메라 roll) 추정 → roll.npz

두 가지를 합친다.
1. 상대값(자이로 역할): 스키어를 가린 배경 특징점을 프레임 사이에서 추적해 화면 회전량을 누적한다.
   빠른 흔들림까지 잡지만 시간이 지나면 조금씩 밀린다.
2. 절대값(지평선 역할): 나무·리프트 기둥·건물 모서리처럼 실제로 수직인 선분들을 찾아
   그 소실점으로 '진짜 위쪽' 방향을 잰다. 밀리지 않지만 수직선이 없는 프레임에서는 비고 잡음이 있다.
합친 값 psi(t)는 진짜 수직선이 화면에서 기운 각도(°)다. 부호는 몸 기울기와 같다(+ = 위쪽이 화면 오른쪽).
몸 기울기에서 psi를 빼면 폰 기울기가 빠진 값이 된다.
"""
from __future__ import annotations

import time

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d

LK = dict(winSize=(21, 21), maxLevel=3,
          criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))


def _mask(box, shape, pad: float = 0.5) -> np.ndarray:
    """255 = 배경(쓸 곳), 0 = 스키어 주변(뺄 곳)."""
    m = np.full(shape, 255, np.uint8)
    if box is not None and np.isfinite(box[0]):
        x0, y0, x1, y1 = box
        px, py = pad * (x1 - x0) + 6, pad * (y1 - y0) + 6
        m[int(max(y0 - py, 0)):int(y1 + py), int(max(x0 - px, 0)):int(x1 + px)] = 0
    return m


def _rotation(a: np.ndarray, b: np.ndarray, mask: np.ndarray) -> tuple[float, int]:
    """a→b 화면 회전각(°). 닮음변환(회전·배율·이동)을 RANSAC으로 맞춘다."""
    p0 = cv2.goodFeaturesToTrack(a, maxCorners=400, qualityLevel=0.01, minDistance=8, mask=mask, blockSize=7)
    if p0 is None or len(p0) < 15:
        return np.nan, 0
    p1, st, _ = cv2.calcOpticalFlowPyrLK(a, b, p0, None, **LK)
    p0b, st2, _ = cv2.calcOpticalFlowPyrLK(b, a, p1, None, **LK)
    fb = np.linalg.norm((p0 - p0b).reshape(-1, 2), axis=1)
    good = (st.ravel() == 1) & (st2.ravel() == 1) & (fb < 0.8)
    if good.sum() < 12:
        return np.nan, 0
    M, inl = cv2.estimateAffinePartial2D(p0[good], p1[good], method=cv2.RANSAC,
                                         ransacReprojThreshold=1.0, maxIters=3000, confidence=0.995)
    if M is None or inl is None or inl.sum() < 10:
        return np.nan, 0
    # 이미지 좌표(y 아래쪽)에서 각이 +이면 화면 내용이 시계 방향으로 돈 것 = 수직선 위쪽이 오른쪽으로 감
    return float(np.degrees(np.arctan2(M[1, 0], M[0, 0]))), int(inl.sum())


def _vp_err(V: np.ndarray, mid: np.ndarray, u: np.ndarray) -> np.ndarray:
    """각 선분 방향과 '선분 중점→소실점' 방향 사이 각(°)."""
    q = V[:2] / V[2] - mid if abs(V[2]) > 1e-9 else np.broadcast_to(V[:2], mid.shape)
    q = q / (np.linalg.norm(q, axis=1, keepdims=True) + 1e-12)
    return np.degrees(np.arccos(np.clip(np.abs((q * u).sum(1)), 0, 1)))


def _vertical_roll(lsd, g: np.ndarray, mask: np.ndarray, rng, max_tilt: float = 20.0):
    """수직 구조물 선분들의 소실점으로 잰 '진짜 위쪽'의 화면 내 기울기(°), 근거 선분 길이 합, 선분 수."""
    H, W = g.shape
    lines = lsd.detect(g)[0]
    if lines is None:
        return np.nan, 0.0, 0
    x1, y1, x2, y2 = lines.reshape(-1, 4).T
    sw = y2 > y1  # 아래→위 순서로 맞춘다
    xb, yb, xt, yt = np.where(sw, x2, x1), np.where(sw, y2, y1), np.where(sw, x1, x2), np.where(sw, y1, y2)
    dx, dy = xt - xb, yb - yt
    length = np.hypot(dx, dy)
    ang = np.degrees(np.arctan2(dx, dy))
    mx = ((xb + xt) / 2).astype(int).clip(0, W - 1)
    my = ((yb + yt) / 2).astype(int).clip(0, H - 1)
    sel = (np.abs(ang) < max_tilt) & (length >= 0.04 * H) & (mask[my, mx] > 0)
    k = int(sel.sum())
    if k < 4:
        return np.nan, 0.0, k
    cx, cy, s = W / 2, H / 2, float(H)
    P1 = np.c_[(xb[sel] - cx) / s, (yb[sel] - cy) / s, np.ones(k)]
    P2 = np.c_[(xt[sel] - cx) / s, (yt[sel] - cy) / s, np.ones(k)]
    Lh = np.cross(P1, P2)
    Lh /= np.linalg.norm(Lh[:, :2], axis=1, keepdims=True) + 1e-12
    u = (P2 - P1)[:, :2]
    u /= np.linalg.norm(u, axis=1, keepdims=True) + 1e-12
    mid = (P1 + P2)[:, :2] / 2
    w = length[sel]
    best, best_inl = -1.0, None
    for _ in range(150):
        i, j = rng.choice(k, 2, replace=False)
        V = np.cross(Lh[i], Lh[j])
        if np.linalg.norm(V) < 1e-12:
            continue
        inl = _vp_err(V / np.linalg.norm(V), mid, u) < 1.5
        sc = w[inl].sum()
        if sc > best:
            best, best_inl = sc, inl
    if best_inl is None or best_inl.sum() < 3:
        return np.nan, 0.0, k
    A = Lh[best_inl] * np.sqrt(w[best_inl])[:, None]
    V = np.linalg.svd(A)[2][-1]
    q0 = V[:2] / V[2] if abs(V[2]) > 1e-9 else V[:2]   # 화면 중심 → 소실점
    up = q0 if q0[1] < 0 else -q0                      # 위쪽(화면 y가 줄어드는 쪽)을 향하게
    return float(np.degrees(np.arctan2(up[0], -up[1]))), float(w[best_inl].sum()), int(best_inl.sum())


def _wmedian(x: np.ndarray, w: np.ndarray) -> float:
    o = np.argsort(x)
    cw = np.cumsum(w[o])
    return float(x[o][np.searchsorted(cw, cw[-1] / 2)])


def fuse(dth: np.ndarray, vp: np.ndarray, vp_w: np.ndarray, fps: float, sigma_s: float = 3.0) -> dict:
    """상대값 누적 + 절대값으로 천천히 끌어당기기(보완 필터)."""
    n = len(dth)
    d = dth.copy()
    good = np.isfinite(d)
    idx = np.arange(n)
    if good.any():
        d[~good] = np.interp(idx[~good], idx[good], d[good])
    else:
        d[:] = 0
    d[0] = 0.0
    rel = np.cumsum(d)
    ok = np.isfinite(vp) & (vp_w > 0)
    if not ok.any():
        return dict(psi=rel - rel.mean(), rel=rel, offset=np.zeros(n), anchored=False)
    r = np.where(ok, vp - rel, 0.0)
    w0 = np.where(ok, np.minimum(vp_w, np.percentile(vp_w[ok], 90)), 0.0)
    w = w0.copy()
    glob = _wmedian(r[ok], w[ok])
    off = np.full(n, glob)
    for _ in range(3):  # 튀는 절대값(숲 무늬 등)은 점점 덜 믿는다
        num = gaussian_filter1d(r * w, sigma_s * fps, mode='nearest')
        den = gaussian_filter1d(w, sigma_s * fps, mode='nearest')
        off = np.where(den > 1e-3 * w0.max() / (sigma_s * fps), num / np.maximum(den, 1e-12), glob)
        w = w0 / (1.0 + (np.abs(r - off) / 3.0) ** 2)
    return dict(psi=rel + off, rel=rel, offset=off, anchored=True)


def estimate(video: str, boxes: np.ndarray, log=None) -> dict:
    log = log or (lambda m: print(m, flush=True))
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = len(boxes)
    dth, ninl = np.full(n, np.nan), np.zeros(n, int)
    vp, vp_w, vp_n = np.full(n, np.nan), np.zeros(n), np.zeros(n, int)
    lsd = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
    rng = np.random.default_rng(0)
    prev = prev_mask = None
    t0 = time.time()
    for i in range(n):
        ok, f = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        mask = _mask(boxes[i], g.shape)
        if prev is not None:
            dth[i], ninl[i] = _rotation(prev, g, prev_mask & mask)
        vp[i], vp_w[i], vp_n[i] = _vertical_roll(lsd, g, mask, rng)
        prev, prev_mask = g, mask
    cap.release()
    out = fuse(dth, vp, vp_w, fps)
    out.update(dth=dth, ninl=ninl, vp=vp, vp_w=vp_w, vp_n=vp_n, fps=fps, seconds=time.time() - t0)
    log(f'  폰 기울기: 회전 추정 성공 {np.isfinite(dth[1:]).mean():.0%} 프레임, '
        f'수직선 기준 {np.isfinite(vp).mean():.0%} 프레임, {out["seconds"]:.0f}초')
    return out
