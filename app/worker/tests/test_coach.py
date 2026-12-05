"""coach.py 테스트. 네트워크 없이 돈다(transport를 가짜로 바꿔 끼운다): python3 -m unittest discover -s app/worker/tests"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coach as C  # noqa: E402

SCORE = dict(
    version='rules-1', event_label='롱턴', total=86, max=100, caution=None,
    categories=[dict(key='timing', name='조화(리듬)', max=40, lost=10, checked='전환 4번')],
    deductions=[
        dict(category='timing', points=6, rule='stall', title='전환에서 멈춤', detail='2번 → 3번 턴 전환 중간에 0.9초 멈췄어요.',
             t0=3.58, t1=4.48, turn=3),
        dict(category='movement', points=4, rule='lean_in', title='상체가 안쪽으로 무너짐', detail='4번 턴 정점에서 6.0°.',
             t0=8.2, t1=9.0, turn=4),
    ],
)
ANALYSIS = dict(turns=[{}, {}, {}, {}, {}], rhythm=dict(half_cycle_mean_s=2.4, half_cycle_cv=0.1), quality=dict(verdict='ok'))


def reply(obj_or_text, model='local/qwen3.8-27b'):
    text = obj_or_text if isinstance(obj_or_text, str) else json.dumps(obj_or_text, ensure_ascii=False)
    return dict(model=model, content=[dict(type='text', text=text)], usage=dict(input_tokens=500, output_tokens=120))


class FakeSend:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.bodies = []

    def __call__(self, body):
        self.bodies.append(body)
        return self.replies.pop(0)


GOOD = dict(summary='리듬은 일정했어요. 전환 한 번에서 멈춤이 있었어요.', strength='좌우 턴 크기가 비슷했어요.',
            focus=[dict(index=0, title='전환을 멈추지 않기', why='조화에서 가장 크게 깎였어요.', drill='폴 체킹에 맞춰 바로 다음 턴으로 넘어가 보세요.')])


class CoachTest(unittest.TestCase):
    def test_good_reply(self):
        send = FakeSend(reply(GOOD))
        c = C.coach(SCORE, ANALYSIS, send, 'local/qwen3.8-27b')
        self.assertEqual(c['summary'], GOOD['summary'])
        self.assertEqual(len(c['focus']), 1)
        f = c['focus'][0]
        # 시각·감점은 LLM이 아니라 감점 목록에서 옮긴다
        self.assertEqual((f['t0'], f['points'], f['rule']), (3.58, 6, 'stall'))
        self.assertEqual(c['usage'], dict(input_tokens=500, output_tokens=120))
        self.assertEqual(c['score_version'], 'rules-1')

    def test_sends_only_numbers_and_text(self):
        send = FakeSend(reply(GOOD))
        C.coach(SCORE, ANALYSIS, send, 'm')
        sent = send.bodies[0]['messages'][0]['content']
        self.assertIn('전환에서 멈춤', sent)
        for word in ('http', '.mp4', '.png', 'video_key'):
            self.assertNotIn(word, sent)

    def test_strips_think_and_code_fence(self):
        text = '<think>생각…{"x":1}</think>\n```json\n' + json.dumps(GOOD, ensure_ascii=False) + '\n```'
        c = C.coach(SCORE, ANALYSIS, FakeSend(reply(text)), 'm')
        self.assertEqual(c['summary'], GOOD['summary'])

    def test_drops_made_up_index_and_keeps_max_two(self):
        bad = dict(GOOD, focus=[dict(index=9, title='없는 감점'), dict(index=True, title='bool'),
                                dict(index=1, title='상체'), dict(index=1, title='중복'), dict(index=0, title='전환')])
        c = C.coach(SCORE, ANALYSIS, FakeSend(reply(bad)), 'm')
        self.assertEqual([f['index'] for f in c['focus']], [1, 0])

    def test_retries_once_on_bad_format(self):
        send = FakeSend(reply('죄송해요, JSON 없이 답할게요.'), reply(GOOD))
        c = C.coach(SCORE, ANALYSIS, send, 'm')
        self.assertEqual(c['summary'], GOOD['summary'])
        self.assertEqual(len(send.bodies), 2)
        self.assertEqual(send.bodies[1]['messages'][1]['role'], 'assistant')

    def test_gives_up_after_tries(self):
        send = FakeSend(reply('no'), reply('{"summary": ""}'))
        with self.assertRaises(C.CoachError):
            C.coach(SCORE, ANALYSIS, send, 'm')

    def test_focus_required_when_deductions_exist(self):
        no_focus = dict(GOOD, focus=[])
        with self.assertRaises(C.CoachError):
            C.coach(SCORE, ANALYSIS, FakeSend(reply(no_focus), reply(no_focus)), 'm')

    def test_no_deductions_allows_empty_focus(self):
        s = dict(SCORE, deductions=[], total=100)
        c = C.coach(s, ANALYSIS, FakeSend(reply(dict(GOOD, focus=[]))), 'm')
        self.assertEqual(c['focus'], [])

    # 잘한 점: 감점 없고 잰 장면이 있는 영역에서만(실제 클립에서 감점 있는 '조종·선회'를 잘했다고 쓴 적이 있다)
    AREAS = dict(SCORE, categories=[
        dict(key='timing', name='조화(리듬)', max=40, lost=6, checked='전환 3번'),
        dict(key='steering', name='조종·선회', max=30, lost=0, checked='턴 4개'),
        dict(key='movement', name='움직임·자세', max=30, lost=0, checked='턴 0개'),  # 재지 못해서 감점이 없다
    ])

    def test_clean_areas_need_no_loss_and_measured(self):
        self.assertEqual(C.clean_areas(self.AREAS), ['조종·선회'])
        self.assertEqual(C.clean_areas(SCORE), [])
        send = FakeSend(reply(GOOD))
        C.coach(self.AREAS, ANALYSIS, send, 'm')
        self.assertIn('"clean_areas": ["조종·선회"]', send.bodies[0]['messages'][0]['content'])

    def test_strength_dropped_without_clean_area(self):
        c = C.coach(SCORE, ANALYSIS, FakeSend(reply(GOOD)), 'm')
        self.assertIsNone(c['strength'])
        self.assertEqual(c['summary'], GOOD['summary'])  # 나머지는 그대로 낸다

    def test_strength_naming_lost_area_dropped(self):
        for text in ('조화(리듬) 영역에서 감점이 적어요.', '리듬이 좋았어요.'):
            c = C.coach(self.AREAS, ANALYSIS, FakeSend(reply(dict(GOOD, strength=text))), 'm')
            self.assertIsNone(c['strength'], text)

    def test_strength_on_clean_area_kept(self):
        text = '조종·선회에서 좌우 턴 크기가 비슷했어요.'
        c = C.coach(self.AREAS, ANALYSIS, FakeSend(reply(dict(GOOD, strength=text))), 'm')
        self.assertEqual(c['strength'], text)

    def test_long_text_is_cut(self):
        long = dict(GOOD, summary='가' * 1000)
        c = C.coach(SCORE, ANALYSIS, FakeSend(reply(long)), 'm')
        self.assertLessEqual(len(c['summary']), C.MAX_SUMMARY_CHARS)

    def test_from_env_off_without_key(self):
        import os
        old = os.environ.pop('LLM_API_KEY', None)
        try:
            self.assertIsNone(C.from_env())
        finally:
            if old is not None:
                os.environ['LLM_API_KEY'] = old


if __name__ == '__main__':
    unittest.main()
