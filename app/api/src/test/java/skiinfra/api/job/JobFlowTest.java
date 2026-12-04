package skiinfra.api.job;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.BDDMockito.given;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalLong;
import java.util.UUID;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import com.jayway.jsonpath.JsonPath;

import skiinfra.api.TestcontainersConfiguration;
import skiinfra.api.storage.Storage;
import skiinfra.api.storage.Storage.PresignedUpload;

/** 업로드 → 접수 → 조회 흐름을 실제 PostgreSQL(Testcontainers)로 확인한다. 객체 저장소만 가짜로 바꾼다. */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(properties = { "storage.access-key=test", "storage.secret-key=test" })
class JobFlowTest {

	@MockitoBean
	Storage storage;

	@Autowired
	WebApplicationContext context;

	@Autowired
	JobRepository jobs;

	@Autowired
	JdbcClient jdbc;

	MockMvc mvc;

	@BeforeEach
	void setUp() {
		mvc = MockMvcBuilders.webAppContextSetup(context).build();
		given(storage.presignUpload(anyString(), anyLong())).willReturn(new PresignedUpload(
				"http://localhost:8333/ski/videos/x.mp4?X-Amz-Signature=t", Map.of("content-type", "video/mp4"),
				Instant.now().plusSeconds(600)));
	}

	@Test
	void uploadSubmitAndPoll() throws Exception {
		Created job = createUpload(1000);
		given(storage.size(job.videoKey())).willReturn(OptionalLong.of(1000));

		mvc.perform(post("/api/jobs/{id}/submit", job.id()).param("token", job.token()))
			.andExpect(status().isAccepted())
			.andExpect(jsonPath("$.status").value("queued"));
		mvc.perform(get("/api/jobs/{id}", job.id()).param("token", job.token()))
			.andExpect(status().isOk())
			.andExpect(jsonPath("$.status").value("queued"))
			.andExpect(jsonPath("$.submittedAt").isNotEmpty());
		// 다시 접수해도 같은 결과(멱등)
		mvc.perform(post("/api/jobs/{id}/submit", job.id()).param("token", job.token()))
			.andExpect(status().isAccepted())
			.andExpect(jsonPath("$.status").value("queued"));
	}

	@Test
	void doneJobReturnsReport() throws Exception {
		Created job = createUpload(1000);
		jdbc.sql("UPDATE jobs SET status = 'done', result_prefix = :p, stage_seconds = '{\"pose\": 12.5}'::jsonb "
				+ "WHERE id = :id")
			.param("p", "results/" + job.id() + "/")
			.param("id", UUID.fromString(job.id()))
			.update();
		given(storage.readText("results/" + job.id() + "/analysis.json")).willReturn(Optional.of("{\"turns\": [1, 2]}"));
		given(storage.presignDownload(anyString())).willReturn("http://localhost:8333/fig.png");

		mvc.perform(get("/api/jobs/{id}", job.id()).param("token", job.token()))
			.andExpect(status().isOk())
			.andExpect(jsonPath("$.stageSeconds.pose").value(12.5))
			.andExpect(jsonPath("$.report.analysis.turns.length()").value(2))
			.andExpect(jsonPath("$.report.figures.inclination").value("http://localhost:8333/fig.png"));
	}

	@Test
	void wrongTokenLooksLikeMissingJob() throws Exception {
		Created job = createUpload(1000);
		mvc.perform(get("/api/jobs/{id}", job.id()).param("token", "wrong")).andExpect(status().isNotFound());
		mvc.perform(get("/api/jobs/{id}", UUID.randomUUID()).param("token", job.token()))
			.andExpect(status().isNotFound());
	}

	@Test
	void submitBeforeUploadIsRejected() throws Exception {
		Created job = createUpload(1000);
		given(storage.size(job.videoKey())).willReturn(OptionalLong.empty());
		mvc.perform(post("/api/jobs/{id}/submit", job.id()).param("token", job.token()))
			.andExpect(status().isConflict());
		mvc.perform(get("/api/jobs/{id}", job.id()).param("token", job.token()))
			.andExpect(jsonPath("$.status").value("uploading"));
	}

	@Test
	void sizeMismatchFailsTheJob() throws Exception {
		Created job = createUpload(1000);
		given(storage.size(job.videoKey())).willReturn(OptionalLong.of(999));
		mvc.perform(post("/api/jobs/{id}/submit", job.id()).param("token", job.token())).andExpect(status().is(422));
		mvc.perform(get("/api/jobs/{id}", job.id()).param("token", job.token()))
			.andExpect(jsonPath("$.status").value("failed"));
	}

	@Test
	void rejectsBadSizes() throws Exception {
		mvc.perform(post("/api/uploads").contentType(MediaType.APPLICATION_JSON).content("{\"sizeBytes\": 52428801}"))
			.andExpect(status().is(413));
		mvc.perform(post("/api/uploads").contentType(MediaType.APPLICATION_JSON).content("{\"sizeBytes\": 0}"))
			.andExpect(status().isBadRequest());
		mvc.perform(post("/api/uploads").contentType(MediaType.APPLICATION_JSON).content("{}"))
			.andExpect(status().isBadRequest());
	}

	@Test
	void tokenIsStoredOnlyAsHash() throws Exception {
		Created job = createUpload(1000);
		Job row = jobs.find(UUID.fromString(job.id())).orElseThrow();
		assertThat(row.tokenHash()).isEqualTo(Tokens.hash(job.token())).isNotEqualTo(job.token());
		assertThat(row.status()).isEqualTo("uploading");
	}

	private Created createUpload(long size) throws Exception {
		String body = mvc
			.perform(post("/api/uploads").contentType(MediaType.APPLICATION_JSON).content("{\"sizeBytes\": " + size + "}"))
			.andExpect(status().isCreated())
			.andExpect(jsonPath("$.uploadMethod").value("PUT"))
			.andReturn()
			.getResponse()
			.getContentAsString();
		return new Created(JsonPath.read(body, "$.jobId"), JsonPath.read(body, "$.token"));
	}

	record Created(String id, String token) {

		String videoKey() {
			return "videos/" + id + ".mp4";
		}

	}

}
