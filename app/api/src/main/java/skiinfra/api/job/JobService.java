package skiinfra.api.job;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.OptionalLong;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import skiinfra.api.job.JobDtos.JobResponse;
import skiinfra.api.job.JobDtos.Report;
import skiinfra.api.job.JobDtos.UploadResponse;
import skiinfra.api.storage.Storage;
import skiinfra.api.storage.Storage.PresignedUpload;
import skiinfra.api.storage.StorageProperties;

@Service
public class JobService {

	/** 워커가 results/<작업 ID>/ 에 올리는 그림. roll·roll_check는 폰 기울기를 못 구하면 없다. */
	static final List<String> FIGURES = List.of("inclination", "form", "tiles", "roll", "roll_check");

	private final JobRepository jobs;

	private final Storage storage;

	private final StorageProperties props;

	JobService(JobRepository jobs, Storage storage, StorageProperties props) {
		this.jobs = jobs;
		this.storage = storage;
		this.props = props;
	}

	/** 작업을 만들고 업로드 URL을 준다. 아직 대기열에는 넣지 않는다. */
	UploadResponse createUpload(long sizeBytes) {
		if (sizeBytes > props.maxUploadBytes()) {
			throw new ResponseStatusException(HttpStatusCode.valueOf(413),
					"영상은 " + props.maxUploadBytes() / (1024 * 1024) + "MB 이하만 받는다");
		}
		UUID id = UUID.randomUUID();
		String token = Tokens.newToken();
		String videoKey = "videos/" + id + ".mp4";
		jobs.insertUploading(id, Tokens.hash(token), videoKey, sizeBytes);
		PresignedUpload upload = storage.presignUpload(videoKey, sizeBytes);
		return new UploadResponse(id, token, upload.url(), "PUT", upload.headers(), upload.expiresAt());
	}

	/** 업로드가 끝났는지 저장소에서 확인하고 대기열에 넣는다. 이미 넣은 작업이면 상태만 돌려준다. */
	Job submit(UUID id, String token) {
		Job job = authorized(id, token);
		if (!job.status().equals("uploading")) {
			return job;
		}
		OptionalLong size = storage.size(job.videoKey());
		if (size.isEmpty()) {
			throw new ResponseStatusException(HttpStatus.CONFLICT, "영상 업로드가 아직 끝나지 않았다");
		}
		if (size.getAsLong() != job.sizeBytes()) {
			jobs.markFailed(id, "업로드한 영상 크기가 신청과 다르다");
			throw new ResponseStatusException(HttpStatusCode.valueOf(422), "업로드한 영상 크기가 신청과 다르다");
		}
		jobs.markQueued(id);
		return authorized(id, token);
	}

	/** 상태와, 끝났으면 리포트(분석·점수 JSON, 그림·결과 영상 URL). */
	JobResponse view(UUID id, String token) {
		Job job = authorized(id, token);
		Report report = null;
		if (job.status().equals("done") && job.resultPrefix() != null) {
			String analysis = storage.readText(job.resultPrefix() + "analysis.json").orElse(null);
			Map<String, String> figures = new LinkedHashMap<>();
			FIGURES.forEach(f -> figures.put(f, storage.presignDownload(job.resultPrefix() + f + ".png")));
			String overlay = overlayKey(job.videoKey());
			String video = storage.size(overlay).isPresent() ? storage.presignDownload(overlay) : null;
			String score = storage.readText(job.resultPrefix() + "score.json").orElse(null);
			String coach = storage.readText(job.resultPrefix() + "coach.json").orElse(null);
			report = new Report(analysis, figures, video, score, coach);
		}
		return JobResponse.of(job, report);
	}

	/**
	 * 결과 영상 키: 원본 키의 .mp4를 .overlay.mp4로. 사람이 보이는 영상은 모두 videos/ 아래에 둬서 원본과 함께 30일 뒤
	 * 지워진다. 워커(worker.py overlay_key)와 같은 규칙이다.
	 */
	static String overlayKey(String videoKey) {
		return videoKey.replaceFirst("\\.mp4$", "") + ".overlay.mp4";
	}

	/** 작업이 없거나 토큰이 틀리면 똑같이 404를 준다(작업이 있는지 알려 주지 않는다). */
	private Job authorized(UUID id, String token) {
		return jobs.find(id)
			.filter(job -> Tokens.matches(token, job.tokenHash()))
			.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "작업이 없다"));
	}

}
