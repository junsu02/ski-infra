# syntax=docker/dockerfile:1
# 분석 워커. 배포용 이미지는 linux/amd64로 빌드한다(개발 PC가 Apple Silicon이다).
#   docker buildx build --platform linux/amd64 -t ski-worker:dev app/worker
FROM python:3.14-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLBACKEND=Agg

# 그림·결과 영상의 한글 글꼴(figures.py·render.py가 NanumGothic을 찾는다)과
# 결과 영상 인코더(render.py가 ffmpeg를 따로 실행해 libx264로 만든다. 브라우저가 바로 재생한다)
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-nanum ffmpeg \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 app
WORKDIR /app

COPY requirements.txt requirements-nodeps.txt ./
RUN pip install -r requirements.txt \
 && pip install --no-deps -r requirements-nodeps.txt

USER app
COPY --chown=app:app pipeline/ pipeline/
COPY --chown=app:app fetch_models.py ./
# 모델(ONNX 3개, 약 170MB)을 이미지에 넣고, matplotlib 글꼴 캐시도 미리 만든다.
RUN python fetch_models.py \
 && python -c "import matplotlib.font_manager"

COPY --chown=app:app worker.py scoring.py coach.py ./
EXPOSE 9100
HEALTHCHECK --interval=30s --timeout=5s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9100/metrics', timeout=3)" || exit 1
CMD ["python", "worker.py"]
