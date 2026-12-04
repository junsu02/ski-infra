"""Halpe26 관절 정의. 0~16은 COCO 17점과 같고, 17~25가 머리·목·골반·발 6점이다."""

NAMES = [
    'nose', 'l_eye', 'r_eye', 'l_ear', 'r_ear',
    'l_shoulder', 'r_shoulder', 'l_elbow', 'r_elbow', 'l_wrist', 'r_wrist',
    'l_hip', 'r_hip', 'l_knee', 'r_knee', 'l_ankle', 'r_ankle',
    'head', 'neck', 'hip',
    'l_big_toe', 'r_big_toe', 'l_small_toe', 'r_small_toe', 'l_heel', 'r_heel',
]
I = {n: i for i, n in enumerate(NAMES)}

# 몸 기울기·외향 계산에 쓰는 핵심 관절(어깨·골반·무릎·발목)
CORE = [I[n] for n in ('l_shoulder', 'r_shoulder', 'l_hip', 'r_hip', 'l_knee', 'r_knee', 'l_ankle', 'r_ankle')]
FEET = [I[n] for n in ('l_big_toe', 'r_big_toe', 'l_small_toe', 'r_small_toe', 'l_heel', 'r_heel')]

# 기본자세 4선(KSIA 종목설명 알파인 베이직 포지션 그림의 평행선): 어깨·골반·무릎·발목을 잇는 가로선
LINE_PAIRS = {'shoulder': (I['l_shoulder'], I['r_shoulder']), 'hip': (I['l_hip'], I['r_hip']),
              'knee': (I['l_knee'], I['r_knee']), 'ankle': (I['l_ankle'], I['r_ankle'])}
LINE_KO = {'shoulder': '어깨', 'hip': '골반', 'knee': '무릎', 'ankle': '발목'}

BODY_EDGES = [(5, 6), (5, 7), (7, 9), (6, 8), (8, 10), (5, 11), (6, 12), (11, 12),
              (11, 13), (13, 15), (12, 14), (14, 16)]
FOOT_EDGES = [(15, 24), (15, 20), (15, 22), (16, 25), (16, 21), (16, 23)]
