# 웹 화면: 정적 파일(site/)과 nginx 설정. 로컬 compose에서는 브라우저가 여는 단 하나의 입구다.
# 비루트 nginx 이미지(uid 101, 8080 포트)를 쓴다.
FROM nginxinc/nginx-unprivileged:1.30.6-alpine

# 설정 템플릿의 ${WEB_*}와 DNS 서버 주소(NGINX_LOCAL_RESOLVERS, 이미지가 resolv.conf에서 읽는다)만
# 시작할 때 채운다. nginx 변수($host 등)는 그대로 둔다
ENV WEB_API_UPSTREAM=api:8080 \
    WEB_S3_UPSTREAM=s3:8333 \
    WEB_S3_BUCKET=ski \
    NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 \
    NGINX_ENVSUBST_FILTER=^(WEB_|NGINX_LOCAL_RESOLVERS)

COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY site/ /usr/share/nginx/html/

HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
