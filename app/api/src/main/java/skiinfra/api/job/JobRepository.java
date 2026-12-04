package skiinfra.api.job;

import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

@Repository
public class JobRepository {

	private final JdbcClient jdbc;

	JobRepository(JdbcClient jdbc) {
		this.jdbc = jdbc;
	}

	void insertUploading(UUID id, String tokenHash, String videoKey, long sizeBytes) {
		jdbc.sql("INSERT INTO jobs (id, token_hash, status, video_key, size_bytes) "
				+ "VALUES (:id, :tokenHash, 'uploading', :videoKey, :sizeBytes)")
			.param("id", id)
			.param("tokenHash", tokenHash)
			.param("videoKey", videoKey)
			.param("sizeBytes", sizeBytes)
			.update();
	}

	Optional<Job> find(UUID id) {
		return jdbc.sql("SELECT " + Job.COLUMNS + " FROM jobs WHERE id = :id").param("id", id).query(Job.MAPPER).optional();
	}

	/** uploading → queued. 이미 넘어간 작업이면 false. */
	boolean markQueued(UUID id) {
		return jdbc.sql("UPDATE jobs SET status = 'queued', submitted_at = now() WHERE id = :id AND status = 'uploading'")
			.param("id", id)
			.update() == 1;
	}

	void markFailed(UUID id, String error) {
		jdbc.sql("UPDATE jobs SET status = 'failed', finished_at = now(), error = :error WHERE id = :id")
			.param("id", id)
			.param("error", error)
			.update();
	}

	/** 진행 중인 상태(uploading·queued·running)별 작업 수. */
	Map<String, Long> countActiveByStatus() {
		Map<String, Long> counts = new HashMap<>();
		jdbc.sql("SELECT status, count(*) AS n FROM jobs WHERE status IN ('uploading', 'queued', 'running') GROUP BY status")
			.query((rs, rowNum) -> Map.entry(rs.getString("status"), rs.getLong("n")))
			.list()
			.forEach(e -> counts.put(e.getKey(), e.getValue()));
		return counts;
	}

}
