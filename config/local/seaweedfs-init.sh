#!/bin/sh
# 버킷을 만들고, 사람이 보이는 영상 경로(videos/: 원본과 결과 영상)에 30일 보존 기간(TTL)을 건다.
# compose를 다시 올릴 때마다 돌므로 여러 번 돌려도 같은 결과가 나와야 한다.
set -eu
shell() { weed shell -master=s3:9333 -filer=s3:8888; }

if echo "s3.bucket.list" | shell | grep -qw "${S3_BUCKET}"; then
  echo "버킷 ${S3_BUCKET}: 이미 있다"
else
  echo "s3.bucket.create -name ${S3_BUCKET}" | shell
  echo "버킷 ${S3_BUCKET}: 만들었다"
fi
echo "fs.configure -locationPrefix=/buckets/${S3_BUCKET}/videos/ -ttl=30d -apply" | shell > /dev/null
echo "videos/ 보존 기간: 30d"
