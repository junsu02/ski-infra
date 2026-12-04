package skiinfra.api.job;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.Map;
import java.util.UUID;

import com.fasterxml.jackson.annotation.JsonRawValue;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

/** API 요청·응답 형식. */
public final class JobDtos {

	private JobDtos() {
	}

	public record UploadRequest(@NotNull @Positive Long sizeBytes) {
	}

	/** token은 이때 한 번만 준다. 잃어버리면 결과를 볼 수 없다. */
	public record UploadResponse(UUID jobId, String token, String uploadUrl, String uploadMethod,
			Map<String, String> uploadHeaders, Instant expiresAt) {
	}

	public record JobResponse(UUID jobId, String status, int attempts, OffsetDateTime createdAt,
			OffsetDateTime submittedAt, OffsetDateTime startedAt, OffsetDateTime finishedAt, String error,
			@JsonRawValue String stageSeconds, Report report) {

		static JobResponse of(Job job, Report report) {
			return new JobResponse(job.id(), job.status(), job.attempts(), job.createdAt(), job.submittedAt(),
					job.startedAt(), job.finishedAt(), job.error(), job.stageSeconds(), report);
		}

	}

	/** analysis는 워커가 만든 analysis.json을 그대로 싣는다. 그림은 만료 URL이다. */
	public record Report(@JsonRawValue String analysis, Map<String, String> figures) {
	}

}
