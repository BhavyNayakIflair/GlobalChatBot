# Alert Rules & SLOs

Configure Prometheus Alertmanager with the rules below against the API `/metrics` endpoint and Blackbox/HTTP probes on `/readyz`.

## Recommended Prometheus Alert Rules

```yaml
groups:
  - name: global-chatbot
    rules:
      - alert: ApiReadinessDown
        expr: probe_success{job="global-chatbot-readyz"} == 0
        for: 1m
        labels:
          severity: critical
        annotations:
          summary: "Global Chatbot /readyz failed"
          description: "API cannot reach PostgreSQL, Redis, or migrations are outdated."

      - alert: HighApi5xxRate
        expr: |
          sum(rate(gcb_http_requests_total{status=~"5.."}[5m]))
          / clamp_min(sum(rate(gcb_http_requests_total[5m])), 1) > 0.05
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "API 5xx error rate above 5%"

      - alert: HighApiLatencyP95
        expr: histogram_quantile(0.95, sum(rate(gcb_http_request_duration_seconds_bucket[5m])) by (le)) > 2.5
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "API p95 latency above 2.5s"

      - alert: LlmProviderErrorsSpike
        expr: sum(rate(gcb_llm_errors_total[5m])) by (provider) > 0.2
        for: 3m
        labels:
          severity: warning
        annotations:
          summary: "LLM provider errors spiking for {{ $labels.provider }}"

      - alert: BackgroundQueueBacklog
        expr: gcb_job_queue_depth > 100
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Background job queue depth > 100"

      - alert: DeadLetterJobsIncreasing
        expr: increase(gcb_job_executions_total{status="dead_letter"}[15m]) > 3
        for: 1m
        labels:
          severity: warning
        annotations:
          summary: "Dead-letter jobs increasing"

      - alert: IntegrationFailureRateHigh
        expr: |
          sum(rate(gcb_integration_deliveries_total{status="failed"}[15m]))
          / clamp_min(sum(rate(gcb_integration_deliveries_total[15m])), 1) > 0.25
        for: 10m
        labels:
          severity: warning
        annotations:
          summary: "Integration delivery failure rate > 25%"
```

## Uptime Monitoring
- **Liveness**: `GET /healthz` → `200 {"status": "ok"}`
- **Readiness**: `GET /readyz` → `200 {"status": "ready", "checks": {...}}` (or `503` when DB/Redis/migrations fail)
- **Worker liveness**: `GET /api/status` → includes `worker.worker_alive` and `worker.last_seen`
