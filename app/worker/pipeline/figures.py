"""분석 결과 그림: 기울기 그래프, 자세 측정값, 턴 정점 확대 장면, 폰 기울기 실험."""
from __future__ import annotations

import cv2
import matplotlib
import numpy as np

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from .analyze import _runs, frame_lines  # noqa: E402
from .kpts import BODY_EDGES, FOOT_EDGES, LINE_KO, I  # noqa: E402

GREY, INK, ACC, ROLL, BAD = '#b5b5b5', '#333333', '#2a6fdb', '#e07b00', '#d33a2c'
SIDE_KO = {'R': '오른쪽', 'L': '왼쪽'}
SIDE_C = {'L': '#e07b00', 'R': '#2a6fdb'}
PINK_BGR = (124, 70, 232)  # 기본자세 4선(그림·확인용 영상 공통)


def _f(v, unit='', fmt='{:g}'):
    return '–' if v is None else fmt.format(v) + unit


def _rollmed(x: np.ndarray, w: int) -> np.ndarray:
    """그림용 이동 중앙값(NaN 무시)."""
    out, h = np.full(len(x), np.nan), max(1, w // 2)
    for i in range(len(x)):
        seg = x[max(0, i - h): i + h + 1]
        seg = seg[np.isfinite(seg)]
        if len(seg) > h // 2:
            out[i] = np.median(seg)
    return out


def _font():
    have = {f.name for f in fm.fontManager.ttflist}
    for name in ('Apple SD Gothic Neo', 'AppleGothic', 'Noto Sans CJK KR', 'Noto Sans KR', 'NanumGothic',
                 'Malgun Gothic'):
        if name in have:
            plt.rcParams['font.family'] = name
            break
    plt.rcParams['axes.unicode_minus'] = False


def _clean(*axes):
    for ax in axes:
        for s in ('top', 'right'):
            ax.spines[s].set_visible(False)


def _gaps(axes, t, det, fps, text_ax=None, y=None):
    for a, b in _runs(~det):
        if b - a >= int(0.5 * fps):
            for ax in axes:
                ax.axvspan(t[a], t[min(b, len(t) - 1)], color='#efefef', zorder=0, lw=0)
            if text_ax is not None:
                text_ax.text((t[a] + t[min(b, len(t) - 1)]) / 2, y, '추적 실패', ha='center', va='top',
                             fontsize=8, color='#888')


def inclination(s: dict, res: dict, path):
    _font()
    t, fps = s['t'], float(res['meta']['fps'])
    rh, turns = res['rhythm'], res['turns']
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(10, 5.8), sharex=True, gridspec_kw={'height_ratios': [3, 1]})
    _gaps((ax, ax2), t, s['det'], fps, ax, 44)
    ax.plot(t, s['incl_img'] - s['psi'], color=GREY, lw=0.7, label='프레임별 값')
    if res['meta']['roll_corrected']:
        ax.plot(t, s['psi'], color=ROLL, lw=1.0, ls='--', label='폰 기울기(추정, 이미 뺌)')
    ax.plot(t, s['inc'], color=INK, lw=1.6, label='몸 기울기(평활화)')
    ax.axhline(0, color='#ccc', lw=0.8)
    ap = s['apex']
    ax.scatter(t[ap], s['inc'][ap], s=30, color=ACC, zorder=5, label='턴 정점')
    for p, row in zip(ap, turns):
        up = s['inc'][p] > 0
        ax.text(t[p], s['inc'][p] + (2.5 if up else -2.5), SIDE_KO[row['side']], ha='center',
                va='bottom' if up else 'top', fontsize=7.5, color=ACC)
    for x in s['trans']:
        ax.plot([x / fps] * 2, [-2.5, 2.5], color=INK, lw=1)
    for hz in rh['hesitations']:
        i = int(round(hz['t'] * fps))
        y = s['inc'][i]
        if hz['kind'] == 'stall':  # 기울기가 좁은 폭에 머문 구간을 굵은 선으로
            j = min(i + int(round(hz['stall_s'] * fps)), len(t) - 1)
            ax.plot(t[i:j + 1], s['inc'][i:j + 1], color=BAD, lw=4, alpha=0.55, zorder=6, solid_capstyle='butt')
            label, xm = f'멈춤 {hz["stall_s"]:.1f}초', (t[i] + t[j]) / 2
        else:
            ax.scatter([hz['t']], [y], marker='x', s=50, color=BAD, zorder=6)
            label, xm = f'되돌림 {hz["back_deg"]:.0f}°', hz['t']
        ax.text(xm, y + (5 if y >= 0 else -5), label, ha='center', va='bottom' if y >= 0 else 'top',
                fontsize=8, color=BAD)
    ax.set_ylim(-46, 46)
    ax.set_ylabel('몸 기울기 (°)\n+ 화면 오른쪽')
    title = (f'턴 정점 {len(ap)}개 · 정점 간격 평균 {rh["half_cycle_mean_s"]}초 (변동계수 {rh["half_cycle_cv"]})'
             f' · 전환 주춤 {len(rh["hesitations"])}회')
    ax.set_title(title, loc='left', fontsize=12)
    ax.legend(loc='lower right', fontsize=7.5, frameon=False, ncol=4)
    bh = s['body_h']
    ax2.plot(t, bh, color='#8a8a8a', lw=1)
    med = np.nanmedian(bh)
    ax2.axhline(med, color=ACC, lw=0.8, ls='--')
    ax2.text(t[0], med + 8, f'중앙값 {med:.0f}px (화면 높이 {res["meta"]["height"]}px)', fontsize=8, color=ACC)
    for j in res['tracking']['jumps_t']:  # 추적 상자가 튄 순간
        ax2.axvline(j, color=BAD, lw=0.8, ls=':')
    ax2.set_ylabel('스키어 키\n머리끝~발목(px)')
    ax2.set_xlabel('영상 시간 (초)')
    ax2.set_ylim(0, max(110, np.nanpercentile(bh, 99) * 1.2))
    _clean(ax, ax2)
    note = ('발목 중심→어깨 중심 선이 진짜 수직과 이루는 각' +
            (' (배경으로 추정한 폰 기울기를 뺌)' if res['meta']['roll_corrected'] else ' (폰 기울기 포함)') +
            '. 짧은 세로선 = 엣지 전환. 모델: RTMPose-m Halpe26 + YOLOX (Apache-2.0).')
    fig.text(0.01, 0.005, note, fontsize=7.5, color='#777')
    plt.tight_layout(rect=(0, 0.03, 1, 1))
    plt.savefig(path, dpi=150)
    plt.close(fig)


def form(s: dict, res: dict, path):
    """자세 측정값 3개(KSIA 종목설명): 기본자세 4선 평행, 상체·다리 기울기, 스탠스. 점 = 턴별 조종단계 중앙값."""
    _font()
    t, fps, turns, fm_ = s['t'], float(res['meta']['fps']), res['turns'], res['form']
    fig, axes = plt.subplots(3, 1, figsize=(10, 7.8), sharex=True, gridspec_kw={'height_ratios': [1.15, 1.4, 1]})
    ax1, ax2, ax3 = axes
    _gaps(axes, t, s['det'], fps)
    w = max(3, int(0.5 * fps))

    def dots(ax, key):
        for r in turns:
            if r[key] is not None and r['end_t'] is not None:
                ax.scatter([(r['apex_t'] + r['end_t']) / 2], [r[key]], s=26, color=SIDE_C[r['side']], zorder=5)

    par = _rollmed(s['par_dev'], w)
    ax1.plot(t, par, color=GREY, lw=0.9)
    dots(ax1, 'parallel_dev_deg')
    lines = fm_['parallel_lines_deg']
    lt = ' · '.join(f'{LINE_KO[k]} {lines[k]:+.1f}°' for k in ('shoulder', 'hip', 'knee') if lines[k] is not None)
    d1 = '{:.1f}'
    ax1.set_title(f'기본자세 4선 평행 오차 {_f(fm_["parallel_dev_deg"], "°", d1)} '
                  f'(왼쪽 턴 {_f(fm_["parallel_dev_L"], "°", d1)} / 오른쪽 턴 {_f(fm_["parallel_dev_R"], "°", d1)})'
                  + (f'   발목선 대비 {lt} (+ = 턴 안쪽 끝이 낮음)' if lt else ''), loc='left', fontsize=10.5)
    top = np.nanpercentile(par, 99) if np.isfinite(par).any() else 10
    ax1.set_ylim(0, max(20, top * 1.15))
    ax1.set_ylabel('평행 오차 (°)\n0 = 네 선이 나란함')
    ax1.legend(handles=[Line2D([], [], marker='o', ls='', color=SIDE_C[k], label=f'{SIDE_KO[k]} 턴') for k in 'LR'],
               loc='upper right', fontsize=8, frameon=False, ncol=2)

    ax2.plot(t, s['leg'], color=INK, lw=1.4, label='다리선(발목→골반)')
    ax2.plot(t, s['torso'], color=ACC, lw=1.4, label='상체선(골반→어깨)')
    ax2.axhline(0, color='#ccc', lw=0.8)
    ax2.set_ylim(-46, 46)
    ax2.set_ylabel('기울기 (°)\n+ 화면 오른쪽')
    ax2.set_title(f'상체/다리 기울기 폭 {_f(fm_["torso_ratio"])} (왼쪽 턴 {_f(fm_["torso_ratio_L"])} / '
                  f'오른쪽 턴 {_f(fm_["torso_ratio_R"])})   0 = 상체 고정, 1 = 상체가 다리와 같이 기욺',
                  loc='left', fontsize=10.5)
    ax2.legend(loc='lower right', fontsize=8, frameon=False, ncol=2)

    st = _rollmed(s['stance'], w)
    ax3.plot(t, st, color=GREY, lw=0.9)
    dots(ax3, 'stance_ratio')
    ax3.set_title(f'스탠스(발목 폭 ÷ 골반 관절 폭) {_f(fm_["stance_ratio"])} '
                  f'(왼쪽 턴 {_f(fm_["stance_L"])} / 오른쪽 턴 {_f(fm_["stance_R"])})', loc='left', fontsize=10.5)
    top = np.nanpercentile(st, 99) if np.isfinite(st).any() else 2
    ax3.set_ylim(0, max(3, top * 1.15))
    ax3.set_ylabel('스탠스')
    ax3.set_xlabel('영상 시간 (초)')
    _clean(*axes)
    fig.text(0.01, 0.005, '점 = 턴별 조종단계(턴 정점 → 다음 전환) 중앙값, 색 = 턴 방향. 회색 = 프레임별 값(0.5초 이동 중앙값). '
             '좋고 나쁨의 기준값은 아직 없다(강사 판정으로 맞춘다). 항목 근거: KSIA 2025 종목설명.', fontsize=7.5, color='#777')
    plt.tight_layout(rect=(0, 0.03, 1, 1))
    plt.savefig(path, dpi=150)
    plt.close(fig)


def _read_frames(video, want: set[int]) -> dict:
    cap, out, i = cv2.VideoCapture(str(video)), {}, 0
    last = max(want) if want else -1
    while i <= last:
        ok, f = cap.read()
        if not ok:
            break
        if i in want:
            out[i] = f
        i += 1
    cap.release()
    return out


def _draw(f, k, score_thr=0.2):
    def pt(j):
        return (int(round(k[j, 0])), int(round(k[j, 1])))
    for edges, col in ((BODY_EDGES, (255, 220, 0)), (FOOT_EDGES, (0, 200, 255))):
        for a, b in edges:
            if np.isfinite(k[[a, b], :2]).all() and min(k[a, 2], k[b, 2]) >= score_thr:
                cv2.line(f, pt(a), pt(b), col, 1, cv2.LINE_AA)
    for _, p0, p1 in frame_lines(k, score_thr):  # 기본자세 4선
        cv2.line(f, tuple(p0.astype(int)), tuple(p1.astype(int)), PINK_BGR, 1, cv2.LINE_AA)
    sh = (k[I['l_shoulder'], :2] + k[I['r_shoulder'], :2]) / 2
    an = (k[I['l_ankle'], :2] + k[I['r_ankle'], :2]) / 2
    if np.isfinite([*sh, *an]).all():
        cv2.line(f, tuple(an.astype(int)), tuple(sh.astype(int)), (255, 255, 255), 1, cv2.LINE_AA)
    return f


def _crop(f, box, size=360):
    x0, y0, x1, y1 = box
    s = int(max(2.6 * (y1 - y0), 120))
    s = min(s, f.shape[0], f.shape[1])
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    X0 = int(np.clip(cx - s / 2, 0, f.shape[1] - s))
    Y0 = int(np.clip(cy - s / 2, 0, f.shape[0] - s))
    return cv2.resize(f[Y0:Y0 + s, X0:X0 + s], (size, size), interpolation=cv2.INTER_CUBIC)


def tiles(video, pose: dict, s: dict, res: dict, path):
    """가장 크게 기운 오른쪽·왼쪽 턴 정점과 첫 전환 주춤 장면을 확대한다."""
    _font()
    fps, turns, ap = float(res['meta']['fps']), res['turns'], s['apex']
    picks = []
    for sd in ('R', 'L'):
        cand = [(abs(s['inc'][p]), p, row) for p, row in zip(ap, turns) if row['side'] == sd]
        if cand:
            _, p, row = max(cand, key=lambda x: x[0])
            picks.append((p, f'{p / fps:.1f}초 {SIDE_KO[sd]} 턴 정점 · 기울기 {s["inc"][p]:+.0f}°'))
    for hz in res['rhythm']['hesitations'][:1]:
        if hz['kind'] == 'stall':
            p = int(round((hz['t'] + hz['stall_s'] / 2) * fps))
            picks.append((p, f'{p / fps:.1f}초 전환 멈춤 · {hz["stall_s"]:.1f}초 동안 기울기 {s["inc"][p]:+.0f}° 근처'))
        else:
            p = int(round(hz['t'] * fps))
            picks.append((p, f'{hz["t"]:.1f}초 전환 되돌림 · {hz["back_deg"]:.0f}°'))
    picks.sort()
    if 'par_dev' in s:  # 그 프레임의 기본자세 4선 평행 오차
        picks = [(p, lab + (f' · 평행 오차 {s["par_dev"][p]:.0f}°' if np.isfinite(s['par_dev'][p]) else ''))
                 for p, lab in picks]
    frames = _read_frames(video, {p for p, _ in picks})
    fig, axes = plt.subplots(1, len(picks), figsize=(3.6 * len(picks), 4.0))
    axes = np.atleast_1d(axes)
    for ax, (p, label) in zip(axes, picks):
        img = _crop(_draw(frames[p].copy(), pose['K'][p]), pose['BOX'][p])
        ax.imshow(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        ax.set_title(label, fontsize=10, loc='left')
        ax.axis('off')
    fig.text(0.01, 0.01, '하늘색 = 몸 관절, 주황 = 발 6점(Halpe26), 흰 선 = 발목→어깨(몸 기울기), 분홍 = 어깨·골반·무릎·발목선'
             '(기본자세 4선). 영상에 원래 입혀져 있던 초록·빨강 스켈레톤은 다른 도구의 것.', fontsize=7.5, color='#777')
    plt.tight_layout(rect=(0, 0.04, 1, 1))
    plt.savefig(path, dpi=150)
    plt.close(fig)


def roll(s: dict, roll: dict, res: dict, path):
    """폰 기울기 실험 그림: 추정값과 보정 전후 몸 기울기."""
    _font()
    t, fps = s['t'], float(res['meta']['fps'])
    n = len(t)
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(10, 6.2), sharex=True, gridspec_kw={'height_ratios': [1.2, 2]})
    vp, w = roll['vp'][:n], roll['vp_w'][:n]
    ok = np.isfinite(vp)
    if ok.any():
        al = np.clip(w[ok] / np.percentile(w[ok], 90), 0.08, 1)
        ax.scatter(t[ok], vp[ok], s=5, color=ROLL, alpha=al, lw=0, label='수직 구조물 소실점(절대값, 프레임별)')
    ax.plot(t, roll['rel'][:n] + np.median(roll['offset'][:n]), color='#777', lw=0.8,
            label='배경 회전 누적(상대값)')
    ax.plot(t, s['psi'], color=ROLL, lw=2, label='합친 추정값 psi')
    ax.axhline(0, color='#ccc', lw=0.8)
    lo, hi = np.nanpercentile(np.r_[s['psi'], vp[ok]] if ok.any() else s['psi'], [1, 99])
    ax.set_ylim(min(lo, -5) - 2, max(hi, 5) + 2)
    ax.set_ylabel('폰 기울기 (°)\n+ 수직선 위쪽이 오른쪽')
    rng = np.percentile(s['psi'], 95) - np.percentile(s['psi'], 5)
    ax.set_title(f'폰 기울기 추정: 5~95% 변화 폭 {rng:.1f}°', loc='left', fontsize=12)
    ax.legend(loc='upper left', fontsize=7.5, frameon=False, ncol=3)
    _gaps((ax2,), t, s['det'], fps)
    ax2.plot(t, s['inc_img_s'], color=GREY, lw=1.4, label='보정 전(화면 기준)')
    ax2.plot(t, s['inc'], color=INK, lw=1.4, label='보정 후(폰 기울기 뺌)')
    ax2.axhline(0, color='#ccc', lw=0.8)
    ax2.set_ylim(-46, 46)
    ax2.set_ylabel('몸 기울기 (°)')
    ax2.set_xlabel('영상 시간 (초)')
    ax2.legend(loc='lower right', fontsize=8, frameon=False, ncol=2)
    _clean(ax, ax2)
    plt.tight_layout()
    plt.savefig(path, dpi=150)
    plt.close(fig)


def roll_check(video, s: dict, roll: dict, path, k: int = 3):
    """폰이 가장 많이 기운 프레임을 psi만큼 되돌려 세워 본다. 나무·기둥이 수직이 되면 추정이 맞은 것."""
    _font()
    psi, vp = s['psi'], roll['vp'][:len(s['psi'])]
    order = [i for i in np.argsort(-np.abs(psi)) if np.isfinite(vp[i])]
    picks = []
    for i in order:  # 서로 1초 이상 떨어진 프레임
        if all(abs(i - j) > 24 for j in picks):
            picks.append(int(i))
        if len(picks) == k:
            break
    picks.sort()
    frames = _read_frames(video, set(picks))
    fig, axes = plt.subplots(2, len(picks), figsize=(2.6 * len(picks), 8.4))
    axes = np.array(axes).reshape(2, -1)
    for c, i in enumerate(picks):
        f = frames[i]
        Hh, Ww = f.shape[:2]
        M = cv2.getRotationMatrix2D((Ww / 2, Hh / 2), float(psi[i]), 1.0)  # +각 = 반시계 → 오른쪽으로 기운 수직선을 세움
        g = cv2.warpAffine(f, M, (Ww, Hh), borderValue=(255, 255, 255))
        for r, (img, lab) in enumerate(((f, f'{s["t"][i]:.1f}초 원본'), (g, f'psi {psi[i]:+.1f}° 되돌림'))):
            ax = axes[r, c]
            ax.imshow(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
            for x in np.linspace(0.15, 0.85, 4) * Ww:
                ax.axvline(x, color='#00b4ff', lw=0.6, alpha=0.8)
            ax.set_title(lab, fontsize=9, loc='left')
            ax.axis('off')
    fig.text(0.01, 0.005, '파란 세로선은 화면 기준 수직. 아래 줄에서 기둥·건물 모서리가 파란 선과 나란하면 추정이 맞은 것.',
             fontsize=7.5, color='#777')
    plt.tight_layout(rect=(0, 0.02, 1, 1))
    plt.savefig(path, dpi=130)
    plt.close(fig)
