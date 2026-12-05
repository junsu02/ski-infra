"""코치 한마디: score.json(+ analysis.json 요약 수치) → coach.json

참고 점수와 장면별 감점은 scoring.py가 규칙으로 정한다. 이 모듈은 그 결과를 사람 말로 풀어 주는 층일 뿐이다.

- LLM은 학교 SOLID LLM 게이트웨이(Anthropic Messages 형식, POST <LLM_BASE_URL>/v1/messages)로 부른다.
  키(LLM_API_KEY)가 없으면 부르지 않는다. 로컬 개발과 테스트는 키 없이 돈다.
- 보내는 것은 숫자와 감점 문구뿐이다. 영상·그림·작업 ID·파일 이름은 보내지 않는다.
- LLM은 '고칠 점'으로 감점 번호(index)만 고르고 글을 쓴다. 시각·감점·영역은 코드가 감점 목록에서 그대로 옮긴다.
  그래서 LLM이 없는 시각이나 점수를 지어내도 화면의 '장면 보기'는 실제 감점 장면만 연다.
- 응답이 JSON이 아니거나 형식이 틀리면 한 번 다시 묻고, 그래도 안 되면 None(코치 칸만 빠지고 리포트는 낸다).

외부 라이브러리를 쓰지 않는다(urllib). 테스트는 transport를 바꿔 끼워 네트워크 없이 돈다(app/worker/tests).
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

VERSION = 'coach-2'     # coach-2: 잘한 점은 감점 없는 영역에서만(coach-1은 감점 있는 영역을 잘했다고 쓴 적이 있다)
MAX_FOCUS = 2           # 고칠 점은 둘까지. 많이 말하면 하나도 안 고친다
MAX_SUMMARY_CHARS = 400
MAX_TEXT_CHARS = 200

SYSTEM = """너는 스키 레벨2 검정을 준비하는 성인 스키어를 돕는 스키 강사다.
측정 프로그램이 낸 참고 점수와 장면별 감점을 받아서, 스키어가 다음 연습에서 무엇을 할지 알 수 있게 짧게 말해 준다.

지켜야 할 것
- 받은 숫자와 감점에 있는 내용만 말한다. 없는 측정값, 시각, 점수를 지어내지 않는다.
- 참고 점수는 임시 기준이고 검정 점수가 아니다. 합격·불합격을 말하지 않는다.
- '주의'(caution)가 있으면 요약 첫 문장에서 결과를 참고만 하라고 말한다.
- 해요체 한국어로 쓴다. 영어 전문 용어 대신 받은 문구의 말(전환, 정점, 몸 기울기, 4선, 외향 등)을 쓴다.
- 잘한 점(strength)은 clean_areas(감점이 없고 실제로 잰 장면이 있는 영역)에서만 하나 짚는다. clean_areas가 비어 있으면 strength는 null이다. 감점이 있는 영역은 잘했다고 하지 않는다.
- 고칠 점은 감점 목록에서 가장 도움이 될 것을 최대 2개 고르고, 그 감점의 index를 적는다. 감점이 없으면 빈 목록이다.
- 고칠 점마다 다음 연습에서 해 볼 것(drill)을 한 문장으로 준다. 위험한 동작은 권하지 않는다.

출력은 아래 JSON 하나만 쓴다. 코드 블록, 설명, 생각 과정은 쓰지 않는다.
{"summary": "전체 요약 2~3문장", "strength": "잘한 점 한 문장 또는 null",
 "focus": [{"index": 감점 index(정수), "title": "고칠 점 짧은 제목", "why": "왜 중요한지 한 문장", "drill": "연습 방법 한 문장"}]}"""


class CoachError(Exception):
    """LLM 응답을 쓸 수 없다(형식 오류 등)."""


def _measured(c: dict) -> bool:
    """영역에서 실제로 잰 장면이 있는가. checked는 scoring.py가 만든 '턴 4개'·'전환 3번' 같은 문구다."""
    n = re.search(r'\d+', str(c.get('checked') or ''))
    return bool(n) and int(n.group()) > 0


def clean_areas(score: dict) -> list[str]:
    """감점이 없고 잰 장면이 있는 영역 이름. 잘한 점은 여기서만 고른다(재지 못해서 감점이 없는 영역은 뺀다)."""
    return [c.get('name') for c in score.get('categories') or [] if c.get('lost') == 0 and _measured(c)]


def _area_words(name: str | None) -> list[str]:
    """'조종·선회' → ['조종', '선회'], '조화(리듬)' → ['조화', '리듬']"""
    return [w for w in re.split(r'[^0-9A-Za-z가-힣]+', name or '') if w]


def facts(score: dict, analysis: dict | None = None) -> dict:
    """LLM에 보낼 입력. 점수와 감점 문구, 요약 수치만 담는다."""
    a = analysis or {}
    r = a.get('rhythm') or {}
    q = a.get('quality') or {}
    turns = a.get('turns') or []
    return dict(
        event=score.get('event_label'),
        total=score.get('total'),
        max=score.get('max'),
        caution=score.get('caution'),
        quality=q.get('verdict'),
        turns=len(turns),
        rhythm_s=r.get('half_cycle_mean_s'),
        rhythm_cv=r.get('half_cycle_cv'),
        peak_incl_left_right=[r.get('peak_incl_L'), r.get('peak_incl_R')],
        categories=[dict(name=c.get('name'), max=c.get('max'), lost=c.get('lost'), checked=c.get('checked'))
                    for c in score.get('categories') or []],
        clean_areas=clean_areas(score),
        deductions=[dict(index=i, title=d.get('title'), points=d.get('points'), area=d.get('category'),
                         time_s=d.get('t0'), detail=d.get('detail'))
                    for i, d in enumerate(score.get('deductions') or [])],
    )


def _extract_json(text: str) -> dict:
    """Qwen 등은 <think>…</think>나 코드 블록을 붙이기도 한다. 걷어 내고 가장 바깥 {…}를 읽는다."""
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.S)
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end <= start:
        raise CoachError('JSON이 없다')
    try:
        obj = json.loads(text[start:end + 1])
    except ValueError as e:
        raise CoachError(f'JSON을 읽지 못했다: {e}') from e
    if not isinstance(obj, dict):
        raise CoachError('JSON 객체가 아니다')
    return obj


def _text(v, limit=MAX_TEXT_CHARS) -> str | None:
    if not isinstance(v, str):
        return None
    v = ' '.join(v.split())
    return (v[:limit - 1] + '…') if len(v) > limit else (v or None)


def validate(obj: dict, score: dict) -> dict:
    """LLM 응답을 화면에 낼 모양으로 바꾼다. 시각·감점은 감점 목록에서 옮긴다."""
    summary = _text(obj.get('summary'), MAX_SUMMARY_CHARS)
    if not summary:
        raise CoachError('summary가 없다')
    deductions = score.get('deductions') or []
    focus, seen = [], set()
    for f in obj.get('focus') or []:
        if not isinstance(f, dict):
            continue
        i = f.get('index')
        if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(deductions) or i in seen:
            continue  # 없는 감점을 가리키면 버린다
        seen.add(i)
        d = deductions[i]
        focus.append(dict(
            index=i,
            title=_text(f.get('title')) or d.get('title'),
            why=_text(f.get('why')),
            drill=_text(f.get('drill')),
            rule=d.get('rule'), category=d.get('category'), points=d.get('points'),
            t0=d.get('t0'), t1=d.get('t1'),
        ))
        if len(focus) >= MAX_FOCUS:
            break
    if deductions and not focus:
        raise CoachError('고칠 점이 감점을 하나도 가리키지 않는다')
    return dict(summary=summary, strength=_strength(obj.get('strength'), score), focus=focus)


def _strength(v, score: dict) -> str | None:
    """잘한 점은 감점 없는 영역이 있을 때만 싣는다. 감점 있는 영역 이름을 꺼내면 버린다(칸에서 그 줄만 빠진다).
    감점 있는 영역을 이름 없이 칭찬하는 것까지는 못 잡는다. 그쪽은 프롬프트(clean_areas)에 맡긴다."""
    text = _text(v)
    if not text or not clean_areas(score):
        return None
    lost_words = {w for c in score.get('categories') or [] if c.get('lost') for w in _area_words(c.get('name'))}
    return None if any(w in text for w in lost_words) else text


def http_transport(base_url: str, api_key: str, timeout: float):
    """Anthropic Messages 형식으로 부른다. 학교 게이트웨이는 Bearer 토큰을 받는다(dku-claude와 같다)."""
    url = base_url.rstrip('/') + '/v1/messages'

    def send(body: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method='POST', headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}',
            'anthropic-version': '2023-06-01',
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return json.loads(res.read())
        except urllib.error.HTTPError as e:  # 응답 본문은 로그에 남기지 않는다(입력이 되돌아올 수 있다)
            raise CoachError(f'LLM HTTP {e.code}') from None
    return send


def _reply_text(res: dict) -> str:
    parts = [c.get('text', '') for c in res.get('content') or [] if c.get('type') == 'text']
    if not parts:
        raise CoachError('응답에 글이 없다')
    return ''.join(parts)


def coach(score: dict, analysis: dict | None, send, model: str, max_tokens: int = 800, tries: int = 2) -> dict:
    """send(body) → Messages 응답 dict. 형식이 틀리면 tries번까지 다시 묻는다."""
    messages = [{'role': 'user', 'content': '측정 결과(JSON):\n' + json.dumps(facts(score, analysis), ensure_ascii=False)}]
    err: Exception | None = None
    for _ in range(tries):
        res = send(dict(model=model, max_tokens=max_tokens, temperature=0.3, system=SYSTEM, messages=messages))
        text = _reply_text(res)
        try:
            out = validate(_extract_json(text), score)
        except CoachError as e:
            err = e
            messages = messages[:1] + [{'role': 'assistant', 'content': text},
                                       {'role': 'user', 'content': f'형식이 틀렸어요({e}). 지시한 JSON 하나만 다시 써 주세요.'}]
            continue
        usage = res.get('usage') or {}
        return dict(version=VERSION, model=res.get('model') or model, score_version=score.get('version'),
                    usage=dict(input_tokens=usage.get('input_tokens'), output_tokens=usage.get('output_tokens')),
                    **out)
    raise CoachError(f'{tries}번 물어도 쓸 수 있는 응답이 없다: {err}')


def from_env():
    """환경 변수로 (send, model)을 만든다. 키가 없으면 None(코치 기능 끔)."""
    key = os.environ.get('LLM_API_KEY', '').strip()
    if not key:
        return None
    base = os.environ.get('LLM_BASE_URL', 'https://dku-chat.kloud.zone/llm')
    timeout = float(os.environ.get('LLM_TIMEOUT_SECONDS', '30'))
    return http_transport(base, key, timeout), os.environ.get('LLM_MODEL', 'local/qwen3.8-27b')
