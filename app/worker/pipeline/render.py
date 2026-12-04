"""분석 결과를 영상 위에 그려 눈으로 확인하는 영상을 만든다 → overlay.mp4

프레임마다 그리는 것
- 스키어: 추적 상자, 관절(하늘색 = 몸, 주황 = 발), 흰 선 = 발목→어깨(몸 기울기), 분홍 = 기본자세 4선(어깨·골반·무릎·발목)
- 왼쪽 위: 시각, 지금 턴 번호·방향, 몸 기울기·외향, 폰 기울기, 이번 턴 자세 측정값, 추적 놓침·튐, 전환 주춤
- 아래: 영상 전체의 몸 기울기 곡선과 지금 위치(세로선), 턴 정점, 주춤 구간
run.py가 만든 pose.npz·series.npz·analysis.json을 읽는다. 인코딩은 ffmpeg(libx264).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .analyze import frame_lines
from .kpts import BODY_EDGES, FOOT_EDGES, I

FONT_PATHS = ['/System/Library/Fonts/AppleSDGothicNeo.ttc', '/System/Library/Fonts/Supplemental/AppleGothic.ttf',
              '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/truetype/nanum/NanumGothic.ttf',
              'C:/Windows/Fonts/malgun.ttf']
SIDE_KO = {'R': '오른쪽', 'L': '왼쪽'}
CYAN, ORANGE, WHITE, RED, GREY = (255, 220, 0), (0, 165, 255), (255, 255, 255), (60, 60, 230), (170, 170, 170)
PINK = (124, 70, 232)  # 기본자세 4선(figures.PINK_BGR와 같은 색)


def _form_text(turn) -> str:
    """이번 턴 자세 측정값 한 줄. 조종단계가 끝나지 않은 턴(마지막 턴 등)은 값이 없다."""
    if not turn or turn.get('parallel_dev_deg') is None and turn.get('torso_ratio') is None:
        return '이번 턴 자세: 아직 없음'
    f = lambda v, fmt: '–' if v is None else fmt.format(v)  # noqa: E731
    return (f'이번 턴 자세: 4선 평행 오차 {f(turn["parallel_dev_deg"], "{:.0f}°")} · '
            f'상체/다리 {f(turn["torso_ratio"], "{:.2f}")} · 스탠스 {f(turn["stance_ratio"], "{:.1f}")}')


def _font(size: int):
    for p in FONT_PATHS:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _turn_of(turns: list[dict], t: float):
    """시각 t가 속한 턴(앞뒤 전환 사이). 앞이나 뒤 전환이 없는 턴은 정점 ±1.5초로 본다."""
    for r in turns:
        a = r['start_t'] if r['start_t'] is not None else r['apex_t'] - 1.5
        b = r['end_t'] if r['end_t'] is not None else r['apex_t'] + 1.5
        if a <= t < b:
            return r
    return None


def _spans(res: dict) -> list[tuple[float, float, str]]:
    out = []
    for h in res['rhythm']['hesitations']:
        if h['kind'] == 'stall':
            out.append((h['t'], h['t'] + h['stall_s'], f'전환 멈춤 {h["stall_s"]:.1f}초'))
        else:
            out.append((h['t'] - 0.2, h['t'] + 0.5, f'전환 되돌림 {h["back_deg"]:.0f}°'))
    return out


def _strip(s: dict, res: dict, w: int, h: int, fs: int) -> tuple[np.ndarray, callable]:
    """아래쪽 기울기 곡선 판(배경). 시각 → x 좌표 함수도 돌려준다."""
    t, inc, psi = s['t'], s['inc'], s['psi']
    pad_l, pad_r, pad_t, pad_b = int(0.07 * w), int(0.03 * w), int(0.22 * h), int(0.12 * h)
    X = lambda tt: pad_l + (tt - t[0]) / max(t[-1] - t[0], 1e-6) * (w - pad_l - pad_r)  # noqa: E731
    Y = lambda v: pad_t + (40 - v) / 80 * (h - pad_t - pad_b)  # noqa: E731
    img = np.full((h, w, 3), 24, np.uint8)
    for t0, t1, _ in _spans(res):
        cv2.rectangle(img, (int(X(t0)), pad_t), (int(X(t1)), h - pad_b), (40, 40, 110), -1)
    for v in (-30, 0, 30):
        cv2.line(img, (pad_l, int(Y(v))), (w - pad_r, int(Y(v))), (70, 70, 70) if v else (110, 110, 110), 1)
    if res['meta']['roll_corrected']:
        pts = np.array([[X(a), Y(b)] for a, b in zip(t, psi)], np.int32)
        cv2.polylines(img, [pts], False, (0, 140, 230), 1, cv2.LINE_AA)
    ok = np.isfinite(inc)
    i = 0
    while i < len(t):  # 이어진 구간마다 따로 그린다
        if ok[i]:
            j = i
            while j < len(t) and ok[j]:
                j += 1
            pts = np.array([[X(a), Y(b)] for a, b in zip(t[i:j], inc[i:j])], np.int32)
            cv2.polylines(img, [pts], False, (235, 235, 235), 2, cv2.LINE_AA)
            i = j
        else:
            i += 1
    for p in s['apex']:
        cv2.circle(img, (int(X(t[p])), int(Y(inc[p]))), 4, CYAN, -1, cv2.LINE_AA)
    pil = Image.fromarray(img)
    d = ImageDraw.Draw(pil)
    f = _font(fs)
    d.text((pad_l, 4), '몸 기울기(흰 선)  ·  폰 기울기(주황)  ·  턴 정점(하늘색)  ·  전환 주춤(빨간 칸)', font=f, fill=(200, 200, 200))
    d.text((6, Y(30) - fs // 2), '+30°', font=f, fill=(150, 150, 150))
    d.text((6, Y(-30) - fs // 2), '-30°', font=f, fill=(150, 150, 150))
    for sec in range(0, int(t[-1]) + 1, 10):
        d.text((X(sec) - fs // 2, h - pad_b + 4), f'{sec}초', font=f, fill=(150, 150, 150))
    return np.array(pil), X


def render(video: str, out_dir, out_path=None, min_short: int = 720, log=None) -> Path:
    log = log or (lambda m: print(m, flush=True))
    if shutil.which('ffmpeg') is None:
        raise RuntimeError('ffmpeg가 필요하다 (brew install ffmpeg)')
    out_dir = Path(out_dir)
    out_path = Path(out_path) if out_path else out_dir / 'overlay.mp4'
    pose = np.load(out_dir / 'pose.npz')
    s = dict(np.load(out_dir / 'series.npz'))
    res = json.loads((out_dir / 'analysis.json').read_text())
    K, B = pose['K'], pose['BOX']
    fps, W, H = float(pose['fps']), int(pose['W']), int(pose['H'])
    sc = max(1.0, min_short / min(W, H))  # 작은 영상(카톡 406×720 등)만 짧은 변 720px로 키운다
    OW, OH = int(round(W * sc / 2) * 2), int(round(H * sc / 2) * 2)  # yuv420p는 짝수 크기
    strip_h = int(0.13 * OH)
    fs_big, fs = int(0.024 * OH), int(0.019 * OH)
    font_big, font = _font(fs_big), _font(fs)
    strip, SX = _strip(s, res, OW, strip_h, int(0.014 * OH))
    spans, turns, jumps = _spans(res), res['turns'], res['tracking']['jumps_t']
    side_sign = 1 if res['meta']['view'] == 'behind' else -1

    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{OW}x{OH}',
           '-r', f'{fps:g}', '-i', '-', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', '-preset', 'veryfast',
           '-movflags', '+faststart', str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    cap = cv2.VideoCapture(str(video))
    n = len(K)
    for i in range(n):
        ok, f = cap.read()
        if not ok:
            break
        t = i / fps
        f = cv2.resize(f, (OW, OH), interpolation=cv2.INTER_CUBIC if sc > 1 else cv2.INTER_AREA)
        det = bool(np.isfinite(B[i, 0]))
        if det:  # 스키어: 상자, 관절, 몸 기울기 선
            k = K[i].copy()
            k[:, :2] *= sc
            x0, y0, x1, y1 = (B[i] * sc).astype(int)
            cv2.rectangle(f, (x0, y0), (x1, y1), GREY, 1, cv2.LINE_AA)
            lw = max(2, int(round(OH / 500)))
            for edges, col in ((BODY_EDGES, CYAN), (FOOT_EDGES, ORANGE)):
                for a, b in edges:
                    if min(k[a, 2], k[b, 2]) >= 0.2:
                        cv2.line(f, tuple(k[a, :2].astype(int)), tuple(k[b, :2].astype(int)), col, lw, cv2.LINE_AA)
            for j in range(len(k)):
                if k[j, 2] >= 0.2:
                    cv2.circle(f, tuple(k[j, :2].astype(int)), lw + 1, ORANGE if j >= 20 else CYAN, -1, cv2.LINE_AA)
            for _, p0, p1 in frame_lines(k, 0.2):  # 기본자세 4선
                cv2.line(f, tuple(p0.astype(int)), tuple(p1.astype(int)), PINK, lw, cv2.LINE_AA)
            sh = (k[I['l_shoulder'], :2] + k[I['r_shoulder'], :2]) / 2
            an = (k[I['l_ankle'], :2] + k[I['r_ankle'], :2]) / 2
            cv2.line(f, tuple(an.astype(int)), tuple(sh.astype(int)), WHITE, lw, cv2.LINE_AA)
        # 왼쪽 위 정보판 배경
        box_w, box_h = int(0.92 * OW), int(5.6 * fs_big)
        ov = f.copy()
        cv2.rectangle(ov, (0, 0), (box_w, box_h), (0, 0, 0), -1)
        f = cv2.addWeighted(ov, 0.55, f, 0.45, 0)
        # 아래 곡선 판 + 지금 위치
        sb = strip.copy()
        cx = int(SX(t))
        cv2.line(sb, (cx, 0), (cx, strip_h), (0, 220, 255), 2)
        f[OH - strip_h:] = sb
        # 글자(한글은 PIL로)
        pil = Image.fromarray(cv2.cvtColor(f, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(pil)
        x, y = int(0.03 * OW), int(0.4 * fs_big)
        turn = _turn_of(turns, t)
        head = f'{t:5.1f}초'
        if turn:
            head += f'  ·  턴 {turn["idx"]} ({SIDE_KO[turn["side"]]})'
        d.text((x, y), head, font=font_big, fill=(255, 255, 255))
        y += int(1.35 * fs_big)
        inc, psi, ang = s['inc'][i], s['psi'][i], s['angu'][i]
        if det and np.isfinite(inc):
            side = '오른쪽' if inc * side_sign > 0 else '왼쪽'
            ang_txt = f'   외향 {np.sign(inc) * ang:+.0f}°' if np.isfinite(ang) else ''
            d.text((x, y), f'몸 기울기 {abs(inc):.0f}° {side}{ang_txt}', font=font, fill=(255, 255, 255))
        else:
            d.text((x, y), '추적 놓침', font=font, fill=(255, 120, 120))
        y += int(1.25 * fs)
        if res['meta']['roll_corrected']:
            d.text((x, y), f'폰 기울기 {psi:+.0f}° (보정함)', font=font, fill=(255, 190, 120))
        y += int(1.25 * fs)
        d.text((x, y), _form_text(turn), font=font, fill=(255, 170, 205))
        y += int(1.25 * fs)
        tags = [lab for t0, t1, lab in spans if t0 <= t <= t1]
        if any(abs(t - j) < 0.5 for j in jumps):
            tags.append('추적 튐')
        if tags:
            d.text((x, y), '  '.join(tags), font=font, fill=(255, 110, 110))
        proc.stdin.write(cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR).tobytes())
        if (i + 1) % 240 == 0:
            log(f'  {i + 1}/{n} 프레임')
    cap.release()
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError('ffmpeg 인코딩 실패')
    return out_path
