// 접수 API 부하 시험(리포트 5.1). 입구(Traefik 443)를 거쳐 실제 사용자 경로로 잰다.
//   k6 run -e BASE_URL=https://<서비스 주소> -e SUMMARY=tests/load/<날짜>-summary.json tests/load/api.js
//   (--summary-export는 setup 값(토큰)까지 쓰므로 쓰지 않는다)
// 요청 비율: 95% 진행 상황 조회(GET /api/jobs/{id}, 화면이 3초마다 부름), 5% 업로드 URL 발급(POST /api/uploads).
// 단계(초당 요청, 각 3분): 10(평시 피크의 약 3배) → 30 → 45(입구 제한 초당 50 바로 아래) → 75(S2 업로드 10배 때 예상 조회량).
//   S2 예상: 시간당 900건 × 대기 15분 → 동시에 기다리는 사람 약 225명 ÷ 3초 = 초당 75건.
// 업로드 URL 발급은 'uploading' 작업 행을 남긴다(영상은 올리지 않음). 시험 뒤 지운다(tests/load/README.md).
import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE_URL;
if (!BASE) throw new Error('BASE_URL이 필요하다');
const STAGE_S = Number(__ENV.STAGE_S || 180);
const RATES = (__ENV.RATES || '10,30,45,75').split(',').map(Number);

const scenarios = {};
const thresholds = {};
RATES.forEach((rate, i) => {
  const name = `r${rate}`;
  scenarios[name] = {
    executor: 'constant-arrival-rate', rate, timeUnit: '1s', duration: `${STAGE_S}s`,
    startTime: `${i * STAGE_S}s`, preAllocatedVUs: Math.max(10, rate), maxVUs: Math.max(40, rate * 4),
    exec: 'mixed', tags: { stage: name },
  };
  // SLO(SPEC 3장): 접수 지연 p95 300ms, 성공률 99.9%. 요약에 단계별 값이 남도록 단계마다 건다.
  thresholds[`http_req_duration{stage:${name},expected_response:true}`] = ['p(95)<300'];
  thresholds[`checks{stage:${name}}`] = ['rate>0.999'];
  thresholds[`http_reqs{stage:${name},status:429}`] = ['count>=0'];
  thresholds[`http_req_failed{stage:${name}}`] = ['rate>=0'];
});

export const options = {
  insecureSkipTLSVerify: true, // Traefik 자체 서명 인증서
  scenarios, thresholds,
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  setupTimeout: '60s',
};

const json = { headers: { 'Content-Type': 'application/json' } };
const UPLOAD = JSON.stringify({ sizeBytes: 2603454 }); // 10초 클립 크기

// 조회할 작업 50개를 먼저 만든다. 토큰은 메모리에만 두고 기록하지 않는다.
export function setup() {
  const jobs = [];
  for (let i = 0; i < 50; i++) {
    const r = http.post(`${BASE}/api/uploads`, UPLOAD, { ...json, tags: { stage: 'setup' } });
    if (r.status === 201) jobs.push({ id: r.json('jobId'), token: r.json('token') });
  }
  if (jobs.length < 10) throw new Error(`조회용 작업을 ${jobs.length}개만 만들었다`);
  return jobs;
}

// 요약 파일(--summary-export)에 setup이 돌려준 값(작업 ID·토큰)이 들어가지 않게, 요약은 이 함수가 직접 쓴다.
export function handleSummary(data) {
  delete data.setup_data;
  const lines = Object.entries(data.metrics)
    .filter(([k]) => k.includes('stage:'))
    .map(([k, m]) => `${k} ${JSON.stringify(m.values)}`);
  const out = { stdout: lines.sort().join('\n') + '\n' };
  if (__ENV.SUMMARY) out[__ENV.SUMMARY] = JSON.stringify(data, null, 1);
  return out;
}

export function mixed(jobs) {
  if (Math.random() < 0.05) {
    const r = http.post(`${BASE}/api/uploads`, UPLOAD, { ...json, tags: { name: 'POST /api/uploads' } });
    check(r, { 'uploads 201': (x) => x.status === 201 });
  } else {
    const j = jobs[Math.floor(Math.random() * jobs.length)];
    const r = http.get(`${BASE}/api/jobs/${j.id}?token=${j.token}`, { tags: { name: 'GET /api/jobs/{id}' } });
    check(r, { 'status 200': (x) => x.status === 200 });
  }
}
