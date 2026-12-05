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

	/**
	 * analysis와 score는 워커가 만든 analysis.json·score.json(참고 점수와 장면별 감점, 임시 기준)을 그대로 싣는다. 점수가
	 * 생기기 전의 작업이나 점수를 만들지 못한 작업은 score가 null이다. 그림과 video(관절·기울기를 그린 결과 영상)는 만료
	 * URL이다. 결과 영상은 사람이 보여서 원본처럼 30일 뒤 지워진다. 만들지 못했거나 지워졌으면 video는 null이다.
	 * coach는 워커가 학교 LLM으로 만든 coach.json(요약·고칠 점)이다. 코치가 꺼졌거나 만들지 못했으면 null이다.
	 */
	public record Report(@JsonRawValue String analysis, Map<String, String> figures, String video,
			@JsonRawValue String score, @JsonRawValue String coach) {
	}

}
