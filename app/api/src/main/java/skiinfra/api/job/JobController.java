package skiinfra.api.job;

import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import jakarta.validation.Valid;
import skiinfra.api.job.JobDtos.JobResponse;
import skiinfra.api.job.JobDtos.UploadRequest;
import skiinfra.api.job.JobDtos.UploadResponse;

/** docs/SPEC.md 1.2절 API. */
@RestController
@RequestMapping("/api")
class JobController {

	private final JobService service;

	JobController(JobService service) {
		this.service = service;
	}

	@PostMapping("/uploads")
	@ResponseStatus(HttpStatus.CREATED)
	UploadResponse createUpload(@Valid @RequestBody UploadRequest request) {
		return service.createUpload(request.sizeBytes());
	}

	@PostMapping("/jobs/{id}/submit")
	@ResponseStatus(HttpStatus.ACCEPTED)
	JobResponse submit(@PathVariable UUID id, @RequestParam String token) {
		return JobResponse.of(service.submit(id, token), null);
	}

	@GetMapping("/jobs/{id}")
	JobResponse get(@PathVariable UUID id, @RequestParam String token) {
		return service.view(id, token);
	}

}
