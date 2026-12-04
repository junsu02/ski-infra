"""포즈 → 몸 기울기·외향·턴 분할·턴별 측정값·촬영 품질 검사 → analysis.json

용어
- 몸 기울기(inclination): 발목 중심→어깨 중심 선이 '진짜 수직'과 이루는 각. 폰 기울기(psi)를 뺀 값이다.
  부호는 화면 기준(+ = 화면 오른쪽). 뒤에서 찍으면 화면 오른쪽 = 스키어의 오른쪽, 앞에서 찍으면 반대다.
- 외향(angulation): 다리선(발목→골반)보다 상체선(골반→어깨)이 얼마나 덜 기울었는가(°). + = 상체가 바깥으로 버팀.
  폰 기울기는 두 선에 똑같이 섞이므로 외향에는 영향이 없다.
- 턴 정점: 몸 기울기가 가장 큰 순간. 전환: 정점과 다음 정점 사이에서 몸이 수직을 지나는 순간(엣지 전환).
- 턴: 전환 → 정점 → 다음 전환. 앞뒤 전환이 모두 보이면 '완전한 턴'.
- 전환 주춤: 앞 정점→다음 정점 기울기 변화의 15~85% 구간에서 기울기가 4° 폭 안에 0.5초 넘게 머물면 '멈춤',
  4° 넘게 반대로 되돌아가면 '되돌림'. 정점 근처의 흔들림은 세지 않는다.

자세 측정값(KSIA 종목설명에서 가져온 것). 모두 조종단계(턴 정점 → 다음 전환)의 중앙값이다.
- 기본자세 4선 평행: 종목설명의 알파인 베이직 포지션 그림은 어깨·골반·무릎·발 높이에 나란한 선 4개를 긋고
  이를 좋은 자세의 조건으로 든다. 어깨·골반·무릎선이 발목선과 이루는 각 중 가장 큰 값(°). 0이면 네 선이 나란하다.
  선별 값은 부호가 있다: + = 그 선의 턴 안쪽 끝이 발목선보다 낮음(예: 어깨 + = 안쪽 어깨가 떨어짐).
  카메라가 기울면 네 선이 똑같이 돌아가므로 폰 기울기와 무관하다.
- 상체/다리 기울기 폭: 숏턴의 바인슈필(상체는 아래로 고정, 다리만 좌우로). 상체선(골반→어깨)이 움직인 각 폭 ÷
  다리선(발목→골반)이 움직인 각 폭. 0 = 상체 고정, 1 = 상체가 다리와 똑같이 기운다.
- 스탠스: 두 발목 사이 거리(다리 축에 수직인 성분) ÷ 두 골반 관절 사이 거리. 골반 관절은 실제 엉덩이 바깥보다
  안쪽에 있어서 힙 넓이 스탠스여도 1보다 크게 나온다.
기준값(임계값)은 모두 임시다. 파트너 강사와 기준표를 맞춘 뒤 고친다. 자세 측정값은 좋고 나쁨의 기준이 아직 없다.
"""
from __future__ import annotations

import datetime as dt
import warnings
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks, savgol_filter

from .kpts import CORE, FEET, LINE_PAIRS, I

VERSION = '0.2.0'
CONF_THR = 0.3          # 핵심 관절 평균 점수가 이보다 낮은 프레임은 버린다(RTMPose SimCC 점수 기준)
MAX_GAP_S = 0.35        # 이보다 짧은 빈칸만 보간한다
APEX_PROM_DEG = 8.0     # 턴 정점으로 볼 최소 기울기 변화
APEX_MIN_DEG = 5.0      # 턴 정점은 그 턴 쪽으로 최소 이만큼 기울어 있어야 한다(골짜기 안의 흔들림 제외)
APEX_DIST_S = 0.35      # 정점 사이 최소 간격
MID = (0.15, 0.85)      # 전환 중간 구간: 앞 정점→다음 정점 기울기 변화의 15~85%. 정점 근처 흔들림은 주춤으로 안 본다
HESITATE_DEG = 4.0      # 전환 중간에 몸이 이만큼 되돌아가면 '되돌림'
STALL_BAND_DEG = 4.0    # 전환 중간에 기울기가 이 폭 안에 머무른 시간이
STALL_MIN_S = 0.5       # 이보다 길면 '멈춤'
MAX_HALF_CYCLE_S = 4.0  # 정점 간격이 이보다 길면 리듬 통계에서 뺀다(추적 끊김 등)
JUMP_LOG_H, JUMP_DC = 0.3, 0.8  # 한 프레임 사이 키 35% 이상 변화나 몸 키 0.8배 이상 이동 = 다른 사람으로 넘어갔을 수 있음
FORM_MIN_SCORE = 0.3    # 자세 측정값: 어깨·골반·무릎·발목 8점이 모두 이 점수 이상인 프레임만 쓴다
FORM_MIN_PX = 2.0       # 자세 측정값: 좌우 관절 사이가 이보다 가까우면(겹침) 선의 각을 믿을 수 없다
FORM_MIN_REL = 0.25     # 골반·무릎·발목선이 어깨 폭의 이 비율보다 짧으면 좌우 관절이 겹쳐 잡힌 것으로 보고 뺀다
                        # (원본영상: 골반/어깨 폭 중앙값 0.63, 겹친 프레임은 0.1 안팎)
FORM_MIN_FRAC = 0.3     # 조종단계 프레임 중 이 비율 이상을 잴 수 있어야 턴별 값을 낸다
TORSO_MIN_LEG_DEG = 5.0  # 다리가 이보다 덜 움직인 턴은 상체/다리 비율을 내지 않는다(0에 가까운 값으로 나누게 됨)

QUALITY = {  # (주의, 탈락) 기준 — 임시
    'skier_height_px': (80, 40),
    'pose_ok_ratio': (0.8, 0.5),
    'complete_turns': (None, 4),      # SAJ 온라인 검정 규칙: 4턴 이상
    'duration_s': (60, None),         # SAJ: 1분 이내
    'camera_roll_range_deg': (10, None),
    'tracking_jumps': (0, None),
}


def _angle(v: np.ndarray) -> np.ndarray:
    """화면 세로축 기준 각(°). + = 위쪽 끝이 화면 오른쪽."""
    return np.degrees(np.arctan2(v[..., 0], -v[..., 1]))


def _wrap90(a):
    return (a + 90.0) % 180.0 - 90.0


def _line_angle(K: np.ndarray, a: int, b: int) -> np.ndarray:
    """관절 a–b를 잇는 선이 화면 가로축과 이루는 각(°, -90~90, 방향 무관). + = 오른쪽 끝이 아래."""
    d = K[:, b, :2] - K[:, a, :2]
    return _wrap90(np.degrees(np.arctan2(d[:, 1], d[:, 0])))


def frame_lines(k: np.ndarray, thr: float = 0.2, ext: float = 0.35) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """그림용: 한 프레임의 어깨·골반·무릎·발목선을 양 끝으로 ext배씩 늘린 선분 [(이름, 시작점, 끝점)]."""
    out = []
    for name, (a, b) in LINE_PAIRS.items():
        if min(k[a, 2], k[b, 2]) < thr or not np.isfinite(k[[a, b], :2]).all():
            continue
        d = k[b, :2] - k[a, :2]
        out.append((name, k[a, :2] - ext * d, k[b, :2] + ext * d))
    return out


def _runs(m: np.ndarray) -> list[tuple[int, int]]:
    """True가 이어진 구간 [(시작, 끝+1)]."""
    out, i, n = [], 0, len(m)
    while i < n:
        if m[i]:
            j = i
            while j < n and m[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def _fill(x: np.ndarray, maxgap: int) -> np.ndarray:
    y, ok = x.copy(), np.isfinite(x)
    if ok.sum() < 2:
        return y
    idx = np.arange(len(x))
    xi = np.interp(idx, idx[ok], x[ok])
    for a, b in _runs(~ok):
        if b - a <= maxgap and a > 0 and b < len(x):
            y[a:b] = xi[a:b]
    return y


def _smooth(x: np.ndarray, w: int) -> np.ndarray:
    y = np.full_like(x, np.nan)
    for a, b in _runs(np.isfinite(x)):
        y[a:b] = savgol_filter(x[a:b], w, 2) if b - a > w else x[a:b]
    return y


def _apexes(inc: np.ndarray, fps: float, base: float = 0.0) -> list[tuple[int, int]]:
    """이어진 구간마다 정점을 찾고(구간 끝은 정점으로 치지 않음) 구간 안에서 좌우가 번갈도록 정리. [(프레임, ±1)]
    추적이 끊긴 구간을 사이에 둔 같은 쪽 정점은 합치지 않는다(사이의 반대쪽 정점을 못 본 것일 뿐이다).
    base는 '똑바로 선' 기울기. 폰 기울기를 뺐으면 0이다."""
    dist = max(1, int(APEX_DIST_S * fps))
    out = []
    for a, b in _runs(np.isfinite(inc)):
        seg = inc[a:b]
        cand = [(a + p, 1) for p in find_peaks(seg, prominence=APEX_PROM_DEG, distance=dist)[0]
                if seg[p] - base >= APEX_MIN_DEG]
        cand += [(a + p, -1) for p in find_peaks(-seg, prominence=APEX_PROM_DEG, distance=dist)[0]
                 if base - seg[p] >= APEX_MIN_DEG]
        alt = []
        for p, s in sorted(cand):
            if alt and alt[-1][1] == s:
                if abs(inc[p]) > abs(inc[alt[-1][0]]):
                    alt[-1] = (p, s)
            else:
                alt.append((p, s))
        out += alt
    return out


def _transition(inc: np.ndarray, a: int, b: int):
    """정점 a→b 사이 엣지 전환 시각(프레임, 소수). 수직(0°)을 마지막으로 지나는 순간, 없으면 두 정점의 중간값."""
    seg = inc[a:b + 1]
    if not np.isfinite(seg).all():
        return None
    for level in (0.0, (inc[a] + inc[b]) / 2):
        y = seg - level
        idx = np.where(y[:-1] * y[1:] < 0)[0]
        if len(idx):
            j = idx[-1]
            return a + j + y[j] / (y[j] - y[j + 1])
    return None


def _transition_events(inc: np.ndarray, a: int, b: int, fps: float) -> dict | None:
    """정점 a→b 전환 중간 구간(MID)에서 몸이 되돌아간 최대 각(°)과, 기울기가 좁은 폭에 머문 가장 긴 시간(초)."""
    seg = inc[a:b + 1]
    if not np.isfinite(seg).all() or inc[b] == inc[a]:
        return None
    y = (seg - inc[a]) / (inc[b] - inc[a])            # 앞 정점 0 → 다음 정점 1
    mid = (y > MID[0]) & (y < MID[1])
    z = np.sign(inc[b] - inc[a]) * seg                 # 전환 방향으로 커지게 뒤집은 값
    n = len(seg)
    back, jr = 0.0, a
    for i in range(1, n - 1):  # 되돌림 = z의 국소 최대 → 다시 넘기 전까지의 최소. 둘 다 중간 구간 안이어야 한다
        if not (mid[i] and z[i] >= z[i - 1] and z[i] > z[i + 1]):
            continue
        j = jmin = i + 1
        while j < n and z[j] <= z[i]:
            if z[j] < z[jmin]:
                jmin = j
            j += 1
        if mid[jmin] and z[i] - z[jmin] > back:
            back, jr = float(z[i] - z[jmin]), a + i
    best, bi = 0, None
    for i in np.where(mid)[0]:
        lo = hi = seg[i]
        j = i
        while j + 1 < n and mid[j + 1]:
            lo, hi = min(lo, seg[j + 1]), max(hi, seg[j + 1])
            if hi - lo > STALL_BAND_DEG:
                break
            j += 1
        if j - i + 1 > best:
            best, bi = j - i + 1, i
    return dict(back_deg=back, back_f=jr, stall_s=best / fps, stall_f=None if bi is None else a + bi)


def _centers(b: np.ndarray) -> np.ndarray:
    return (b[:, :2] + b[:, 2:4]) / 2


def _check(name: str, value, msg: str) -> dict:
    warn, fail = QUALITY[name]
    level = 'ok'
    if value is None:
        level = 'warn'
    else:
        lower_is_bad = name in ('skier_height_px', 'pose_ok_ratio', 'complete_turns')
        bad = (lambda v, th: v < th) if lower_is_bad else (lambda v, th: v > th)
        if fail is not None and bad(value, fail):
            level = 'fail'
        elif warn is not None and bad(value, warn):
            level = 'warn'
    return dict(item=name, value=value, level=level, msg=msg)


def _r(x, nd=2):
    return None if x is None or not np.isfinite(x) else round(float(x), nd)


def _turn_form(p: int, s: int, end, n: int, par, dev: dict, torso, leg, stance) -> dict:
    """조종단계(정점 p → 다음 전환 end)의 자세 측정값. s = 정점의 화면 기준 부호(+ = 화면 오른쪽으로 기욺 = 그쪽이 턴 안쪽)."""
    out = dict(parallel_dev_deg=None, parallel_lines_deg=None, torso_ratio=None, stance_ratio=None)
    if end is None:
        return out
    win = slice(p, min(n, int(np.ceil(end)) + 1))
    need = max(3, FORM_MIN_FRAC * (win.stop - win.start))
    m = np.isfinite(par[win])
    if m.sum() >= need:
        out['parallel_dev_deg'] = _r(np.median(par[win][m]), 1)
        out['parallel_lines_deg'] = {k: _r(s * np.median(v[win][m]), 1) for k, v in dev.items()}
    st = stance[win][np.isfinite(stance[win])]
    if len(st) >= need:
        out['stance_ratio'] = _r(np.median(st))
    tw, lw = torso[win], leg[win]
    mt = np.isfinite(tw) & np.isfinite(lw)
    if mt.sum() >= need and np.ptp(lw[mt]) >= TORSO_MIN_LEG_DEG:
        out['torso_ratio'] = _r(np.ptp(tw[mt]) / np.ptp(lw[mt]))
    return out


def analyze(pose: dict, roll: dict | None = None, view: str = 'behind', video: str = '') -> tuple[dict, dict]:
    K, B = pose['K'], pose['BOX']
    fps, H = float(pose['fps']), int(pose['H'])
    n = len(K)
    t = np.arange(n) / fps
    det = np.isfinite(B[:, 0])
    h = B[:, 3] - B[:, 1]
    with warnings.catch_warnings():  # 검출 안 된 프레임은 전부 NaN이라 경고가 난다
        warnings.simplefilter('ignore', RuntimeWarning)
        conf = np.nanmean(K[:, CORE, 2], axis=1)
    good = det & (conf >= CONF_THR)

    sh = (K[:, I['l_shoulder'], :2] + K[:, I['r_shoulder'], :2]) / 2
    hp = (K[:, I['l_hip'], :2] + K[:, I['r_hip'], :2]) / 2
    an = (K[:, I['l_ankle'], :2] + K[:, I['r_ankle'], :2]) / 2
    psi = np.asarray(roll['psi'][:n], float) if roll is not None else np.zeros(n)
    incl_img = _angle(sh - an)            # 화면 기준(폰 기울기 포함)
    angu_raw = _angle(hp - an) - _angle(sh - hp)  # 다리선 - 상체선
    incl_img[~good] = np.nan
    angu_raw[~good] = np.nan

    gap, w = int(round(MAX_GAP_S * fps)), max(5, int(round(0.375 * fps)) | 1)
    inc_img_s = _smooth(_fill(incl_img, gap), w)
    inc = _smooth(_fill(incl_img - psi, gap), w)      # 폰 기울기를 뺀 값(분석 기준)
    angu = _smooth(_fill(angu_raw, gap), w)
    jitter = np.nanstd((incl_img - psi) - inc)       # 프레임별 값의 떨림(평활화와의 차)

    # 자세 측정값(프레임별). 어깨·골반·무릎·발목 8점이 모두 믿을 만하고 좌우 관절이 겹치지 않은 프레임만 쓴다
    form_ok = good & np.all(K[:, CORE, 2] >= FORM_MIN_SCORE, axis=1)
    th, ln = {}, {}
    for name, (a, b) in LINE_PAIRS.items():
        th[name] = _line_angle(K, a, b)
        ln[name] = np.nan_to_num(np.hypot(*(K[:, b, :2] - K[:, a, :2]).T))
    form_ok &= ln['shoulder'] >= FORM_MIN_PX
    for name in ('hip', 'knee', 'ankle'):
        form_ok &= ln[name] >= np.maximum(FORM_MIN_PX, FORM_MIN_REL * ln['shoulder'])
    dev = {k: np.where(form_ok, _wrap90(th[k] - th['ankle']), np.nan) for k in ('shoulder', 'hip', 'knee')}
    par = np.max(np.abs(np.stack(list(dev.values()), 1)), axis=1)  # 프레임별 4선 평행 오차(가장 어긋난 선)
    torso_raw, leg_raw = _angle(sh - hp) - psi, _angle(hp - an) - psi
    torso_raw[~good] = np.nan
    leg_raw[~good] = np.nan
    torso, leg = _smooth(_fill(torso_raw, gap), w), _smooth(_fill(leg_raw, gap), w)
    axis = hp - an
    axis_len = np.nan_to_num(np.hypot(axis[:, 0], axis[:, 1]))
    with np.errstate(invalid='ignore', divide='ignore'):
        perp = np.stack([-axis[:, 1], axis[:, 0]], 1) / axis_len[:, None]
        ank_w = np.abs(np.sum((K[:, I['r_ankle'], :2] - K[:, I['l_ankle'], :2]) * perp, axis=1))
        stance = np.where(form_ok & (axis_len >= FORM_MIN_PX), ank_w / ln['hip'], np.nan)

    side_sign = 1 if view == 'behind' else -1        # 화면 + 가 스키어의 오른쪽인가
    base = 0.0 if roll is not None else float(np.nanmedian(inc))  # 폰 기울기를 안 뺐으면 중앙값을 '똑바로'로 본다
    alt = _apexes(inc, fps, base)
    pairs = list(zip(alt, alt[1:]))
    trans = [_transition(inc, a, b) for (a, _), (b, _) in pairs]
    events = [_transition_events(inc, a, b, fps) for (a, _), (b, _) in pairs]

    turns = []
    for k, (p, s) in enumerate(alt):
        start = trans[k - 1] if k > 0 else None
        end = trans[k] if k < len(trans) else None
        side = 'R' if s * side_sign > 0 else 'L'
        ev = events[k - 1] if k > 0 else None           # 이 턴으로 들어오는 전환
        row = dict(
            idx=k + 1, side=side, apex_t=_r(p / fps), start_t=_r(start / fps if start is not None else None),
            end_t=_r(end / fps if end is not None else None),
            duration_s=_r((end - start) / fps if start is not None and end is not None else None),
            peak_incl_deg=_r(abs(inc[p]), 1),
            # 화면에서 기운 쪽(s)으로 다리가 상체보다 더 기울었으면 + (찍는 방향과 무관)
            angulation_deg=_r(s * angu[p], 1) if np.isfinite(angu[p]) else None,
            apex_phase=_r((p - start) / (end - start) if start is not None and end is not None else None),
            entry_back_deg=_r(ev['back_deg'], 1) if ev else None,
            entry_stall_s=_r(ev['stall_s']) if ev else None,
            complete=start is not None and end is not None,
        )
        hes = None
        if ev and ev['stall_s'] >= STALL_MIN_S:
            hes = dict(kind='stall', t=_r(ev['stall_f'] / fps), stall_s=_r(ev['stall_s']), back_deg=_r(ev['back_deg'], 1))
        elif ev and ev['back_deg'] >= HESITATE_DEG:
            hes = dict(kind='back', t=_r(ev['back_f'] / fps), stall_s=_r(ev['stall_s']), back_deg=_r(ev['back_deg'], 1))
        row['hesitation'] = hes
        row.update(_turn_form(p, s, end, n, par, dev, torso, leg, stance))
        turns.append(row)

    # 한 프레임 사이 키·위치가 크게 튀는 순간 = 다른 사람·물체로 넘어갔을 수 있음(0.5초 안의 것은 한 번으로 센다)
    c = _centers(B)
    with np.errstate(invalid='ignore', divide='ignore'):
        jump = (np.abs(np.diff(np.log(h))) > JUMP_LOG_H) | (np.hypot(*np.diff(c, axis=0).T) / h[1:] > JUMP_DC)
    jumps = []
    for f in np.where(jump)[0] + 1:
        if not jumps or f - jumps[-1] > 0.5 * fps:
            jumps.append(int(f))

    half = []
    for (a, _), (b, _) in zip(alt, alt[1:]):
        dt_ = (b - a) / fps
        if dt_ <= MAX_HALF_CYCLE_S and np.isfinite(inc[a:b + 1]).all():
            half.append(dt_)
    half = np.array(half)
    comp = [r for r in turns if r['complete']]

    def side_mean(key, sd):
        v = [r[key] for r in turns if r['side'] == sd and r[key] is not None]
        return _r(np.mean(v), 1) if v else None

    rhythm = dict(
        half_cycle_mean_s=_r(half.mean()) if len(half) else None,
        half_cycle_sd_s=_r(half.std()) if len(half) else None,
        half_cycle_cv=_r(half.std() / half.mean()) if len(half) else None,
        n_half_cycles=int(len(half)),
        peak_incl_L=side_mean('peak_incl_deg', 'L'), peak_incl_R=side_mean('peak_incl_deg', 'R'),
        angulation_L=side_mean('angulation_deg', 'L'), angulation_R=side_mean('angulation_deg', 'R'),
        duration_L=side_mean('duration_s', 'L'), duration_R=side_mean('duration_s', 'R'),
        hesitations=[dict(turn=r['idx'], **r['hesitation']) for r in turns if r['hesitation']],
    )

    def agg(key, side=None, nd=1):  # 턴별 자세 값의 중앙값(side = 'L'/'R'이면 그쪽 턴만)
        v = [r[key] for r in turns if r[key] is not None and (side is None or r['side'] == side)]
        return _r(np.median(v), nd) if v else None

    lines_med = {}
    for name in ('shoulder', 'hip', 'knee'):
        v = [r['parallel_lines_deg'][name] for r in turns
             if r['parallel_lines_deg'] and r['parallel_lines_deg'][name] is not None]
        lines_med[name] = _r(np.median(v), 1) if v else None
    form = dict(
        n_turns=sum(r['parallel_dev_deg'] is not None for r in turns),
        parallel_dev_deg=agg('parallel_dev_deg'), parallel_dev_L=agg('parallel_dev_deg', 'L'),
        parallel_dev_R=agg('parallel_dev_deg', 'R'), parallel_lines_deg=lines_med,
        torso_ratio=agg('torso_ratio', nd=2), torso_ratio_L=agg('torso_ratio', 'L', 2),
        torso_ratio_R=agg('torso_ratio', 'R', 2),
        stance_ratio=agg('stance_ratio', nd=2), stance_L=agg('stance_ratio', 'L', 2),
        stance_R=agg('stance_ratio', 'R', 2),
    )

    # 발 6점(Halpe26)으로 스키 방향을 대신할 수 있는가
    fs = K[good][:, FEET, 2]
    foot = {}
    for sd, (heel, toe) in {'L': (I['l_heel'], I['l_big_toe']), 'R': (I['r_heel'], I['r_big_toe'])}.items():
        v = K[good][:, toe, :2] - K[good][:, heel, :2]
        ln = np.hypot(v[:, 0], v[:, 1])
        ang = np.degrees(np.arctan2(v[:, 1], v[:, 0]))
        jit = np.abs((np.diff(ang) + 180) % 360 - 180)
        foot[sd] = dict(heel_toe_px_median=_r(np.median(ln), 1),
                        heel_toe_over_height=_r(np.median(ln / h[good]), 3),
                        angle_jump_deg_median=_r(np.median(jit), 1))
    feet = dict(score_mean=_r(np.nanmean(fs)), score_mean_core=_r(np.nanmean(conf[good])), **foot)

    longest = max([(b - a) / fps for a, b in _runs(np.isfinite(inc))], default=0.0)
    roll_range = None
    if roll is not None:
        roll_range = float(np.percentile(psi, 95) - np.percentile(psi, 5))
    # 스키어 키 = 머리끝(Halpe 'head')부터 가장 낮은 발목·뒤꿈치까지(px). 추적 상자 높이는 여백이 붙어 있어 쓰지 않는다
    feet_y = K[:, [I['l_ankle'], I['r_ankle'], I['l_heel'], I['r_heel']], 1]
    body_h = np.where(good, np.nanmax(np.where(np.isfinite(feet_y), feet_y, -np.inf), axis=1) - K[:, I['head'], 1], np.nan)
    hmed = float(np.nanmedian(body_h)) if np.isfinite(body_h).any() else 0.0
    checks = [
        _check('skier_height_px', round(hmed), f'스키어 키 중앙값 {hmed:.0f}px (화면 높이 {H}px)'),
        _check('pose_ok_ratio', round(float(good.mean()), 2), f'관절을 믿을 만한 프레임 {good.mean():.0%}'),
        _check('complete_turns', len(comp), f'앞뒤 전환이 모두 보이는 턴 {len(comp)}개'),
        _check('duration_s', round(n / fps, 1), f'영상 길이 {n / fps:.0f}초'),
        _check('tracking_jumps', len(jumps), f'추적 상자가 튄 순간 {len(jumps)}번'
               + (f' ({", ".join(f"{j / fps:.1f}초" for j in jumps[:6])})' if jumps else '')),
    ]
    if roll_range is not None:
        checks.append(_check('camera_roll_range_deg', round(roll_range, 1),
                             f'폰 기울기 변화 폭 {roll_range:.0f}° (5~95% 구간)'))
    levels = [c['level'] for c in checks]
    verdict = 'fail' if 'fail' in levels else 'warn' if 'warn' in levels else 'ok'

    res = dict(
        meta=dict(video=Path(video).name, fps=fps, width=int(pose['W']), height=H, frames=n,
                  duration_s=round(n / fps, 2), view=view, pipeline=VERSION,
                  models=dict(detector='YOLOX-tiny/m (HumanArt), Apache-2.0',
                              pose='RTMPose-m Halpe26 (body7), Apache-2.0', runtime='ONNX Runtime via rtmlib'),
                  roll_corrected=roll is not None,
                  created=dt.datetime.now().isoformat(timespec='seconds')),
        tracking=dict(detected_ratio=_r(det.mean()), pose_ok_ratio=_r(good.mean()),
                      skier_height_px_median=_r(hmed, 0), longest_continuous_s=_r(longest, 1),
                      incl_jitter_deg=_r(jitter), jumps_t=[_r(j / fps) for j in jumps],
                      gaps=[[_r(a / fps, 1), _r(b / fps, 1)] for a, b in _runs(~det) if b - a >= int(0.5 * fps)]),
        quality=dict(verdict=verdict, checks=checks),
        rhythm=rhythm,
        form=form,
        turns=turns,
        feet=feet,
    )
    series = dict(t=t, incl_img=incl_img, psi=psi, inc_img_s=inc_img_s, inc=inc, angu=angu, h=h, body_h=body_h, det=det,
                  good=good, conf=conf, par_dev=par, torso=torso, leg=leg, stance=stance,
                  apex=np.array([p for p, _ in alt], int),
                  apex_sign=np.array([s for _, s in alt], int),
                  trans=np.array([x for x in trans if x is not None], float))
    return res, series
