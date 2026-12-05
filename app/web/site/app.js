// 스키 턴 리포트 화면. 빌드 도구 없이 브라우저가 바로 읽는 모듈 하나다.
//   #/                       영상 올리기, 이 브라우저에서 올린 영상 목록
//   #/jobs/<작업 ID>/<토큰>    진행 상태와 리포트
// 조회 토큰은 주소의 # 뒤에만 둔다. # 뒤는 서버로 가지 않아서 접근 기록에 남지 않는다.
// API는 docs/SPEC.md 1.2절. 영상은 API를 거치지 않고 만료 URL로 저장소에 바로 올린다.

const MAX_BYTES = 50 * 1024 * 1024; // API storage.max-upload-bytes와 같다
const MAX_SECONDS = 60; // 워커 MAX_VIDEO_SECONDS와 같다
const POLL_MS = 3000;
const STORE = 'ski-report.jobs';
const KEEP = 20;

const STATUS = { uploading: '업로드 중', queued: '대기', running: '분석 중', done: '완료', failed: '실패' };
const LEVEL = { ok: '통과', warn: '주의', fail: '부족' };
const VERDICT = {
  ok: ['좋음', '분석하기에 충분한 영상이에요.'],
  warn: ['주의', '분석은 했지만 아래 항목 때문에 값이 덜 정확할 수 있어요.'],
  fail: ['부족', '아래 항목 때문에 결과를 믿기 어려워요. 다시 찍은 영상으로 해 보세요.'],
};
const API_ERRORS = {
  400: '요청이 올바르지 않아요.',
  404: '결과를 찾을 수 없어요. 링크가 맞는지 확인해 주세요.',
  409: '업로드가 아직 끝나지 않았어요.',
  413: '영상은 50MB 이하만 올릴 수 있어요.',
  422: '올린 영상 크기가 처음 알린 크기와 달라요. 다시 올려 주세요.',
};
const STAGES = { download: '영상 받기', pose: '포즈 추정', roll: '폰 기울기', analysis: '분석', figures: '그림', render: '결과 영상', upload: '결과 올리기' };
const SPEEDS = [0.25, 0.5, 1];
const CATEGORY = { timing: '조화', steering: '조종·선회', movement: '움직임·자세' }; // 점수 영역(scoring.py CATEGORIES)
const LEAD_S = 1; // 감점 장면을 누르면 그 장면 1초 앞부터 재생한다
const UPLOAD_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15V4m0 0L7.5 8.5M12 4l4.5 4.5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';

const app = document.getElementById('app');
let leave = () => {}; // 화면을 떠날 때 정리한다(상태 조회 멈춤, 미리보기 해제)
let uploading = false; // 업로드 중에 창을 닫으려 하면 한 번 묻는다

addEventListener('hashchange', route);
// 드롭 영역 밖에 영상을 떨어뜨려도 브라우저가 영상 파일로 이동하지 않게 한다
for (const t of ['dragover', 'drop']) addEventListener(t, (e) => e.preventDefault());
addEventListener('beforeunload', (e) => {
  if (uploading) {
    e.preventDefault();
    e.returnValue = '';
  }
});
// 첫 화면은 파일 맨 끝에서 그린다. 아래의 const 도구(jobUrl 등)가 모두 준비된 뒤여야 한다

function route() {
  leave();
  leave = () => {};
  const m = /^#\/jobs\/([0-9a-f-]{36})\/([\w-]{20,})$/.exec(location.hash);
  if (m) jobView(m[1], m[2]);
  else homeView();
  scrollTo(0, 0);
}

// ---------- 작은 도구 ----------

function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  // 글자는 텍스트 노드로만 넣는다(서버가 준 문구가 HTML로 해석되지 않게)
  el.append(...kids.flat(Infinity).filter((k) => k != null && k !== false).map((k) => (k instanceof Node ? k : String(k))));
  return el;
}

// replaceChildren은 null을 글자 "null"로 넣는다. 없는 칸(null)은 빼고 넣는다
function put(parent, ...kids) {
  parent.replaceChildren(...kids.flat().filter((k) => k != null && k !== false));
}

function icon(svg) {
  const s = h('span', { class: 'icon' });
  s.innerHTML = svg; // 코드에 박힌 고정 문자열만 넣는다
  return s;
}

const num = (v, d = 1) => (v == null || !Number.isFinite(Number(v)) ? '–' : Number(v).toFixed(d));
const deg = (v) => (num(v) === '–' ? '–' : `${num(v)}°`);
const signed = (v) => (num(v) === '–' ? '–' : `${v > 0 ? '+' : ''}${num(v)}°`);
const pct = (v) => (num(v) === '–' ? '–' : `${Math.round(v * 100)}%`);
const mb = (n) => `${(n / 1024 / 1024).toFixed(1)}MB`;
const when = (iso) => new Date(iso).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' });
const since = (iso) => (Date.now() - Date.parse(iso)) / 1000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const smooth = () => (matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');

function dur(sec) {
  if (sec == null || !Number.isFinite(sec)) return '–';
  const s = Math.max(0, Math.round(sec));
  return s >= 60 ? `${Math.floor(s / 60)}분 ${s % 60}초` : `${s}초`;
}

// ---------- API ----------

class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function api(method, path, body) {
  let res;
  try {
    res = await fetch(path, {
      method,
      cache: 'no-store',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, '서버에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.');
  }
  if (!res.ok) {
    throw new ApiError(res.status, API_ERRORS[res.status] ?? `서버 오류가 났어요(HTTP ${res.status}). 잠시 뒤 다시 시도해 주세요.`);
  }
  try {
    return await res.json();
  } catch {
    throw new ApiError(res.status, '서버 응답을 읽지 못했어요.');
  }
}

const jobUrl = (id, token) => `/api/jobs/${id}?token=${encodeURIComponent(token)}`;

function putVideo(url, file, headers, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', url);
    for (const [name, value] of Object.entries(headers ?? {})) {
      if (!/^(host|content-length)$/i.test(name)) xhr.setRequestHeader(name, value); // 길이는 브라우저가 붙인다
    }
    xhr.upload.addEventListener('progress', (e) => e.lengthComputable && onProgress(e.loaded / e.total));
    xhr.addEventListener('load', () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else reject(new Error(xhr.status === 403 ? '업로드 주소가 만료됐거나 맞지 않아요. 다시 시도해 주세요.' : `영상을 올리지 못했어요(HTTP ${xhr.status}).`));
    });
    xhr.addEventListener('error', () => reject(new Error('영상을 올리는 중에 연결이 끊겼어요. 다시 시도해 주세요.')));
    xhr.send(file);
  });
}

async function submit(id, token) {
  for (let i = 0; ; i += 1) {
    try {
      return await api('POST', `/api/jobs/${id}/submit?token=${encodeURIComponent(token)}`);
    } catch (e) {
      if (e.status !== 409 || i >= 2) throw e; // 저장소가 막 받은 영상을 아직 못 보면 잠깐 뒤 다시
      await sleep(1000);
    }
  }
}

// ---------- 이 브라우저에 남기는 목록 ----------

function saved() {
  try {
    return JSON.parse(localStorage.getItem(STORE)) ?? [];
  } catch {
    return [];
  }
}

function save(list) {
  try {
    localStorage.setItem(STORE, JSON.stringify(list.slice(0, KEEP)));
  } catch {
    // 저장소를 못 쓰는 브라우저면 목록만 없다
  }
}

function remember(entry) {
  save([entry, ...saved().filter((e) => e.id !== entry.id)]);
}

function touch(id, status) {
  const list = saved();
  const e = list.find((x) => x.id === id);
  if (e && e.status !== status) {
    e.status = status;
    save(list);
  }
}

// ---------- 첫 화면: 영상 올리기 ----------

function homeView() {
  document.title = '스키 턴 리포트';
  const input = h('input', { type: 'file', accept: 'video/mp4,.mp4', class: 'visually-hidden' });
  // input을 label 안에 둬서 키보드로 골랐을 때도 드롭 영역에 포커스 표시가 보인다(:focus-within)
  const drop = h('label', { class: 'drop' },
    input,
    icon(UPLOAD_ICON),
    h('strong', {}, '영상을 끌어다 놓거나 눌러서 고르세요'),
    h('span', { class: 'muted' }, 'mp4 · 60초 이하 · 50MB 이하'));
  const picked = h('div', { class: 'picked', hidden: true });
  const msg = h('p', { class: 'msg', role: 'alert' });
  let preview = null;
  leave = () => preview && URL.revokeObjectURL(preview);

  async function choose(file) {
    msg.textContent = '';
    if (!file || uploading) return;
    picked.hidden = true;
    const { error, meta } = await inspect(file);
    if (error) {
      msg.textContent = error;
      return;
    }
    if (preview) URL.revokeObjectURL(preview);
    preview = URL.createObjectURL(file);
    picked.replaceChildren(...pickedCard(file, meta, preview, () => input.click()));
    picked.hidden = false;
  }

  input.addEventListener('change', () => {
    const file = input.files[0];
    input.value = ''; // 같은 파일을 다시 골라도 change가 오게
    choose(file);
  });
  for (const t of ['dragenter', 'dragover']) {
    drop.addEventListener(t, (e) => {
      e.preventDefault();
      drop.classList.add('over');
    });
  }
  for (const t of ['dragleave', 'drop']) {
    drop.addEventListener(t, (e) => {
      e.preventDefault();
      drop.classList.remove('over');
    });
  }
  drop.addEventListener('drop', (e) => choose(e.dataTransfer.files[0]));

  put(app,
    h('section', { class: 'hero' },
      h('h1', {}, '뒤에서 찍은 스키 영상으로', h('br'), '턴을 재 드려요'),
      h('p', { class: 'lead' }, '영상을 올리면 관절과 몸 기울기를 영상 위에 그려 드리고, 턴 리듬·전환 주춤·자세를 재서 참고 점수와 장면별 감점 이유를 보여 드려요.')),
    h('section', { class: 'card upload' }, drop, picked, msg),
    tips(),
    recent(),
  );
}

async function inspect(file) {
  if (file.type !== 'video/mp4' && !/\.mp4$/i.test(file.name)) return { error: 'mp4 영상만 올릴 수 있어요.' };
  if (file.size === 0) return { error: '빈 파일이에요.' };
  if (file.size > MAX_BYTES) return { error: `영상이 ${mb(file.size)}예요. 50MB 이하만 올릴 수 있어요.` };
  const meta = await readMeta(file);
  if (meta && meta.seconds > MAX_SECONDS + 0.5) {
    return { error: `영상이 ${Math.round(meta.seconds)}초예요. ${MAX_SECONDS}초 이하로 잘라서 올려 주세요.` };
  }
  return { meta }; // meta가 없으면 이 브라우저가 못 여는 코덱일 수 있다. 길이는 워커가 다시 확인한다
}

function readMeta(file) {
  return new Promise((resolve) => {
    const v = document.createElement('video');
    const url = URL.createObjectURL(file);
    let timer = 0;
    let settled = false;
    const done = (meta) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      URL.revokeObjectURL(url);
      resolve(meta);
    };
    timer = setTimeout(() => done(null), 10000);
    v.preload = 'metadata';
    v.muted = true;
    v.addEventListener('loadedmetadata', () => done(Number.isFinite(v.duration)
      ? { seconds: v.duration, width: v.videoWidth, height: v.videoHeight } : null));
    v.addEventListener('error', () => done(null));
    v.src = url;
  });
}

function pickedCard(file, meta, src, reselect) {
  const go = h('button', { type: 'button', class: 'primary' }, '분석 시작');
  const other = h('button', { type: 'button', class: 'ghost' }, '다른 영상');
  const bar = h('progress', { max: '100', value: '0', hidden: true, 'aria-label': '업로드 진행률' });
  const state = h('p', { class: 'state muted', 'aria-live': 'polite' });
  const err = h('p', { class: 'msg', role: 'alert' });
  other.addEventListener('click', reselect);
  go.addEventListener('click', async () => {
    go.disabled = true;
    other.disabled = true;
    err.textContent = '';
    bar.hidden = false;
    uploading = true;
    try {
      state.textContent = '업로드를 준비하고 있어요…';
      const up = await api('POST', '/api/uploads', { sizeBytes: file.size });
      await putVideo(up.uploadUrl, file, up.uploadHeaders, (p) => {
        bar.value = Math.round(p * 100);
        state.textContent = `영상을 올리는 중 ${bar.value}%`;
      });
      state.textContent = '접수하고 있어요…';
      await submit(up.jobId, up.token);
      remember({ id: up.jobId, token: up.token, at: new Date().toISOString(), seconds: meta?.seconds ?? null, bytes: file.size, status: 'queued' });
      uploading = false;
      location.hash = `#/jobs/${up.jobId}/${up.token}`;
    } catch (e) {
      uploading = false;
      err.textContent = e.message;
      state.textContent = '';
      bar.hidden = true;
      go.disabled = false;
      other.disabled = false;
    }
  });
  const facts = meta
    ? `${num(meta.seconds)}초 · ${mb(file.size)} · ${meta.width}×${meta.height}`
    : `${mb(file.size)} · 이 브라우저에서는 길이를 읽지 못했어요(분석 전에 서버가 다시 확인해요)`;
  return [
    meta // 브라우저가 못 연 영상은 미리보기 대신 한 줄로 알린다
      ? h('video', { src, class: 'preview', controls: true, muted: true, playsinline: true, preload: 'metadata' })
      : h('div', { class: 'preview none' }, '미리보기를 열지 못했어요'),
    h('div', { class: 'picked-info' },
      h('p', { class: 'facts' }, facts),
      h('div', { class: 'actions' }, go, other),
      bar, state, err),
  ];
}

function tips() {
  return h('section', { class: 'card tips' },
    h('h2', {}, '이렇게 찍으면 잘 재요'),
    h('ul', {},
      h('li', {}, '스키어 ', h('strong', {}, '뒤에서 따라가며'), ' 찍어요. 처음부터 스키어가 화면에 보여야 해요.'),
      h('li', {}, '턴이 ', h('strong', {}, '4개 이상'), ' 들어가게 찍어요.'),
      h('li', {}, '스키어가 너무 작게 찍히지 않게 해요. 영상 속 키가 80px보다 크면 좋아요.'),
      h('li', {}, h('strong', {}, '60초 이하, 50MB 이하'), ' mp4 영상을 올려요.')));
}

function recent() {
  const list = saved();
  if (!list.length) return null;
  const clear = h('button', { type: 'button', class: 'link' }, '목록 지우기');
  clear.addEventListener('click', () => {
    save([]);
    route();
  });
  return h('section', { class: 'card' },
    h('div', { class: 'row' }, h('h2', {}, '이 브라우저에서 올린 영상'), clear),
    h('ul', { class: 'recent' }, list.map((e) => h('li', {},
      h('a', { href: `#/jobs/${e.id}/${e.token}` },
        h('span', { class: 'when' }, when(e.at)),
        h('span', { class: 'muted' }, [e.seconds != null ? `${num(e.seconds, 0)}초` : null, mb(e.bytes)].filter(Boolean).join(' · ')),
        h('span', { class: `pill ${e.status}` }, STATUS[e.status] ?? e.status))))),
    h('p', { class: 'muted small' }, '결과 링크는 이 브라우저에만 저장돼요. 다른 기기에서 보려면 결과 화면에서 링크를 복사해 두세요.'));
}

// ---------- 결과 화면: 진행 상태와 리포트 ----------

function jobView(id, token) {
  document.title = '분석 결과 · 스키 턴 리포트';
  const root = h('div', { class: 'job' }, h('p', { class: 'muted loading' }, '불러오는 중…'));
  app.replaceChildren(root);
  let stopped = false;
  let timer = 0;
  let clock = 0;
  let card = null;
  leave = () => {
    stopped = true;
    clearTimeout(timer);
    clearInterval(clock);
  };
  // 그림·영상 URL은 10분 뒤 만료된다. 못 받으면 상태를 다시 조회해 새 URL을 받는다
  const refresh = memo(() => api('GET', jobUrl(id, token)).then((j) => j.report ?? {}));

  async function poll() {
    let job;
    try {
      job = await api('GET', jobUrl(id, token));
    } catch (e) {
      if (stopped) return;
      if (e.status === 404) {
        root.replaceChildren(notFound());
        return;
      }
      if (!(e instanceof ApiError)) console.error(e); // 화면에는 우리 문구만 보인다
      const text = e instanceof ApiError ? e.message : '화면에서 오류가 났어요.';
      root.querySelector('.hiccup')?.remove();
      root.prepend(h('p', { class: 'msg hiccup', role: 'alert' }, `${text} 잠시 뒤 다시 확인해요.`));
      timer = setTimeout(poll, POLL_MS * 2);
      return;
    }
    if (stopped) return;
    touch(id, job.status);
    if (job.status === 'done' || job.status === 'failed') {
      clearInterval(clock);
      put(root, job.status === 'done' ? report(job, refresh) : failed(job));
      return;
    }
    if (card?.status !== job.status) {
      card = progress(job);
      root.replaceChildren(card.el);
      clearInterval(clock);
      clock = setInterval(card.tick, 1000);
    } else {
      card.set(job);
      root.querySelector('.hiccup')?.remove();
    }
    if (job.status !== 'uploading') timer = setTimeout(poll, POLL_MS);
  }
  poll();
}

function memo(fn, ttl = 30000) {
  let p = null;
  return () => {
    p ??= fn().finally(() => setTimeout(() => { p = null; }, ttl));
    return p;
  };
}

function steps(at, failedAt = -1) {
  const names = ['업로드', '대기', '분석', '리포트'];
  return h('ol', { class: 'steps', 'aria-label': '진행 단계' }, names.map((n, i) => {
    const cls = i === failedAt ? 'failed' : i < at ? 'done' : i === at ? 'now' : '';
    const mark = i === failedAt ? '!' : i < at ? '✓' : String(i + 1);
    return h('li', { class: cls, 'aria-current': i === at ? 'step' : null }, h('span', { class: 'dot' }, mark), h('span', {}, n));
  }));
}

function progress(job) {
  const TEXT = {
    uploading: ['업로드가 끝나지 않았어요', '영상을 다시 올려 주세요.'],
    queued: ['분석 순서를 기다리고 있어요', '앞선 분석이 끝나면 바로 시작해요.'],
    running: ['영상을 분석하고 있어요', '스키어를 따라가며 관절 위치를 찾는 단계가 가장 오래 걸려요. 10초 영상도 몇 분 걸릴 수 있어요. 끝나면 결과 영상과 참고 점수, 리포트가 나와요.'],
  };
  const [title, desc] = TEXT[job.status] ?? ['상태를 확인하고 있어요', ''];
  const elapsed = h('p', { class: 'elapsed', 'aria-live': 'off' });
  let current = job;
  const tick = () => {
    if (current.status === 'running' && current.startedAt) elapsed.textContent = `분석을 시작한 지 ${dur(since(current.startedAt))}`;
    else if (current.status === 'queued' && current.submittedAt) elapsed.textContent = `접수한 지 ${dur(since(current.submittedAt))}`;
    else elapsed.textContent = '';
  };
  tick();
  const el = h('section', { class: 'card status' },
    steps({ uploading: 0, queued: 1, running: 2 }[job.status] ?? 1),
    h('h1', { 'aria-live': 'polite' }, title),
    h('p', {}, desc),
    job.status === 'running' ? h('div', { class: 'working', 'aria-hidden': 'true' }, h('span'), h('span'), h('span')) : null,
    elapsed,
    job.status === 'uploading'
      ? h('a', { class: 'button primary', href: '#/' }, '영상 다시 올리기')
      : h('div', { class: 'keep' },
        h('p', { class: 'muted small' }, '이 화면을 닫아도 분석은 계속돼요. 이 링크로 다시 들어오면 이어서 볼 수 있어요.'),
        copyLink()));
  return { el, tick, status: job.status, set: (j) => { current = j; } };
}

function copyLink() {
  const label = '결과 링크 복사';
  const b = h('button', { type: 'button', class: 'ghost' }, label);
  b.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      b.textContent = '복사했어요';
    } catch {
      b.textContent = '주소창의 링크를 복사해 주세요';
    }
    setTimeout(() => { b.textContent = label; }, 2500);
  });
  return b;
}

function failed(job) {
  const at = job.startedAt ? 2 : 1;
  return h('section', { class: 'card status failed' },
    steps(at, at),
    h('h1', {}, '분석하지 못했어요'),
    h('p', { class: 'reason' }, job.error || '이유를 알 수 없는 오류예요.'),
    h('a', { class: 'button primary', href: '#/' }, '다른 영상 올리기'));
}

function notFound() {
  return h('section', { class: 'card status' },
    h('h1', {}, '결과를 찾을 수 없어요'),
    h('p', {}, '링크가 맞는지 확인해 주세요. 링크 끝의 토큰이 틀리면 결과를 볼 수 없어요.'),
    h('a', { class: 'button primary', href: '#/' }, '처음으로'));
}

function report(job, refresh) {
  const a = job.report?.analysis;
  const figs = job.report?.figures ?? {};
  if (!a) {
    return [h('section', { class: 'card status' },
      h('h1', {}, '분석은 끝났지만 결과 파일을 읽지 못했어요'),
      h('p', {}, '잠시 뒤 새로고침해 주세요.'))];
  }
  const m = a.meta ?? {};
  const r = a.rhythm ?? {};
  const turns = a.turns ?? [];
  const hes = r.hesitations ?? [];
  const total = job.submittedAt && job.finishedAt ? (Date.parse(job.finishedAt) - Date.parse(job.submittedAt)) / 1000 : null;
  const fig = (name, alt, caption, lazy = false) => figure(figs, refresh, name, alt, caption, lazy);
  const s = job.report?.score ?? null; // 참고 점수(score.json). 점수가 생기기 전의 작업에는 없다
  const rules = s ? scoreRules(s) : null;

  return [
    h('section', { class: `report-head${s ? ' with-score' : ''}` },
      h('div', { class: 'head-text' },
        h('p', { class: 'eyebrow' }, '리포트'),
        h('h1', {}, `${num(m.duration_s)}초 영상 분석 결과`),
        h('p', { class: 'muted' }, `${when(job.finishedAt)} · 접수부터 ${dur(total)} 걸렸어요`)),
      s ? scoreBox(s, rules) : null,
      h('div', { class: 'actions' }, copyLink(), h('a', { class: 'button ghost', href: '#/' }, '다른 영상 올리기'))),
    resultVideo(job, m, refresh, s),
    coachCard(job.report?.coach, s), // 영상과 감점 막대가 첫 화면에 오도록 영상 아래에 둔다
    rules,
    quality(a.quality ?? {}),
    h('section', { class: 'stats' },
      stat('턴', `${turns.length}개`, `완전한 턴 ${turns.filter((t) => t.complete).length}개`,
        '몸이 한쪽으로 가장 많이 기운 순간(정점)마다 턴 하나로 세요. 앞뒤 전환이 모두 보이면 완전한 턴이에요.'),
      stat('리듬', `${num(r.half_cycle_mean_s, 2)}초`, `±${num(r.half_cycle_sd_s, 2)} · 변동계수 ${num(r.half_cycle_cv, 2)}`,
        '턴 정점 사이의 평균 시간이에요. 변동계수가 작을수록 리듬이 일정해요.'),
      stat('최대 기울기', `${deg(r.peak_incl_L)} / ${deg(r.peak_incl_R)}`, '왼쪽 / 오른쪽 턴 평균',
        '발목 중심과 어깨 중심을 이은 선이 수직과 이루는 각이에요. 폰 기울기를 빼고 쟀어요.'),
      stat('외향', `${deg(r.angulation_L)} / ${deg(r.angulation_R)}`, '왼쪽 / 오른쪽 턴 평균',
        '다리선보다 상체선이 덜 기운 정도예요. +면 상체가 바깥쪽으로 버텨요.'),
      stat('전환 주춤', `${hes.length}번`, hes.length ? '아래에서 시각 확인' : '없음',
        '턴과 턴 사이 전환 중간에 멈추거나 되돌아간 순간이에요.')),
    h('section', { class: 'card' },
      h('h2', {}, '몸 기울기와 턴'),
      fig('inclination', '몸 기울기와 턴 그래프', '몸이 왼쪽·오른쪽으로 기운 각도의 흐름이에요. 봉우리가 턴 정점이에요.')),
    hesitation(hes),
    form(a.form ?? {}, fig, s),
    turnTable(turns),
    tracking(a.tracking ?? {}, m, job),
    lazyDetails(h('details', { class: 'card' },
      h('summary', {}, '폰 기울기 보정'),
      h('p', { class: 'muted' }, '따라가며 찍으면 폰도 같이 기울어요. 배경으로 폰 기울기를 추정해서 몸 기울기에서 뺐어요.'),
      fig('roll', '폰 기울기 그래프', null, true))),
    lazyDetails(h('details', { class: 'card scenes' },
      h('summary', {}, '영상 장면 보기'),
      h('p', { class: 'muted' }, '턴 정점·주춤 장면 모음(분홍 선이 4선)과 폰 기울기 보정 확인 그림이에요. 영상 속 사람이 보이니 공유할 때 조심해 주세요.'),
      fig('tiles', '턴 정점과 주춤 장면 모음', null, true),
      fig('roll_check', '폰 기울기 보정 확인 장면', null, true))),
  ];
}

function figure(figs, refresh, name, alt, caption, lazy) {
  if (!figs[name]) return null;
  const img = h('img', { alt, decoding: 'async' });
  let retried = false;
  img.addEventListener('error', async () => {
    // 그림이 없는 영상도 있다(폰 기울기를 못 구한 경우 등). 접힌 칸이 비면 한 줄로 알린다
    const gone = () => {
      const box = img.closest('details');
      img.closest('figure')?.remove();
      if (box && !box.querySelector('figure')) box.append(h('p', { class: 'muted' }, '이 영상에서는 이 그림을 만들지 못했어요.'));
    };
    if (retried) return gone();
    retried = true;
    const fresh = await refresh().catch(() => ({}));
    if (fresh.figures?.[name]) img.src = fresh.figures[name];
    else gone();
    return undefined;
  });
  if (lazy) img.dataset.src = figs[name];
  else img.src = figs[name];
  return h('figure', { class: 'fig' }, h('div', { class: 'paper' }, img), caption ? h('figcaption', {}, caption) : null);
}

// 관절·기울기를 원본 위에 그린 결과 영상. 사람이 보여서 원본처럼 30일 뒤 지워진다(그 뒤 video는 null).
// 점수(s)가 있으면 옆에 장면별 감점 목록을, 영상 아래에 감점 장면 막대를 둔다
function resultVideo(job, m, refresh, s) {
  const url = job.report?.video;
  if (!url) {
    const expired = job.finishedAt && since(job.finishedAt) > 30 * 86400;
    return h('section', { class: 'card' },
      h('h2', {}, '결과 영상'),
      h('p', { class: 'muted' }, expired
        ? '결과 영상은 30일이 지나 지워졌어요. 아래 리포트는 그대로 볼 수 있어요.'
        : '결과 영상을 만들지 못했어요. 아래 리포트는 그대로 볼 수 있어요.'),
      s ? penalties(s, null, m).list : null);
  }
  const portrait = m.height > m.width;
  const video = h('video', { src: url, controls: true, playsinline: true, preload: 'metadata', 'aria-label': '관절과 몸 기울기를 그린 결과 영상' });
  if (m.width > 0 && m.height > 0) video.style.aspectRatio = `${m.width} / ${m.height}`; // 영상을 받기 전에도 자리를 잡아 둔다
  const player = h('div', { class: 'player' }, video);
  const pen = s ? penalties(s, video, m) : null;

  const speeds = h('div', { class: 'speeds', role: 'group', 'aria-label': '재생 속도' }, SPEEDS.map((r) => {
    const b = h('button', { type: 'button', class: 'ghost', 'aria-pressed': String(r === 1) }, `${r}배`);
    b.addEventListener('click', () => {
      video.defaultPlaybackRate = r; // 주소를 새로 받아 다시 불러와도 속도가 남는다
      video.playbackRate = r;
      for (const x of speeds.children) x.setAttribute('aria-pressed', String(x === b));
    });
    return b;
  }));
  const dl = h('button', { type: 'button', class: 'ghost' }, '영상 내려받기');
  dl.addEventListener('click', async () => {
    const fresh = await refresh().catch(() => ({})); // 만료된 주소로 받지 않게 새 주소를 쓴다
    const a = h('a', { href: fresh.video ?? video.currentSrc, download: `ski-result-${(job.finishedAt ?? '').slice(0, 10)}.mp4` });
    document.body.append(a);
    a.click();
    a.remove();
  });
  const tools = h('div', { class: 'video-tools' }, speeds, dl);

  let retriedAt = 0;
  video.addEventListener('error', async () => {
    // 오래 멈춰 뒀다가 다시 재생하면 주소가 만료돼 있다. 새 주소로 보던 곳부터 이어 본다
    if (Date.now() - retriedAt > 60000) {
      retriedAt = Date.now();
      const at = video.currentTime;
      const fresh = await refresh().catch(() => ({}));
      if (fresh.video) {
        video.addEventListener('loadedmetadata', () => { video.currentTime = at; }, { once: true });
        video.src = fresh.video;
        return;
      }
    }
    player.replaceChildren(h('p', { class: 'player-msg' }, '결과 영상을 불러오지 못했어요. 잠시 뒤 새로고침해 주세요.'));
    tools.hidden = true;
    if (pen?.track) pen.track.hidden = true;
    for (const b of pen?.list.querySelectorAll('button.penalty-time') ?? []) b.disabled = true;
  });

  const key = (cls, text) => h('li', {}, h('span', { class: `swatch ${cls}`, 'aria-hidden': 'true' }), text);
  return h('section', { class: `card video-card ${portrait ? 'portrait' : 'landscape'}` },
    h('h2', { class: 'video-head' }, '결과 영상'),
    h('div', { class: 'player-col' }, player, pen?.track),
    h('div', { class: 'video-side' },
      pen?.list,
      tools,
      h('ul', { class: 'legend' },
        key('cyan', '몸 관절'),
        key('orange', '발'),
        key('white', '몸 기울기 선(발목 중심→어깨 중심)'),
        key('pink', '4선(어깨·골반·무릎·발목)')),
      h('p', { class: 'muted small' }, '관절과 몸 기울기를 영상 위에 그렸어요. 왼쪽 위에는 지금 턴과 기울기 값이, 아래 판에는 몸 기울기 흐름과 지금 위치(노란 세로선)가 나와요. 느리게 재생하면 전환과 주춤이 잘 보여요.'),
      h('p', { class: 'muted small' }, '영상 속 사람이 보이니 링크를 공유할 때 조심해 주세요. 결과 영상은 30일 뒤 지워지니 남기려면 내려받아 두세요.')));
}

// ---------- 참고 점수와 장면별 감점(score.json, 워커 scoring.py) ----------

// 기준이 임시라는 것을 점수와 늘 함께 보인다
function scoreBox(s, rules) {
  const n = s.deductions?.length ?? 0;
  const more = h('button', { type: 'button', class: 'link' }, '점수 기준 보기');
  more.addEventListener('click', () => {
    rules.open = true;
    rules.scrollIntoView({ behavior: smooth(), block: 'start' });
  });
  return h('div', { class: `score-box${s.caution ? ' caution' : ''}` },
    h('p', { class: 'score-num' }, h('strong', {}, s.total), h('span', {}, ` / ${s.max}`)),
    h('div', { class: 'score-text' },
      h('p', { class: 'score-label' }, '참고 점수', h('span', { class: 'soft' }, '임시 기준')),
      // 영역 하나는 줄을 나누지 않는다(좁으면 영역 사이에서 줄이 바뀐다)
      h('p', { class: 'score-cats' }, (s.categories ?? []).map((c, i) => [i ? ' · ' : null,
        h('span', {}, `${CATEGORY[c.key] ?? c.name} ${c.lost ? `−${c.lost}` : '0'}`)])),
      h('p', { class: 'score-sub' }, [s.event_label ? `${s.event_label}으로 봤어요` : null, n ? `감점 ${n}곳` : '감점 없음'].filter(Boolean).join(' · ')),
      more),
    s.caution ? h('p', { class: 'score-caution' }, s.caution) : null);
}

// 장면별 감점 목록. video가 있으면 시각을 눌러 그 장면 조금 앞부터 재생하고, 재생 중인 장면을 목록과 막대에 표시한다
function penalties(s, video, m) {
  const items = s.deductions ?? [];
  const canSeek = Boolean(video) && items.some((d) => d.t0 != null);
  const list = h('div', { class: 'penalties' },
    h('h3', {}, '장면별 감점'),
    canSeek ? h('p', { class: 'muted small' }, '시각을 누르면 그 장면 조금 앞부터 재생해요.') : null);
  if (!items.length) {
    list.append(h('p', { class: 'muted' }, '감점된 장면이 없어요.'));
    return { list, track: null };
  }
  const seek = (d) => {
    const go = () => {
      video.currentTime = Math.max(0, d.t0 - LEAD_S);
      video.play().catch(() => {});
    };
    if (video.readyState >= 1) go();
    else video.addEventListener('loadedmetadata', go, { once: true });
    const r = video.getBoundingClientRect();
    if (r.top < 0 || r.bottom > innerHeight) video.scrollIntoView({ behavior: smooth(), block: 'nearest' });
  };
  const rows = items.map((d, i) => {
    const at = d.t0 != null ? `${num(d.t0)}초` : '영상 전체';
    let time = h('span', { class: 'penalty-time' }, at);
    if (canSeek && d.t0 != null) {
      time = h('button', { type: 'button', class: 'penalty-time', 'aria-label': `${at} 장면 재생` }, at);
      time.addEventListener('click', () => seek(d));
    }
    const li = h('li', { class: 'penalty' },
      time,
      h('div', {},
        h('p', { class: 'penalty-title' },
          h('strong', {}, d.title), h('span', { class: 'pts' }, `−${d.points}`), h('span', { class: 'cat' }, CATEGORY[d.category] ?? '')),
        h('p', {}, d.detail),
        d.basis ? h('p', { class: 'basis' }, `기준: ${d.basis}`) : null));
    return { i, d, li };
  });
  list.append(h('ol', { class: 'penalty-list' }, rows.map((r) => r.li)));
  return { list, track: canSeek ? track(rows.filter((r) => r.d.t0 != null), video, m, seek) : null };
}

// 영상 아래 막대: 감점 장면 자리(빨간 칸)와 지금 위치. 재생 중인 장면의 감점을 한 줄로 보이고 목록에서도 표시한다
function track(rows, video, m, seek) {
  const head = h('span', { class: 'track-head', 'aria-hidden': 'true' });
  // 칸은 시각 순서로 둔다(키보드 순서). 겹치면 짧은 칸이 위에 오게 쌓는 순서만 바꾼다
  const marks = rows.map((r) => {
    const end = Math.max(r.d.t1 ?? r.d.t0, r.d.t0);
    const b = h('button', { type: 'button', class: 'track-mark', 'aria-label': `${num(r.d.t0)}초 ${r.d.title} 장면 재생` });
    b.addEventListener('click', () => seek(r.d));
    return { ...r, end, b };
  });
  [...marks].sort((a, b) => (b.end - b.d.t0) - (a.end - a.d.t0)).forEach((x, k) => { x.b.style.zIndex = String(k + 1); });
  const hint = `빨간 칸이 감점 장면이에요(${rows.length}곳). 누르면 그 장면부터 재생해요.`;
  const now = h('p', { class: 'track-now', 'aria-live': 'polite' }, hint);
  const total = () => (Number.isFinite(video.duration) && video.duration > 0 ? video.duration : Number(m.duration_s) || 1);
  // 짧은 장면도 누를 수 있게 칸은 12px보다 좁게 만들지 않는다. 그 대신 영상 끝에 가까운 칸은
  // 막대 밖으로 나가지 않게 왼쪽 자리를 '막대 너비 − 12px'까지만 둔다(끝 칸도 자기 시각을 덮는다)
  const MIN_PX = 12;
  const place = () => {
    const T = total();
    for (const x of marks) {
      const a = Math.min(1, x.d.t0 / T);
      x.b.style.left = `min(${a * 100}%, 100% - ${MIN_PX}px)`;
      x.b.style.width = `max(${MIN_PX}px, ${(Math.min(1, x.end / T) - a) * 100}%)`;
    }
  };
  let shown = null;
  const tick = () => {
    const t = video.currentTime;
    head.style.left = `${Math.min(1, t / total()) * 100}%`;
    const on = marks.filter((x) => t >= x.d.t0 - 0.3 && t <= x.end + 0.3).sort((a, b) => a.d.t0 - b.d.t0);
    const keyNow = on.map((x) => x.i).join();
    if (keyNow === shown) return;
    shown = keyNow;
    for (const x of marks) {
      x.b.classList.toggle('on', on.includes(x));
      x.li.classList.toggle('on', on.includes(x));
    }
    put(now, on.length ? on.flatMap((x, k) => [k ? ' · ' : null, h('strong', {}, `${x.d.title} −${x.d.points}`)]) : hint);
  };
  // 표시는 timeupdate(초당 4번쯤)로 바꾸고, 재생 중에는 화면 프레임마다 위치 선을 부드럽게 옮긴다.
  // 가려진 탭에서는 프레임 콜백이 멈추므로 timeupdate만으로도 맞게 돈다
  let raf = 0;
  const loop = () => {
    tick();
    raf = !video.paused && video.isConnected ? requestAnimationFrame(loop) : 0;
  };
  video.addEventListener('play', () => { if (!raf) raf = requestAnimationFrame(loop); });
  video.addEventListener('timeupdate', tick);
  video.addEventListener('seeked', tick);
  video.addEventListener('loadedmetadata', () => { place(); tick(); });
  place();
  return h('div', { class: 'track' }, h('div', { class: 'track-rail' }, marks.map((x) => x.b), head), now);
}

// ---------- 코치 한마디(coach.json, 워커 coach.py) ----------

// 학교 LLM이 점수·감점을 사람 말로 풀어 쓴 것. 시각·감점은 워커가 감점 목록에서 옮겨 둔 값이라 믿고 쓴다.
// 코치가 꺼졌거나 만들지 못한 작업에는 없다(칸을 빼고 보여 준다)
function coachCard(c, s) {
  if (!c?.summary) return null;
  const seek = (f) => {
    const video = document.querySelector('.player video');
    if (!video || f.t0 == null) return;
    const go = () => {
      video.currentTime = Math.max(0, f.t0 - LEAD_S);
      video.play().catch(() => {});
    };
    if (video.readyState >= 1) go();
    else video.addEventListener('loadedmetadata', go, { once: true });
    video.scrollIntoView({ behavior: smooth(), block: 'center' });
  };
  const focus = (c.focus ?? []).map((f, i) => {
    const at = f.t0 != null ? `${num(f.t0)}초 장면 보기` : null;
    let btn = null;
    if (at) {
      btn = h('button', { type: 'button', class: 'link' }, at);
      btn.addEventListener('click', () => seek(f));
    }
    return h('li', {},
      h('p', { class: 'coach-focus-title' },
        h('span', { class: 'coach-num' }, String(i + 1)),
        h('strong', {}, f.title),
        f.points ? h('span', { class: 'pts' }, `−${f.points}`) : null,
        f.category ? h('span', { class: 'cat' }, CATEGORY[f.category] ?? '') : null),
      f.why ? h('p', {}, f.why) : null,
      f.drill ? h('p', { class: 'coach-drill' }, h('span', { class: 'soft' }, '연습'), f.drill) : null,
      btn);
  });
  return h('section', { class: 'card coach' },
    h('div', { class: 'coach-head' },
      h('h2', {}, '코치 한마디'),
      h('span', { class: 'soft' }, 'AI가 쓴 글')),
    h('p', { class: 'coach-summary' }, c.summary),
    c.strength ? h('p', { class: 'coach-strength' }, h('span', { class: 'soft' }, '잘한 점'), c.strength) : null,
    focus.length ? [h('h3', {}, '다음에 고쳐 볼 것'), h('ol', { class: 'coach-focus' }, focus)] : null,
    h('p', { class: 'muted small' },
      `점수와 감점은 정해진 규칙으로 쟀고, 이 글은 그 결과를 AI(${c.model ?? '학교 LLM'})가 풀어 쓴 거예요. `
      + (s ? '숫자가 다르면 위의 장면별 감점이 맞아요.' : '참고만 해 주세요.')));
}

// 점수는 이렇게 매겼어요: 영역별 배점·감점·본 범위와 규칙 표(scoring.py 상수로 만든 것)
function scoreRules(s) {
  const rules = s.rules ?? [];
  return h('details', { class: 'card score-rules' },
    h('summary', {}, '점수는 이렇게 매겼어요'),
    h('p', { class: 'muted' }, '레벨2 검정 종목설명의 평가 영역(조화, 조종 및 선회, 움직임)에 이 서비스가 재는 값을 이어서 100점에서 깎았어요. 기준값과 배점은 아직 강사와 맞추지 않은 임시 값이라 실제 검정 점수와 다를 수 있어요.'),
    h('ul', { class: 'rule-notes' },
      s.event_label ? h('li', {}, `정점 간격 평균이 ${num(s.short_turn_s)}초보다 짧으면 숏턴, 아니면 롱턴으로 봐요. 이 영상은 ${num(s.half_cycle_mean_s, 2)}초라 ${s.event_label}으로 봤어요.`) : null,
      h('li', {}, '같은 장면(전환 하나, 턴 하나)에서는 영역마다 가장 큰 감점 하나만 세요. 같은 턴에서 함께 보인 것은 이유에만 적어요.'),
      h('li', {}, '재지 못한 값은 깎지 않았어요. 영역마다 본 범위를 함께 적었어요.')),
    (s.categories ?? []).map((c) => h('section', { class: 'rule-group' },
      h('h3', {}, c.name, h('span', {}, `배점 ${c.max} · 이 영상 ${c.lost ? `−${c.lost}` : '감점 없음'} · 본 범위 ${c.checked}`)),
      h('ul', {}, rules.filter((r) => r.category === c.key).map((r) => h('li', {},
        h('p', {}, h('strong', {}, r.name), h('span', { class: 'where' }, r.where)),
        h('p', {}, r.rule),
        h('p', { class: 'basis' }, `근거: ${r.basis}`)))))),
    h('p', { class: 'muted small' }, `기준 버전 ${s.version ?? '–'}`));
}

function lazyDetails(details) {
  details.addEventListener('toggle', () => {
    if (!details.open) return;
    for (const img of details.querySelectorAll('img[data-src]')) {
      img.src = img.dataset.src;
      img.removeAttribute('data-src');
    }
  });
  return details;
}

function quality(q) {
  const [label, desc] = VERDICT[q.verdict] ?? ['확인 못 함', ''];
  const checks = q.checks ?? [];
  const issues = checks.filter((c) => c.level !== 'ok');
  const item = (c) => h('li', { class: c.level }, h('span', { class: 'lvl' }, LEVEL[c.level] ?? c.level), h('span', {}, c.msg));
  return h('section', { class: `card quality ${q.verdict ?? ''}` },
    h('div', { class: 'quality-head' },
      h('span', { class: `badge ${q.verdict ?? ''}` }, `촬영 상태 ${label}`),
      h('p', {}, desc)),
    issues.length ? h('ul', { class: 'checks' }, issues.map(item)) : null,
    checks.length ? h('details', {}, h('summary', {}, '검사 항목 모두 보기'), h('ul', { class: 'checks all' }, checks.map(item))) : null);
}

function stat(label, value, sub, help) {
  return h('div', { class: 'stat' },
    h('p', { class: 'label' }, label),
    h('p', { class: 'value' }, value),
    h('p', { class: 'sub' }, sub),
    h('p', { class: 'help' }, help));
}

function hesitation(list) {
  return h('section', { class: 'card' },
    h('h2', {}, '전환 주춤'),
    h('p', { class: 'muted' }, '전환 중간에 기울기가 0.5초 넘게 거의 그대로면 멈춤, 4° 넘게 반대로 돌아가면 되돌림으로 세요.'),
    list.length
      ? h('ul', { class: 'hes' }, list.map((x) => h('li', {},
        h('span', { class: 'time' }, `${num(x.t)}초`),
        h('span', {}, x.kind === 'stall' ? `멈춤 ${num(x.stall_s)}초` : `되돌림 ${deg(x.back_deg)}`),
        x.turn != null ? h('span', { class: 'muted' }, `${x.turn}번 턴으로 들어갈 때`) : null)))
      : h('p', {}, '전환 중간에 멈추거나 되돌아간 순간이 없었어요.'));
}

function form(f, fig, s) {
  const l = f.parallel_lines_deg ?? {};
  const basis = s
    ? '참고 점수에서는 턴마다 잰 값에 임시 기준을 대서 깎았어요(위의 \'점수는 이렇게 매겼어요\').'
    : '자세 값은 아직 좋고 나쁨의 기준이 없어서 숫자만 보여 드려요.';
  return h('section', { class: 'card' },
    h('h2', {}, '자세'),
    h('p', { class: 'muted' }, `턴 정점부터 다음 전환까지(조종 단계) 턴마다 잰 값의 중앙값이에요. ${f.n_turns ?? 0}개 턴에서 쟀어요. ${basis}`),
    h('dl', { class: 'metrics' },
      metric('4선 평행 오차', deg(f.parallel_dev_deg), `왼쪽 턴 ${deg(f.parallel_dev_L)} · 오른쪽 턴 ${deg(f.parallel_dev_R)}`,
        '어깨·골반·무릎선이 발목선과 이루는 각 중 가장 큰 값이에요. 0°면 네 선이 나란해요.'),
      metric('선별 기울어짐', `어깨 ${signed(l.shoulder)} · 골반 ${signed(l.hip)} · 무릎 ${signed(l.knee)}`, null,
        '+면 그 선의 턴 안쪽 끝이 발목선보다 낮아요. 예를 들어 어깨 +는 안쪽 어깨가 떨어진 자세예요.'),
      metric('상체/다리 기울기 폭', num(f.torso_ratio, 2), `왼쪽 턴 ${num(f.torso_ratio_L, 2)} · 오른쪽 턴 ${num(f.torso_ratio_R, 2)}`,
        '0이면 상체는 그대로 두고 다리만 좌우로 움직이고, 1이면 상체도 다리만큼 기울어요.'),
      metric('스탠스', num(f.stance_ratio, 2), `왼쪽 턴 ${num(f.stance_L, 2)} · 오른쪽 턴 ${num(f.stance_R, 2)}`,
        '두 발목 사이 거리를 두 골반 관절 사이 거리로 나눈 값이에요. 골반 관절이 엉덩이 바깥보다 안쪽에 있어서 힙 너비로 서도 1보다 크게 나와요.')),
    fig('form', '자세 값의 흐름 그래프', '턴마다 자세 값이 어떻게 변했는지 보여 줘요.'));
}

function metric(name, value, sub, help) {
  return h('div', { class: 'metric' },
    h('dt', {}, name),
    h('dd', {}, h('span', { class: 'value' }, value), sub ? h('span', { class: 'sub' }, sub) : null, h('span', { class: 'help' }, help)));
}

function turnTable(turns) {
  if (!turns.length) return null;
  const head = ['번호', '방향', '정점', '최대 기울기', '외향', '4선 평행 오차', '완전한 턴'];
  return h('details', { class: 'card' },
    h('summary', {}, `턴별 기록 (${turns.length}개)`),
    h('div', { class: 'table-wrap' },
      h('table', {},
        h('thead', {}, h('tr', {}, head.map((t) => h('th', { scope: 'col' }, t)))),
        h('tbody', {}, turns.map((t) => h('tr', {},
          h('td', {}, t.idx),
          h('td', {}, t.side === 'L' ? '왼쪽' : t.side === 'R' ? '오른쪽' : '–'),
          h('td', {}, `${num(t.apex_t)}초`),
          h('td', {}, deg(t.peak_incl_deg)),
          h('td', {}, deg(t.angulation_deg)),
          h('td', {}, deg(t.parallel_dev_deg)),
          h('td', {}, t.complete ? '예' : '아니요')))))));
}

function tracking(tr, m, job) {
  const row = (k, v) => h('div', {}, h('dt', {}, k), h('dd', {}, v));
  const stage = job.stageSeconds ?? {};
  return h('details', { class: 'card' },
    h('summary', {}, '추적·영상 정보'),
    h('dl', { class: 'facts-list' },
      row('스키어를 찾은 프레임', pct(tr.detected_ratio)),
      row('관절을 믿을 만한 프레임', pct(tr.pose_ok_ratio)),
      row('스키어 키(중앙값)', `${num(tr.skier_height_px_median, 0)}px`),
      row('가장 길게 이어진 추적', `${num(tr.longest_continuous_s)}초`),
      row('기울기 떨림', deg(tr.incl_jitter_deg)),
      row('추적 상자가 튄 순간', tr.jumps_t?.length ? tr.jumps_t.map((t) => `${num(t)}초`).join(', ') : '없음'),
      row('영상', `${num(m.duration_s)}초 · ${m.width}×${m.height} · ${num(m.fps, 0)}fps · ${m.frames}프레임`),
      // DB(jsonb)가 키 순서를 바꿔서 돌려주므로 처리 순서대로 다시 늘어놓는다
      row('처리 시간', [...Object.keys(STAGES), ...Object.keys(stage)].filter((k, i, all) => k in stage && all.indexOf(k) === i)
        .map((k) => `${STAGES[k] ?? k} ${num(stage[k])}초`).join(' · ') || '–'),
      row('분석 버전', `파이프라인 ${m.pipeline ?? '–'}`)));
}

route();
