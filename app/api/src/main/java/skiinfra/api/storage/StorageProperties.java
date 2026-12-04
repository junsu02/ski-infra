package skiinfra.api.storage;

import java.net.URI;
import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * 객체 저장소(S3 호환) 설정.
 *
 * @param endpoint       API가 직접 부르는 주소 (클러스터·compose 안)
 * @param publicEndpoint 사용자에게 주는 업로드·조회 URL의 주소. 서명에 호스트가 들어가서 따로 둔다
 * @param urlTtl         업로드·조회 URL 유효 시간
 * @param maxUploadBytes 영상 최대 크기
 */
@ConfigurationProperties("storage")
public record StorageProperties(URI endpoint, URI publicEndpoint, String region, String bucket, String accessKey,
		String secretKey, Duration urlTtl, long maxUploadBytes) {
}
