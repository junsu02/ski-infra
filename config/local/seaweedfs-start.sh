#!/bin/sh
# 로컬용 SeaweedFS: master·volume·filer·S3 게이트웨이를 한 프로세스로 띄운다.
# 접근 키는 환경 변수에서 받아 설정 파일을 컨테이너 안에서만 만든다(키를 저장소에 두지 않는다).
# 앱 계정은 ski 버킷 읽기·쓰기·목록만 할 수 있다. 버킷 생성은 s3-init이 weed shell로 한다.
set -eu
umask 077
cat > /tmp/s3.json <<EOF
{
  "identities": [
    {
      "name": "app",
      "credentials": [{ "accessKey": "${S3_ACCESS_KEY}", "secretKey": "${S3_SECRET_KEY}" }],
      "actions": ["Read:${S3_BUCKET}", "Write:${S3_BUCKET}", "List:${S3_BUCKET}"]
    }
  ]
}
EOF
exec weed server -dir=/data -volume.max=0 -master.volumeSizeLimitMB=1024 \
  -filer -s3 -s3.port=8333 -s3.config=/tmp/s3.json
