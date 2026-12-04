# syntax=docker/dockerfile:1
# 접수·조회 API. 배포용 이미지는 linux/amd64로 빌드한다.
#   docker buildx build --platform linux/amd64 -t ski-api:dev app/api
# jar는 플랫폼과 무관해서 빌드 단계는 개발 PC 아키텍처에서 그대로 돈다(에뮬레이션 없이 빠르다).
FROM --platform=$BUILDPLATFORM eclipse-temurin:25-jdk AS build
WORKDIR /src
COPY gradlew settings.gradle build.gradle ./
COPY gradle/ gradle/
RUN --mount=type=cache,target=/root/.gradle ./gradlew --no-daemon -q dependencies > /dev/null
COPY src/ src/
RUN --mount=type=cache,target=/root/.gradle ./gradlew --no-daemon -q bootJar \
 && cp build/libs/api-*.jar /app.jar

FROM eclipse-temurin:25-jre
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /app.jar app.jar
USER app
EXPOSE 8080
# 이 이미지에는 curl·wget이 없어서 bash의 /dev/tcp로 /readyz 응답 첫 줄을 본다(패키지를 더 넣지 않는다).
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s \
  CMD ["bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/8080 && printf 'GET /readyz HTTP/1.1\\r\\nHost: localhost\\r\\nConnection: close\\r\\n\\r\\n' >&3 && head -1 <&3 | grep -q ' 200'"]
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "-jar", "app.jar"]
