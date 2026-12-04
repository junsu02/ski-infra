"""이미지를 만들 때 파이프라인이 쓰는 ONNX 모델 3개를 미리 받아 둔다.

워커가 뜰 때마다 모델(약 170MB)을 받으면 확장이 느려지고 외부 다운로드에 의존하게 된다.
받는 곳은 rtmlib 기본값(openmmlab 공식 배포 주소)이고, ~/.cache/rtmlib 에 저장된다.
"""
from rtmlib.tools.file import download_checkpoint

from pipeline.track import MODELS

for url in (MODELS['det_fast']['det'], MODELS['det_full']['det'], MODELS['pose']['pose']):
    print(download_checkpoint(url), flush=True)
