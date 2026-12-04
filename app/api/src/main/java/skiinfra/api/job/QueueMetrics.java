package skiinfra.api.job;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Tags;

/** 상태별 작업 수를 ski_jobs{status=...} 지표로 낸다. 대기 작업 수는 워커 확장과 시나리오 S2의 기준이다. */
@Component
class QueueMetrics {

	private static final List<String> ACTIVE = List.of("uploading", "queued", "running");

	private final JobRepository jobs;

	private final Map<String, AtomicLong> gauges = new HashMap<>();

	QueueMetrics(JobRepository jobs, MeterRegistry registry) {
		this.jobs = jobs;
		ACTIVE.forEach(status -> gauges.put(status, registry.gauge("ski.jobs", Tags.of("status", status), new AtomicLong())));
	}

	@Scheduled(fixedDelay = 15, timeUnit = TimeUnit.SECONDS)
	void refresh() {
		Map<String, Long> counts = jobs.countActiveByStatus();
		gauges.forEach((status, gauge) -> gauge.set(counts.getOrDefault(status, 0L)));
	}

}
