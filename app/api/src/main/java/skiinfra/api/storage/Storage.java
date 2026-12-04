package skiinfra.api.storage;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalLong;

import org.springframework.stereotype.Component;

import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.NoSuchKeyException;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;
import software.amazon.awssdk.services.s3.model.S3Exception;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;
import software.amazon.awssdk.services.s3.presigner.model.PresignedPutObjectRequest;

/** 객체 저장소 접근. 영상은 API를 거치지 않고 만료 URL로 저장소에 직접 오간다. */
@Component
public class Storage {

	public static final String VIDEO_TYPE = "video/mp4";

	private final S3Client s3;

	private final S3Presigner presigner;

	private final StorageProperties props;

	Storage(S3Client s3, S3Presigner presigner, StorageProperties props) {
		this.s3 = s3;
		this.presigner = presigner;
		this.props = props;
	}

	/** 업로드 URL. 크기와 형식이 서명에 들어가서, 신청과 다른 파일은 저장소가 거절한다. */
	public PresignedUpload presignUpload(String key, long sizeBytes) {
		PutObjectRequest put = PutObjectRequest.builder()
			.bucket(props.bucket())
			.key(key)
			.contentType(VIDEO_TYPE)
			.contentLength(sizeBytes)
			.build();
		PresignedPutObjectRequest p = presigner
			.presignPutObject(r -> r.signatureDuration(props.urlTtl()).putObjectRequest(put));
		Map<String, String> headers = new LinkedHashMap<>();
		p.signedHeaders().forEach((name, values) -> {
			if (!name.equalsIgnoreCase("host")) {
				headers.put(name, String.join(",", values));
			}
		});
		return new PresignedUpload(p.url().toString(), headers, p.expiration());
	}

	public String presignDownload(String key) {
		return presigner
			.presignGetObject(r -> r.signatureDuration(props.urlTtl())
				.getObjectRequest(g -> g.bucket(props.bucket()).key(key)))
			.url()
			.toString();
	}

	/** 저장된 객체의 크기. 없으면 비어 있다. */
	public OptionalLong size(String key) {
		try {
			return OptionalLong.of(s3.headObject(r -> r.bucket(props.bucket()).key(key)).contentLength());
		}
		catch (NoSuchKeyException ex) {
			return OptionalLong.empty();
		}
		catch (S3Exception ex) {
			if (ex.statusCode() == 404) {
				return OptionalLong.empty();
			}
			throw ex;
		}
	}

	public Optional<String> readText(String key) {
		try {
			return Optional.of(s3.getObjectAsBytes(r -> r.bucket(props.bucket()).key(key)).asUtf8String());
		}
		catch (NoSuchKeyException ex) {
			return Optional.empty();
		}
	}

	public record PresignedUpload(String url, Map<String, String> headers, Instant expiresAt) {
	}

}
