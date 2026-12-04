package skiinfra.api.storage;

import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import software.amazon.awssdk.auth.credentials.AwsBasicCredentials;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.core.checksums.RequestChecksumCalculation;
import software.amazon.awssdk.core.checksums.ResponseChecksumValidation;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.S3Configuration;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;

@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(StorageProperties.class)
class StorageConfig {

	@Bean
	S3Client s3Client(StorageProperties p) {
		return S3Client.builder()
			.endpointOverride(p.endpoint())
			.region(Region.of(p.region()))
			.credentialsProvider(credentials(p))
			.forcePathStyle(true)
			// S3 호환 저장소에 맞춰, 필요한 요청에서만 체크섬을 계산·검증한다
			.requestChecksumCalculation(RequestChecksumCalculation.WHEN_REQUIRED)
			.responseChecksumValidation(ResponseChecksumValidation.WHEN_REQUIRED)
			.build();
	}

	@Bean
	S3Presigner s3Presigner(StorageProperties p) {
		return S3Presigner.builder()
			.endpointOverride(p.publicEndpoint())
			.region(Region.of(p.region()))
			.credentialsProvider(credentials(p))
			.serviceConfiguration(S3Configuration.builder().pathStyleAccessEnabled(true).build())
			.build();
	}

	private static StaticCredentialsProvider credentials(StorageProperties p) {
		return StaticCredentialsProvider.create(AwsBasicCredentials.create(p.accessKey(), p.secretKey()));
	}

}
