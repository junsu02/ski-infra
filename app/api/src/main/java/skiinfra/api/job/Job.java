package skiinfra.api.job;

import java.time.OffsetDateTime;
import java.util.UUID;

import org.springframework.jdbc.core.RowMapper;

/** jobs 테이블 한 행. */
public record Job(UUID id, String tokenHash, String status, String videoKey, long sizeBytes, String videoSha256,
		int attempts, String workerId, OffsetDateTime createdAt, OffsetDateTime submittedAt, OffsetDateTime startedAt,
		OffsetDateTime finishedAt, String error, String resultPrefix, String stageSeconds) {

	static final String COLUMNS = "id, token_hash, status, video_key, size_bytes, video_sha256, attempts, worker_id, "
			+ "created_at, submitted_at, started_at, finished_at, error, result_prefix, stage_seconds";

	static final RowMapper<Job> MAPPER = (rs, rowNum) -> new Job(rs.getObject("id", UUID.class),
			rs.getString("token_hash"), rs.getString("status"), rs.getString("video_key"), rs.getLong("size_bytes"),
			rs.getString("video_sha256"), rs.getInt("attempts"), rs.getString("worker_id"),
			rs.getObject("created_at", OffsetDateTime.class), rs.getObject("submitted_at", OffsetDateTime.class),
			rs.getObject("started_at", OffsetDateTime.class), rs.getObject("finished_at", OffsetDateTime.class),
			rs.getString("error"), rs.getString("result_prefix"), rs.getString("stage_seconds"));

}
