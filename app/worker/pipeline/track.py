"""영상에서 스키어 한 명을 따라가며 프레임별 관절 26개(Halpe26)를 뽑는다 → pose.npz

- 검출: YOLOX(HumanArt 학습). 직전 위치 주변을 잘라 확대한 뒤 가벼운 tiny 모델로 찾고,
  놓치면 화면을 겹치는 정사각형 3조각으로 나눠 m 모델로 다시 찾는다(작은 스키어 대응).
- 고르기: 예측 위치와의 거리, 키 변화, 옷 색 히스토그램으로 다른 사람으로 넘어가는 것을 막는다.
- 포즈: RTMPose-m Halpe26 = COCO 17점 + 머리·목·골반 + 발 6점.
- 처음 NO_SKIER_S초 동안 스키어를 한 번도 못 찾으면 NoSkierError로 멈춘다. 놓친 동안은 비싼 3조각 재검색이
  계속 돌아서, 사람이 없는 영상을 끝까지 돌리면 결과 없이 시간만 오래 걸린다.
- 전부 rtmlib + ONNX Runtime(Apache-2.0). Ultralytics(AGPL-3.0) 코드는 쓰지 않는다.
"""
from __future__ import annotations

import time

import cv2
import numpy as np
import onnxruntime as ort
from rtmlib import YOLOX, RTMPose, BodyWithFeet
from rtmlib.tools.file import download_checkpoint

from .kpts import CORE, NAMES

MODELS = {
    'det_fast': BodyWithFeet.MODE['lightweight'],  # yolox-tiny 416
    'det_full': BodyWithFeet.MODE['balanced'],     # yolox-m 640
    'pose': BodyWithFeet.MODE['balanced'],         # rtmpose-m halpe26 256x192
}
NO_SKIER_S = 2.0  # 뒤에서 따라 찍은 영상은 처음부터 스키어가 보인다


class NoSkierError(RuntimeError):
    """영상 앞부분(또는 영상 전체)에서 스키어를 한 번도 찾지 못했다."""


def _session(url: str, provider: str, threads: int = 4) -> ort.InferenceSession:
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.log_severity_level = 3
    return ort.InferenceSession(download_checkpoint(url), sess_options=so, providers=[provider])


class Detector:
    """rtmlib YOLOX의 전처리를 쓰되, 점수까지 돌려준다(rtmlib은 상자만 준다)."""

    def __init__(self, cfg: dict):
        self.m = YOLOX(cfg['det'], model_input_size=cfg['det_input_size'], backend='onnxruntime', device='cpu')
        self.m.session = _session(cfg['det'], 'CPUExecutionProvider')  # NMS가 든 모델이라 CoreML은 안 된다

    def __call__(self, img: np.ndarray, thr: float) -> tuple[np.ndarray, np.ndarray]:
        x, ratio = self.m.preprocess(img)
        dets, labels = self.m.inference(x)[:2]
        d, lab = np.asarray(dets)[0], np.asarray(labels)[0]
        keep = (lab == 0) & (d[:, 4] >= thr)
        return d[keep, :4] / ratio, d[keep, 4]


class Pose:
    def __init__(self, cfg: dict, provider: str):
        self.m = RTMPose(cfg['pose'], model_input_size=cfg['pose_input_size'], to_openpose=False,
                         backend='onnxruntime', device='cpu')
        try:
            self.m.session = _session(cfg['pose'], provider)
            self.provider = provider
        except Exception:  # CoreML을 못 쓰는 환경이면 CPU로
            self.m.session = _session(cfg['pose'], 'CPUExecutionProvider')
            self.provider = 'CPUExecutionProvider'

    def __call__(self, img: np.ndarray, box: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        k, s = self.m(img, bboxes=[box])
        return k[0], s[0]


def _centers(b: np.ndarray) -> np.ndarray:
    return (b[..., :2] + b[..., 2:4]) / 2


def _nms(b: np.ndarray, s: np.ndarray, thr: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
    order, keep = np.argsort(-s), []
    area = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    while len(order):
        i, rest = order[0], order[1:]
        keep.append(i)
        iw = np.clip(np.minimum(b[i, 2], b[rest, 2]) - np.maximum(b[i, 0], b[rest, 0]), 0, None)
        ih = np.clip(np.minimum(b[i, 3], b[rest, 3]) - np.maximum(b[i, 1], b[rest, 1]), 0, None)
        inter = iw * ih
        order = rest[inter / (area[i] + area[rest] - inter + 1e-9) < thr]
    return b[keep], s[keep]


def _hist(img: np.ndarray, box: np.ndarray):
    """상자 안쪽(배경이 덜 섞인 몸통 쪽)의 HSV 히스토그램."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    xa, xb = int(max(x0 + 0.2 * w, 0)), int(min(x1 - 0.2 * w, img.shape[1]))
    ya, yb = int(max(y0 + 0.1 * h, 0)), int(min(y1 - 0.3 * h, img.shape[0]))
    if xb - xa < 2 or yb - ya < 2:
        return None
    hsv = cv2.cvtColor(img[ya:yb, xa:xb], cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256])
    return cv2.normalize(hist, hist, alpha=1, norm_type=cv2.NORM_L1)


def _app_dist(ref, img, boxes) -> np.ndarray:
    if ref is None:
        return np.zeros(len(boxes))
    out = []
    for b in boxes:
        h = _hist(img, b)
        out.append(1.0 if h is None else cv2.compareHist(ref, h, cv2.HISTCMP_BHATTACHARYYA))
    return np.array(out)


def _pick(boxes, scores, img, pred_c, h_ref, hist_ref, miss):
    """후보 중 추적 중인 스키어를 고른다. 없으면 None."""
    if len(boxes) == 0:
        return None
    c, h = _centers(boxes), boxes[:, 3] - boxes[:, 1]
    app = _app_dist(hist_ref, img, boxes)
    if pred_c is None:
        W = img.shape[1]
        centr = np.exp(-((c[:, 0] - W / 2) / (0.35 * W)) ** 2)
        if h_ref is None:  # 영상 첫 프레임: 크고 확실하고 화면 가운데에 가까운 사람
            return int(np.argmax(scores * h * centr))
        # 오래 놓친 뒤: 옷 색과 키가 닮은 사람만. 크기로 고르면 앞을 지나는 다른 사람을 잡는다
        rs = np.abs(np.log(h / h_ref))
        ok = (app < 0.5) & (rs < np.log(1.8))
        if not ok.any():
            return None
        score = np.where(ok, scores * centr * np.exp(-rs / 0.3) * np.exp(-app / 0.15), -1)
        return int(np.argmax(score))
    d = np.hypot(*(c - pred_c).T) / max(h_ref, 20.0)  # 몸 키 단위 거리
    rs = np.abs(np.log(h / h_ref))                    # 키 변화
    ok = (d < 1.2 + 0.25 * miss) & (rs < np.log(1.6))
    if not ok.any():
        return None
    cost = np.where(ok, d + 2.0 * rs + 2.0 * app - scores, np.inf)
    return int(np.argmin(cost))


def _kpt_box(kp: np.ndarray, ks: np.ndarray, thr: float = 0.3):
    """믿을 만한 관절들을 감싸는 상자(머리끝~발). 검출 상자보다 덜 흔들려 추적 기준으로 쓴다."""
    sel = ks >= thr
    if sel.sum() < 6:
        return None
    x, y = kp[sel, 0], kp[sel, 1]
    w, h = x.max() - x.min(), y.max() - y.min()
    if h < 8:
        return None
    return np.array([x.min() - 0.15 * w - 2, y.min() - 0.12 * h - 2, x.max() + 0.15 * w + 2, y.max() + 0.05 * h + 2])


def _detect_tiles(det: Detector, img: np.ndarray, thr: float = 0.3):
    H, W = img.shape[:2]
    s = min(W, H)
    offs = ([(0, int(y)) for y in np.linspace(0, H - s, 3)] if H > W else
            [(int(x), 0) for x in np.linspace(0, W - s, 3)])
    B, S = [], []
    for ox, oy in offs:
        b, sc = det(img[oy:oy + s, ox:ox + s], thr)
        B.append(b + [ox, oy, ox, oy])
        S.append(sc)
    return _nms(np.concatenate(B), np.concatenate(S))


def track(video: str, pose_provider: str = 'CoreMLExecutionProvider', log=None) -> dict:
    log = log or (lambda m: print(m, flush=True))
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    N = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) + 5
    if not cap.isOpened() or fps <= 0 or W <= 0:
        raise RuntimeError(f'영상을 열 수 없다: {video} (파일 이름·경로·형식을 확인)')
    det_fast, det_full = Detector(MODELS['det_fast']), Detector(MODELS['det_full'])
    pose = Pose(MODELS['pose'], pose_provider)

    K = np.full((N, len(NAMES), 3), np.nan)
    BOX = np.full((N, 4), np.nan)   # 추적 상자 = 관절 범위 상자(없으면 검출 상자)
    DBOX = np.full((N, 4), np.nan)  # 검출기가 낸 상자
    DCONF = np.full(N, np.nan)
    SRC = np.zeros(N, np.int8)  # 1=주변 확대 검출, 2=전체 화면 재검색
    box, vel, h_ref, hist_ref, miss = None, np.zeros(2), None, None, 0
    lost_after = int(round(1.0 * fps))  # 1초 넘게 놓치면 위치 예측 없이 다시 찾는다
    give_up = int(round(NO_SKIER_S * fps))
    t0, i = time.time(), 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        if h_ref is None and i >= give_up:  # h_ref는 처음 찾았을 때 생긴다
            cap.release()
            raise NoSkierError(f'처음 {NO_SKIER_S:g}초 동안 스키어를 찾지 못했다')
        got, pred_c = None, None
        if box is not None:
            pred_c = _centers(box) + vel * (miss + 1)
            s = int(min(max(4 * h_ref, 220), W, H))
            x0 = int(np.clip(pred_c[0] - s / 2, 0, W - s))
            y0 = int(np.clip(pred_c[1] - s / 2, 0, H - s))
            b, sc = det_fast(f[y0:y0 + s, x0:x0 + s], 0.25)
            b = b + [x0, y0, x0, y0]
            j = _pick(b, sc, f, pred_c, h_ref, hist_ref, miss)
            if j is not None:
                got, SRC[i] = (b[j], sc[j]), 1
        if got is None and miss % 6 == 0:  # 전체 재검색은 느리니 놓친 동안 0.25초마다
            b, sc = _detect_tiles(det_full, f)
            j = _pick(b, sc, f, pred_c if box is not None else None, h_ref, hist_ref, miss)
            if j is not None:
                got, SRC[i] = (b[j], sc[j]), 2
        if got is not None:
            nb, conf = got
            pb = nb
            if box is not None and miss == 0:  # 검출 상자가 몸 일부만 잡아도 관절이 다 들어오게 직전 상자와 합친다
                prev = box + np.r_[vel, vel]
                pb = np.r_[np.minimum(nb[:2], prev[:2]), np.maximum(nb[2:], prev[2:])]
            kp, ks = pose(f, pb)
            if np.mean(ks[CORE]) < 0.25:  # 관절이 안 잡히면(사람이 아니거나 너무 흐림) 놓친 것으로 본다
                got = None
        if got is not None:
            tb = _kpt_box(kp, ks)
            tb = nb if tb is None else tb
            if box is not None and miss == 0:
                vel = 0.6 * vel + 0.4 * (_centers(tb) - _centers(box))
            else:
                vel = np.zeros(2)
            box, hh = tb, tb[3] - tb[1]
            h_ref = hh if h_ref is None else 0.85 * h_ref + 0.15 * hh
            hs = _hist(f, tb)
            if hs is not None:
                hist_ref = hs if hist_ref is None else cv2.addWeighted(hist_ref, 0.9, hs, 0.1, 0)
            K[i, :, :2], K[i, :, 2], BOX[i], DBOX[i], DCONF[i] = kp, ks, tb, nb, conf
            miss = 0
        else:
            miss += 1
            if miss > lost_after:
                box, vel = None, np.zeros(2)
        i += 1
        if i % 120 == 0:
            log(f'  {i} 프레임 ({i / fps:.0f}초), 검출 {np.isfinite(BOX[:i, 0]).mean():.0%}, {time.time() - t0:.0f}초 경과')
    cap.release()
    if h_ref is None:  # NO_SKIER_S보다 짧은 영상
        raise NoSkierError('영상에서 스키어를 찾지 못했다')
    return dict(K=K[:i], BOX=BOX[:i], DBOX=DBOX[:i], DCONF=DCONF[:i], SRC=SRC[:i], fps=fps, W=W, H=H,
                names=np.array(NAMES), pose_provider=pose.provider, seconds=time.time() - t0)
