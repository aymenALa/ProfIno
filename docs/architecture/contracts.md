# Shared Domain and API Contracts

## Canonical representation

The canonical contract source is `packages/contracts/schemas/contracts.v1.json`, a language-neutral JSON Schema document using JSON Schema Draft 2020-12. The FastAPI Python adapter lives in `apps/api/app/contracts.py` for the API runtime and tests. Future TypeScript or worker wrappers must be generated from or validated against the canonical JSON Schema rather than defining independent shapes.

The wrappers are intentionally minimal and strict (`extra="forbid"`). They provide typed validation and serialization but do not implement authentication, persistence, authorization decisions, or business workflows.

## Versioning

Contracts are versioned through the schema filename and `$id` (`contracts.v1.json` / `/contracts/v1`). Backward-compatible additions may remain in the current major version. Removing fields, changing meanings, or breaking validation requires a new major contract version. API routes may later expose an API version through `ResponseMetadata.api_version`.

## Identifiers

User, principal, anonymous session, workspace, conversation, document, message, trace, and other durable resource identifiers use UUID-compatible strings. Request IDs remain safe bounded correlation strings for compatibility with the existing `X-Request-ID` behavior; UUIDs are preferred. Provider request IDs are bounded opaque strings because their format is provider-defined.

## Principals and scopes

The principal union represents anonymous, authenticated, service, and administrator/operator actors. It contains only authorization and audit identity fields; it never contains access tokens, provider credentials, or secrets.

`ResourceScope` makes ownership and tenancy explicit:

- `anonymous_session` binds data to an anonymous principal and session;
- `personal_user` binds data to one authenticated user;
- `workspace` binds data to a workspace and may include the acting user;
- `shared_resource` binds a resource to a workspace and optional owner;
- `service_operator` represents a trusted service or operator scope.

`AuthorizationContext` carries the principal, optional resolved identity IDs, role, request ID, and requested action. It is input for future authorization checks, not an authorization engine.

## Errors and response metadata

`ErrorResponse` contains a machine-readable code, safe message, request ID, retryability, optional field errors, optional documentation URL, and optional timestamp. It intentionally has no stack trace, database credentials, provider keys, or filesystem path fields. Strict models reject undeclared secret-like fields.

`ResponseMetadata` reserves request ID, API version, pagination placeholders, warnings, and deprecation information. It does not implement pagination.

The existing `/health` and `/ready` response shapes are represented by `HealthResponse` and `ReadyResponse` without changing their JSON output or status behavior.

## Endpoint usage

Future endpoints should return the shared response/error models, propagate the request ID, and resolve a `Principal` and `ResourceScope` explicitly before accessing resources. Anonymous scopes must remain session-isolated; authenticated personal scopes must remain user-isolated; workspace scopes must include an explicit workspace ID and later membership/role checks.

## Testing and drift prevention

Contract tests live in `tests/contract/`. They validate identifiers, principal and scope serialization, authorization context, safe errors, response metadata, health/readiness compatibility, JSON stability, and canonical schema coverage. Integration tests remain in `tests/integration/`.

Any future TypeScript contract package must consume the canonical JSON Schema or pass equivalent schema compatibility tests. A contract change must update the schema, wrappers, documentation, and contract tests in the same change.
