# Quota and rate-limit foundation

Task 16 adds a provider-neutral quota boundary for future chat, RAG, agent, and
voice routes. Existing health, readiness, session, profile, and frontend
behavior are intentionally not quota-enforced.

## Request versus token quotas

Request quotas count admitted requests in a rolling one-minute window. Token
quotas control a daily token budget through reservations. A caller reserves a
planned amount before work begins, finalizes with the actual amount when work
finishes, or releases an unused reservation on cancellation. Request and token
budgets are separate and have separate remaining/retry metadata.

Quota limits come from `REQUEST_QUOTA_PER_MINUTE` and `TOKEN_QUOTA_PER_DAY`.
They must be positive; invalid limits fail configuration rather than producing
an unlimited mode.

## Identity and isolation

Quota keys derive from the existing request identity boundary. Anonymous callers
are keyed by their anonymous session UUID, so visitors never share a global
guest bucket. Authenticated users are keyed by their stable user UUID. Service,
operator, and administrator principal types have explicit future-compatible key
names. IP addresses are not used as identity or as a quota key.

## Adapter boundary

`QuotaRepository` is the storage port. `InMemoryQuotaRepository` is deterministic
and suitable for tests and single-process development only. A future Redis or
PostgreSQL implementation must make admission, reservation, finalization, and
release atomic and must raise a typed backend-unavailable error on failure.
The service never falls back to unlimited operation.

`require_request_quota` is an opt-in FastAPI dependency for future protected
routes. It uses `get_request_identity` and does not alter existing endpoints.

## Retry and safety

Exceeded quotas expose only safe retry timing and quota metadata. Quota models
reject undeclared fields and contain no tokens, cookies, provider keys, or
authorization headers. Graphify is unrelated to runtime quota enforcement:
Graphify remains a development-time code graph, while quota admission is an
application policy boundary.

## Limitations

The current adapter is process-local, so counters are not shared across worker
processes or instances and are not durable across restarts. Distributed durable
storage and route-specific quota policies are intentionally deferred.
