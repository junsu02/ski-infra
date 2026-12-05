"""참고 점수와 장면별 감점: analysis.json → score.json

레벨2 검정 종목설명은 턴을 평가 영역 세 가지로 본다: 조화(Timing and Coordination), 조종 및 선회(Steering),
움직임(Movement). 파이프라인이 재는 값을 이 세 영역에 이어 100점에서 깎고, 어느 장면에서 왜 깎았는지를 시각과 함께
남긴다. 화면은 이 시각으로 결과 영상의 그 장면을 연다.

- 기준값은 모두 임시다. 원본 analyze.py에도 "파트너 강사와 기준표를 맞춘 뒤 고친다, 자세 값은 좋고 나쁨의 기준이
  아직 없다"고 적혀 있다. 기준표가 나오면 아래 상수만 고치고 VERSION을 올린다. 화면의 '점수 기준' 표도 이 상수로
  만들어서 따로 고칠 곳이 없다.
- 검정 점수가 아니다. 검정 문서에는 숫자 배점표가 없고, 영역별 배점(조화 40, 조종·선회 30, 움직임·자세 30)도 임시다.
  조화가 큰 것은 이 서비스가 가장 믿을 만하게 재는 값(턴 리듬, 전환 주춤)이 거기에 있어서다.
- 같은 장면(전환 하나, 턴 하나)에서는 영역마다 가장 큰 감점 하나만 센다. 원인 하나를 여러 번 깎지 않으려는 것이다.
  예: 전환에서 0.9초 멈추면 그 구간의 정점 간격도 길어지지만 '멈춤'으로 한 번만 깎는다.
- 재지 못한 값(관절을 못 믿는 구간 등)은 깎지 않는다. 그래서 영역마다 몇 장면을 봤는지(checked)를 함께 낸다.
- 종목은 정점 간격으로 나눈다. 숏턴에만 있는 기준(상체 고정)은 숏턴일 때만 본다.

외부 라이브러리를 쓰지 않는다. 테스트를 아무 Python으로나 돌릴 수 있게 하려는 것이다(app/worker/tests).
"""
from __future__ import annotations

from statistics import median

VERSION = 'rules-1'
SHORT_TURN_S = 1.5        # 정점 간격 평균이 이보다 짧으면 숏턴, 아니면 롱턴으로 본다
MAX_HALF_CYCLE_S = 4.0    # 정점 간격이 이보다 길면 리듬에서 뺀다(턴을 놓친 구간. analyze.py와 같다)

CATEGORIES = {  # 키: (이름, 배점)
    'timing': ('조화(리듬)', 40),
    'steering': ('조종·선회', 30),
    'movement': ('움직임·자세', 30),
}

# 단계 [(기준, 감점), ...]: 값이 넘은 가장 큰 기준의 감점을 쓴다
STALL = [(0.5, 4), (0.8, 6)]       # 전환 중간에 몸 기울기가 멈춘 시간(초). analyze.py가 0.5초부터 센다
BACK = [(4.0, 4), (8.0, 6)]        # 전환 중간에 몸이 반대로 되돌아간 각(°). analyze.py가 4°부터 센다
RHYTHM = [(0.30, 3)]               # 정점 간격이 보통(중앙값)에서 벗어난 비율
LR_RHYTHM = [(0.25, 4)]            # 왼쪽·오른쪽 턴 길이 평균의 차이 ÷ 둘의 평균
LR_INCL = [(6.0, 4), (10.0, 8)]    # 왼쪽·오른쪽 정점 기울기 평균의 차이(°)
LOW_INCL = {'long': 15.0, 'short': 12.0}  # 정점 기울기가 이보다 작으면 LOW_INCL_PTS
LOW_INCL_PTS = 3
LINES = [(10.0, 3), (15.0, 5)]     # 4선 평행 오차(°): 어깨·골반·무릎선 중 발목선과 가장 어긋난 선
LEAN_IN = [(5.0, 2), (10.0, 4)]    # 정점에서 상체가 다리보다 더 안쪽으로 기운 각(°) = 외향이 음수인 크기
TORSO = [(0.6, 2), (1.0, 4)]       # 숏턴: 조종단계의 상체 기울기 폭 ÷ 다리 기울기 폭

# 검정 종목설명(레벨2)의 평가 내용을 줄여 쓴 것. 괄호는 나온 곳. '본다'로 끝나는 문장은 이 서비스의 해석이다
BASIS = {
    'hesitation': '턴을 하는 동안 하체가 끊임없이 움직이고, 턴 전체가 리드미컬하게 이어져야 한다(롱턴 움직임·조화, 숏턴 조화)',
    'rhythm': '턴 전체가 리드미컬하게, 연속성 있게 이어져야 한다(롱턴·숏턴 조화)',
    'lr_rhythm': '양쪽 같은 리듬의 턴을 한다(숏턴 조화)',
    'lr_incl': '양쪽 턴 크기가 같아야 한다(숏턴 조종 및 선회, 종합활강). 턴 크기 대신 정점의 몸 기울기로 본다',
    'low_incl': '신체를 턴 안쪽으로 기울여 턴한다(롱턴 진행단계·움직임). 숏턴도 좌우 움직임의 비중이 크다(숏턴 움직임)',
    'lines': '안쪽 스키도 바깥 스키와 같은 에지 각을 만들고 정강이를 평행하게 정렬한다(조종단계)',
    'lean_in': '조종단계에서는 바깥쪽 스키에 체중을 더 싣는다(조종단계). 상체가 다리보다 안쪽으로 기울면 체중이 안쪽 스키로 간다고 본다',
    'torso': '상체는 아래로 고정하고 다리만 좌우로 움직인다(숏턴 움직임, 바인슈필)',
}

LINE_KO = {'shoulder': '어깨선', 'hip': '골반선', 'knee': '무릎선'}
SIDE_KO = {'L': '왼쪽', 'R': '오른쪽'}


def _step(value, steps) -> int:
    pts = 0
    if value is None:
        return pts
    for thr, p in steps:
        if value >= thr:
            pts = p
    return pts


def _steps_text(steps, unit: str, scale: float = 1) -> str:
    return ', '.join(f'{thr * scale:g}{unit} 이상 −{p}' for thr, p in steps)


def _r(v, nd=2):
    return None if v is None else round(float(v), nd)


def rules_table() -> list[dict]:
    """화면의 '점수 기준' 표. 위 상수로 만든다. category는 CATEGORIES의 키다."""
    return [
        dict(category='timing', name='전환에서 멈춤', where='전환마다',
             rule=f'몸 기울기가 멈춘 시간 {_steps_text(STALL, "초")}', basis=BASIS['hesitation']),
        dict(category='timing', name='전환에서 되돌림', where='전환마다',
             rule=f'몸이 반대로 되돌아간 각 {_steps_text(BACK, "°")}', basis=BASIS['hesitation']),
        dict(category='timing', name='리듬 흔들림', where='정점 사이마다',
             rule=f'정점 간격이 보통(중앙값)보다 길거나 짧은 정도 {_steps_text(RHYTHM, "%", 100)}. 간격이 셋 이상일 때만',
             basis=BASIS['rhythm']),
        dict(category='timing', name='좌우 리듬 차이', where='한 번',
             rule=f'왼쪽·오른쪽 턴 길이 평균의 차이 {_steps_text(LR_RHYTHM, "%", 100)}. 주춤한 턴은 빼고 잰다',
             basis=BASIS['lr_rhythm']),
        dict(category='steering', name='좌우 턴 크기 차이', where='한 번',
             rule=f'왼쪽·오른쪽 정점 기울기 평균의 차이 {_steps_text(LR_INCL, "°")}', basis=BASIS['lr_incl']),
        dict(category='steering', name='몸 기울기 부족', where='턴마다',
             rule=f'정점 기울기가 롱턴 {LOW_INCL["long"]:g}°, 숏턴 {LOW_INCL["short"]:g}° 미만 −{LOW_INCL_PTS}',
             basis=BASIS['low_incl']),
        dict(category='movement', name='4선이 나란하지 않음', where='턴마다',
             rule=f'조종단계의 4선 평행 오차 {_steps_text(LINES, "°")}', basis=BASIS['lines']),
        dict(category='movement', name='상체가 안쪽으로 무너짐', where='턴마다',
             rule=f'정점에서 상체가 다리보다 안쪽으로 더 기운 각 {_steps_text(LEAN_IN, "°")}', basis=BASIS['lean_in']),
        dict(category='movement', name='상체가 다리와 함께 움직임', where='턴마다(숏턴만)',
             rule=f'상체 기울기 폭 ÷ 다리 기울기 폭 {_steps_text(TORSO, "")}', basis=BASIS['torso']),
    ]


def score(a: dict) -> dict:
    turns = sorted(a.get('turns') or [], key=lambda t: t['idx'])
    r = a.get('rhythm') or {}
    half_mean = r.get('half_cycle_mean_s')
    event = None if half_mean is None else 'short' if half_mean < SHORT_TURN_S else 'long'
    found: dict[tuple, dict] = {}  # (영역, 장면) → 그 장면의 가장 큰 감점

    def add(category, scene, points, **d):
        if points <= 0:
            return
        key = (category, scene)
        if key not in found or points > found[key]['points']:
            found[key] = dict(category=category, points=points, **d)

    # ---------- 조화: 전환 주춤, 리듬 흔들림, 좌우 리듬 ----------
    for t in turns:
        h = t.get('hesitation')
        if not h:
            continue
        where = f'{t["idx"] - 1}번 → {t["idx"]}번 턴 전환'  # 주춤은 그 턴으로 들어오는 전환에 붙는다(2번 턴부터)
        start = h.get('t')
        if h['kind'] == 'stall':
            add('timing', ('trans', t['idx']), _step(h.get('stall_s'), STALL), rule='stall', title='전환에서 멈춤',
                detail=f'{where} 중간에 {h["stall_s"]:.2f}초 동안 몸 기울기가 거의 그대로였어요.',
                t0=_r(start), t1=_r(start + h['stall_s']) if start is not None else None, turn=t['idx'],
                basis=BASIS['hesitation'])
        else:
            add('timing', ('trans', t['idx']), _step(h.get('back_deg'), BACK), rule='back', title='전환에서 되돌림',
                detail=f'{where} 중간에 몸이 {h["back_deg"]:.1f}° 반대로 되돌아갔어요.',
                t0=_r(start), t1=_r(start + 0.4) if start is not None else None, turn=t['idx'],
                basis=BASIS['hesitation'])

    gaps = [(p, q, q['apex_t'] - p['apex_t']) for p, q in zip(turns, turns[1:])]
    gaps = [g for g in gaps if 0 < g[2] <= MAX_HALF_CYCLE_S]
    if len(gaps) >= 3:  # 보통 간격을 말하려면 셋은 있어야 한다
        med = median(g[2] for g in gaps)
        for p, q, dt in gaps:
            off = (dt - med) / med
            add('timing', ('trans', q['idx']), _step(abs(off), RHYTHM), rule='rhythm', title='리듬 흔들림',
                detail=f'{p["idx"]}번 → {q["idx"]}번 턴 정점 사이가 {dt:.1f}초로, 보통({med:.1f}초)보다 '
                       f'{abs(off) * 100:.0f}% {"길어요" if off > 0 else "짧아요"}.',
                t0=_r(p['apex_t']), t1=_r(q['apex_t']), turn=q['idx'], basis=BASIS['rhythm'])

    clean = [t for t in turns if t.get('duration_s') and not t.get('hesitation')]  # 주춤한 턴은 위에서 이미 깎았다
    dur = {s: [t['duration_s'] for t in clean if t['side'] == s] for s in 'LR'}
    if dur['L'] and dur['R']:
        mL, mR = sum(dur['L']) / len(dur['L']), sum(dur['R']) / len(dur['R'])
        off = abs(mL - mR) / ((mL + mR) / 2)
        add('timing', ('all', 'lr_rhythm'), _step(off, LR_RHYTHM), rule='lr_rhythm', title='좌우 리듬 차이',
            detail=f'왼쪽 턴은 평균 {mL:.1f}초, 오른쪽 턴은 {mR:.1f}초로 {off * 100:.0f}% 달라요.',
            t0=None, t1=None, turn=None, basis=BASIS['lr_rhythm'])

    # ---------- 조종·선회: 좌우 턴 크기, 몸 기울기 부족 ----------
    inc = {s: [t for t in turns if t['side'] == s and t.get('peak_incl_deg') is not None] for s in 'LR'}
    if inc['L'] and inc['R']:
        mean = {s: sum(t['peak_incl_deg'] for t in inc[s]) / len(inc[s]) for s in 'LR'}
        weak = 'L' if mean['L'] < mean['R'] else 'R'
        smallest = min(inc[weak], key=lambda t: t['peak_incl_deg'])
        diff = abs(mean['L'] - mean['R'])
        add('steering', ('all', 'lr_incl'), _step(diff, LR_INCL), rule='lr_incl', title='좌우 턴 크기 차이',
            detail=f'정점의 몸 기울기가 왼쪽 턴 평균 {mean["L"]:.1f}°, 오른쪽 턴 평균 {mean["R"]:.1f}°로 {diff:.1f}° 달라요. '
                   f'{SIDE_KO[weak]} 턴이 작아요. 이 장면은 가장 작은 {smallest["idx"]}번 턴이에요.',
            t0=_r(smallest['apex_t'] - 0.3), t1=_r(smallest['apex_t'] + 0.5), turn=smallest['idx'],
            basis=BASIS['lr_incl'])

    low = LOW_INCL[event or 'long']
    for t in turns:
        v = t.get('peak_incl_deg')
        if v is not None and v < low:
            add('steering', ('turn', t['idx']), LOW_INCL_PTS, rule='low_incl', title='몸 기울기 부족',
                detail=f'{t["idx"]}번 턴({SIDE_KO[t["side"]]}) 정점의 몸 기울기가 {v:.1f}°로 기준 {low:g}°보다 작아요.',
                t0=_r(t['apex_t'] - 0.3), t1=_r(t['apex_t'] + 0.5), turn=t['idx'], basis=BASIS['low_incl'])

    # ---------- 움직임·자세: 턴마다 가장 큰 것 하나 ----------
    form_checked = 0
    for t in turns:
        name = f'{t["idx"]}번 턴({SIDE_KO[t["side"]]})'
        cands = []
        dev = t.get('parallel_dev_deg')
        if dev is not None:
            lines = t.get('parallel_lines_deg') or {}
            worst = max((k for k in LINE_KO if lines.get(k) is not None), key=lambda k: abs(lines[k]), default=None)
            how = ''
            if worst:
                v = lines[worst]
                where = '턴 안쪽' if v > 0 else '턴 바깥쪽'
                how = f' 가장 어긋난 선은 {LINE_KO[worst]}으로 {where} 끝이 {abs(v):.1f}° 낮아요' + (
                    '(안쪽 어깨가 떨어짐).' if worst == 'shoulder' and v > 0 else '.')
            cands.append((_step(dev, LINES), 'lines', '4선이 나란하지 않음',
                          f'{name} 조종단계에서 어깨·골반·무릎선이 발목선과 최대 {dev:.1f}° 어긋났어요.{how}',
                          f'4선이 나란하지 않음(최대 {dev:.1f}°)'))
        ang = t.get('angulation_deg')
        if ang is not None:
            cands.append((_step(-ang, LEAN_IN), 'lean_in', '상체가 안쪽으로 무너짐',
                          f'{name} 정점에서 상체가 다리보다 {-ang:.1f}° 더 안쪽으로 기울었어요.',
                          f'상체가 안쪽으로 무너짐({-ang:.1f}°)'))
        tr = t.get('torso_ratio')
        if event == 'short' and tr is not None:
            cands.append((_step(tr, TORSO), 'torso', '상체가 다리와 함께 움직임',
                          f'{name} 조종단계에서 상체가 다리 기울기 폭의 {tr * 100:.0f}%만큼 같이 기울었어요.',
                          f'상체가 다리와 함께 움직임({tr * 100:.0f}%)'))
        if cands:
            form_checked += 1
        cands = sorted((c for c in cands if c[0] > 0), key=lambda c: -c[0])
        if not cands:
            continue
        pts, rule, title, detail, _ = cands[0]
        if len(cands) > 1:  # 같은 턴의 다른 감점은 세지 않고 적어만 둔다
            detail += ' 함께 보인 것: ' + ', '.join(c[4] for c in cands[1:]) + '.'
        end = t.get('end_t')
        add('movement', ('turn', t['idx']), pts, rule=rule, title=title, detail=detail, basis=BASIS[rule],
            t0=_r(t['apex_t']), t1=_r(end if end is not None else t['apex_t'] + 0.8), turn=t['idx'])

    deductions = sorted(found.values(), key=lambda d: (d['t0'] is None, d['t0'] or 0.0, -d['points']))
    lost = {k: min(m, sum(d['points'] for d in deductions if d['category'] == k)) for k, (_, m) in CATEGORIES.items()}
    checked = {
        'timing': f'전환 {max(0, len(turns) - 1)}번',
        'steering': f'턴 {sum(1 for t in turns if t.get("peak_incl_deg") is not None)}개',
        'movement': f'턴 {form_checked}개',
    }

    q = a.get('quality') or {}
    caution = None
    if q.get('verdict') == 'fail':
        caution = '촬영 상태가 부족해서 점수를 믿기 어려워요. 참고만 하세요.'
    elif len(turns) < 4:
        caution = '턴이 적어서 점수를 믿기 어려워요. 참고만 하세요.'

    return dict(
        version=VERSION,
        event=event,
        event_label={'short': '숏턴', 'long': '롱턴'}.get(event),
        half_cycle_mean_s=half_mean,
        short_turn_s=SHORT_TURN_S,
        total=100 - sum(lost.values()),
        max=100,
        caution=caution,
        categories=[dict(key=k, name=n, max=m, lost=lost[k], checked=checked[k]) for k, (n, m) in CATEGORIES.items()],
        deductions=deductions,
        rules=rules_table(),
    )
