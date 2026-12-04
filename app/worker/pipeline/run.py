"""영상 → out/<영상이름>/ 에 포즈·폰 기울기·분석 JSON·그림(inclination·form·tiles·roll)을 만든다. 영상 여러 개를 한 번에 넣어도 된다.

    .venv/bin/python -m pipeline.run 영상.mp4                # 뒤에서 따라가며 찍은 영상
    .venv/bin/python -m pipeline.run 영상.mp4 --view front   # 코스 아래에서 정면으로 찍은 영상
    .venv/bin/python -m pipeline.run 영상폴더/*.mp4           # 여러 개 → 마지막에 요약 표
    .venv/bin/python -m pipeline.run 영상.mp4 --render       # 관절·기울기·턴을 그린 확인용 영상(overlay.mp4)도
    .venv/bin/python -m pipeline.run 영상.mp4 --force        # 포즈·폰 기울기를 다시 계산

pose.npz·roll.npz가 이미 있으면 다시 계산하지 않고 분석·그림만 새로 만든다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from . import analyze as A
from . import camroll as C
from . import figures as F
from . import render as R
from . import track as T


def run_one(video: str, a) -> dict:
    out = Path(a.out) / Path(video).stem
    out.mkdir(parents=True, exist_ok=True)
    pose_p, roll_p = out / 'pose.npz', out / 'roll.npz'
    if not Path(video).is_file():
        raise FileNotFoundError(f'영상 파일이 없다: {Path(video).resolve()}')
    redo = a.force or not pose_p.exists() or len(np.load(pose_p)['K']) == 0  # 빈 결과(영상을 못 읽은 실행)는 다시 계산
    if redo:
        print('1/4 스키어 추적·포즈 추정', flush=True)
        np.savez(pose_p, **T.track(video, 'CPUExecutionProvider' if a.cpu else 'CoreMLExecutionProvider'))
    pose = dict(np.load(pose_p))
    roll = None
    if not a.no_roll:
        if redo or not roll_p.exists():
            print('2/4 폰 기울기 추정', flush=True)
            np.savez(roll_p, **C.estimate(video, pose['BOX']))
        roll = dict(np.load(roll_p))
    print('3/4 분석', flush=True)
    res, s = A.analyze(pose, roll, view=a.view, video=video)
    (out / 'analysis.json').write_text(json.dumps(res, ensure_ascii=False, indent=2))
    np.savez(out / 'series.npz', **s)
    print('4/4 그림', flush=True)
    F.inclination(s, res, out / 'inclination.png')
    F.form(s, res, out / 'form.png')
    F.tiles(video, pose, s, res, out / 'tiles.png')
    if roll is not None:
        F.roll(s, roll, res, out / 'roll.png')
        F.roll_check(video, s, roll, out / 'roll_check.png')
    if a.render:
        print('+ 확인용 영상 overlay.mp4', flush=True)
        R.render(video, out)

    tr, rh, q = res['tracking'], res['rhythm'], res['quality']
    print(f'\n결과: {out}/')
    print(f'  추적 {tr["detected_ratio"]:.0%}, 관절 신뢰 {tr["pose_ok_ratio"]:.0%}, 스키어 키 {tr["skier_height_px_median"]:.0f}px, '
          f'기울기 떨림 {tr["incl_jitter_deg"]}°, 추적 실패 구간 {tr["gaps"]}')
    print(f'  턴 정점 {len(res["turns"])}개 (완전한 턴 {sum(r["complete"] for r in res["turns"])}개), '
          f'정점 간격 {rh["half_cycle_mean_s"]}초 ±{rh["half_cycle_sd_s"]} (CV {rh["half_cycle_cv"]})')
    print(f'  최대 기울기 평균 왼쪽 {rh["peak_incl_L"]}° / 오른쪽 {rh["peak_incl_R"]}°, '
          f'외향 왼쪽 {rh["angulation_L"]}° / 오른쪽 {rh["angulation_R"]}°')
    fm = res['form']
    print(f'  자세(조종단계 중앙값): 4선 평행 오차 {fm["parallel_dev_deg"]}° (왼쪽 {fm["parallel_dev_L"]} / '
          f'오른쪽 {fm["parallel_dev_R"]}), 상체/다리 기울기 폭 {fm["torso_ratio"]}, 스탠스 {fm["stance_ratio"]}')
    print('  전환 주춤: ' + (', '.join(
        f'{h["t"]}초 ' + (f'멈춤 {h["stall_s"]}초' if h['kind'] == 'stall' else f'되돌림 {h["back_deg"]}°')
        for h in rh['hesitations']) or '없음'))
    print(f'  촬영 품질: {q["verdict"]} — ' + ', '.join(f'{c["msg"]}({c["level"]})' for c in q['checks']), flush=True)
    return res


def main():
    ap = argparse.ArgumentParser(description='스키 영상 분석(RTMPose)')
    ap.add_argument('videos', nargs='+')
    ap.add_argument('--view', choices=['behind', 'front'], default='behind',
                    help='behind = 뒤에서 따라가며, front = 코스 아래에서 정면')
    ap.add_argument('--out', default='out')
    ap.add_argument('--force', action='store_true', help='포즈·폰 기울기를 다시 계산')
    ap.add_argument('--no-roll', action='store_true', help='폰 기울기 보정 없이 분석')
    ap.add_argument('--cpu', action='store_true', help='포즈 추정도 CPU로(CoreML 미사용, 운영과 같은 FP32)')
    ap.add_argument('--render', action='store_true', help='관절·기울기·턴을 영상 위에 그린 확인용 overlay.mp4도 만든다')
    a = ap.parse_args()

    rows = []
    for v in a.videos:
        print(f'\n=== {v}', flush=True)
        try:
            r = run_one(v, a)
            rows.append((Path(v).name, r))
        except Exception as e:  # 한 영상이 실패해도 나머지는 돌린다
            print(f'  실패: {e!r}', flush=True)
            rows.append((Path(v).name, None))
    if len(rows) > 1:
        print('\n영상 | 품질 | 추적 | 키(px) | 완전한 턴 | 정점 간격(초) | CV | 주춤 | 4선 평행(°) | 상체/다리 | 스탠스')
        for name, r in rows:
            if r is None:
                print(f'{name} | 실패')
                continue
            tr, rh, fm = r['tracking'], r['rhythm'], r['form']
            print(f'{name} | {r["quality"]["verdict"]} | {tr["detected_ratio"]:.0%} | {tr["skier_height_px_median"]:.0f} | '
                  f'{sum(t["complete"] for t in r["turns"])} | {rh["half_cycle_mean_s"]} | {rh["half_cycle_cv"]} | '
                  f'{len(rh["hesitations"])} | {fm["parallel_dev_deg"]} | {fm["torso_ratio"]} | {fm["stance_ratio"]}')


if __name__ == '__main__':
    main()
