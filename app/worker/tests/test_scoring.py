"""scoring.py 테스트. 외부 라이브러리 없이 돈다: python3 -m unittest discover -s app/worker/tests"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scoring as S  # noqa: E402


def turn(idx, side, apex, start=None, end=None, incl=25.0, ang=10.0, par=5.0, lines=None, torso=0.3, hes=None):
    return dict(idx=idx, side=side, apex_t=apex, start_t=start, end_t=end,
                duration_s=round(end - start, 2) if start is not None and end is not None else None,
                peak_incl_deg=incl, angulation_deg=ang, parallel_dev_deg=par,
                parallel_lines_deg=lines or {'shoulder': par, 'hip': 1.0, 'knee': 0.5},
                torso_ratio=torso, hesitation=hes, complete=start is not None and end is not None)


def analysis(turns, half=2.4, verdict='ok'):
    return dict(turns=turns, rhythm=dict(half_cycle_mean_s=half), quality=dict(verdict=verdict, checks=[]))


def clean_long():
    """기준에 걸리는 것이 없는 롱턴 5개."""
    t = [turn(1, 'L', 1.0, None, 2.2), turn(2, 'R', 3.4, 2.2, 4.6), turn(3, 'L', 5.8, 4.6, 7.0),
         turn(4, 'R', 8.2, 7.0, 9.4), turn(5, 'L', 10.6, 9.4, None)]
    return analysis(t)


class ScoreTest(unittest.TestCase):
    def test_clean_run_keeps_full_score(self):
        s = S.score(clean_long())
        self.assertEqual(s['total'], 100)
        self.assertEqual(s['deductions'], [])
        self.assertEqual(s['event'], 'long')
        self.assertIsNone(s['caution'])
        self.assertEqual([c['checked'] for c in s['categories']], ['전환 4번', '턴 5개', '턴 5개'])

    def test_like_real_clip(self):
        """실제 시험 영상(10초)과 같은 값: 전환 멈춤 0.96초, 좌우 기울기 차 7.6°, 2번 턴 외향 −19.6°."""
        t = [turn(1, 'L', 1.67, None, 3.11, incl=16.5, ang=12.9, par=7.1),
             turn(2, 'R', 4.96, 3.11, 6.09, incl=26.7, ang=-19.6, par=10.1,
                  lines={'shoulder': 8.4, 'hip': 6.8, 'knee': -4.6},
                  hes=dict(kind='stall', t=3.58, stall_s=0.96, back_deg=1.0)),
             turn(3, 'L', 7.12, 6.09, 7.99, incl=22.3, ang=15.8, par=6.0),
             turn(4, 'R', 9.0, 7.99, None, incl=27.3, ang=24.2, par=None)]
        s = S.score(analysis(t, half=2.44, verdict='fail'))
        self.assertEqual(s['total'], 86)
        got = [(d['t0'], d['rule'], d['points']) for d in s['deductions']]
        self.assertEqual(got, [(1.37, 'lr_incl', 4), (3.58, 'stall', 6), (4.96, 'lean_in', 4)])
        self.assertIn('4선이 나란하지 않음(최대 10.1°)', s['deductions'][2]['detail'])  # 같은 턴의 둘째 감점은 적어만 둔다
        self.assertIn('촬영 상태', s['caution'])

    def test_one_cause_is_deducted_once_per_scene(self):
        """멈춘 전환은 정점 간격도 길어진다. 같은 전환에서는 큰 감점(멈춤) 하나만 센다."""
        a = clean_long()
        a['turns'][2]['hesitation'] = dict(kind='stall', t=5.0, stall_s=0.6, back_deg=0.5)
        a['turns'][2]['apex_t'] = 6.6  # 2→3 간격 3.2초(보통 2.4초보다 33% 김), 3→4 간격 1.6초(33% 짧음)
        s = S.score(a)
        timing = [(d['turn'], d['rule'], d['points']) for d in s['deductions'] if d['category'] == 'timing']
        # 3번 턴으로 들어가는 전환은 멈춤만 센다. 서둘러 짧아진 다음 간격은 다른 장면이라 따로 센다
        self.assertEqual(timing, [(3, 'stall', 4), (4, 'rhythm', 3)])

    def test_rhythm_needs_three_gaps(self):
        a = clean_long()
        a['turns'][3]['apex_t'] = 9.4  # 정점 하나가 늦으면 앞 간격은 길고(3.6초) 뒤 간격은 짧다(1.2초)
        details = [d['detail'] for d in S.score(a)['deductions']]
        self.assertEqual(len(details), 2)
        self.assertIn('길어요', details[0])
        self.assertIn('짧아요', details[1])
        a['turns'] = a['turns'][1:4]  # 간격 둘이면 보통을 말할 수 없다
        self.assertNotIn('rhythm', [d['rule'] for d in S.score(a)['deductions']])

    def test_torso_counts_only_for_short_turns(self):
        a = clean_long()
        for t in a['turns']:
            t['torso_ratio'] = 1.2
        self.assertEqual(S.score(a)['deductions'], [])  # 롱턴에는 상체 고정 기준이 없다
        a['rhythm']['half_cycle_mean_s'] = 1.0
        s = S.score(a)
        self.assertEqual(s['event_label'], '숏턴')
        self.assertEqual({d['rule'] for d in s['deductions']}, {'torso'})
        self.assertEqual(s['total'], 100 - 4 * 5)

    def test_category_loss_is_capped(self):
        # 같은 간격의 턴 11개가 모두 상체가 안쪽으로 무너짐(−4)이면 44점이지만 영역 배점(30)까지만 깎는다
        a = analysis([turn(i, 'L' if i % 2 else 'R', 1.2 * i, ang=-30.0, par=20.0) for i in range(1, 12)])
        s = S.score(a)
        movement = next(c for c in s['categories'] if c['key'] == 'movement')
        self.assertEqual(len(s['deductions']), 11)
        self.assertEqual(movement['lost'], movement['max'])
        self.assertEqual(s['total'], 100 - movement['max'])

    def test_missing_values_are_not_deducted(self):
        a = clean_long()
        for t in a['turns']:
            t.update(peak_incl_deg=None, angulation_deg=None, parallel_dev_deg=None, parallel_lines_deg=None,
                     torso_ratio=None)
        s = S.score(a)
        self.assertEqual(s['total'], 100)
        self.assertEqual([c['checked'] for c in s['categories']], ['전환 4번', '턴 0개', '턴 0개'])

    def test_low_inclination_threshold_depends_on_event(self):
        a = clean_long()
        a['turns'][1]['peak_incl_deg'] = 13.0
        a['turns'][2]['peak_incl_deg'] = 13.0
        a['turns'][3]['peak_incl_deg'] = 13.0  # 좌우가 같이 작아서 좌우 차이는 없다
        a['turns'][0]['peak_incl_deg'] = a['turns'][4]['peak_incl_deg'] = 13.0
        self.assertEqual(S.score(a)['total'], 100 - 3 * 5)
        a['rhythm']['half_cycle_mean_s'] = 1.0  # 숏턴은 12°가 기준이다
        self.assertEqual(S.score(a)['total'], 100)

    def test_few_turns_get_a_caution(self):
        a = clean_long()
        a['turns'] = a['turns'][:3]
        self.assertIn('턴이 적어서', S.score(a)['caution'])

    def test_rules_table_follows_constants(self):
        rules = {r['name']: r['rule'] for r in S.rules_table()}
        self.assertIn('0.5초 이상 −4', rules['전환에서 멈춤'])
        self.assertIn('30% 이상 −3', rules['리듬 흔들림'])
        self.assertEqual(len(rules), 9)

    def test_result_is_json(self):
        json.dumps(S.score(clean_long()), ensure_ascii=False)


if __name__ == '__main__':
    unittest.main()
