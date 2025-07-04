# Security Policy

## Supported versions

perf-doctor is pre-1.0; only the latest released version is supported with
security fixes.

## Reporting a vulnerability

Please report security issues privately to alasdair.thichonov@outlook.com
rather than opening a public issue. Include a description of the issue,
steps to reproduce, and the impact you believe it has. We aim to
acknowledge reports within a few days.

## Scope notes specific to this project

- **AI provider credentials**: `ai.api_key_env` in a project config names
  an environment variable; perf-doctor never writes API keys to disk or
  into stored experiments. If you find a code path where a key ends up in
  an experiment manifest, report, or log, treat it as a security bug.
- **Prometheus/AI endpoints**: perf-doctor makes outbound HTTP requests to
  the `prometheus.base_url` and `ai.base_url` your config specifies. It
  does not validate or sandbox these beyond standard HTTPS/TLS handling
  from `httpx`; point them at endpoints you trust.
- perf-doctor does not execute arbitrary code from load-test files, config
  files, or AI responses. AI output is parsed as data (JSON into Pydantic
  models), never evaluated or executed.
