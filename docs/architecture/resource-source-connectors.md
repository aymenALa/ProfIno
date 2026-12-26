# Resource source connectors

Phase 3 Task 36 defines a provider-neutral boundary for future official resource retrieval. Connectors are disabled by default and the current implementation uses deterministic fixtures only; it makes no HTTP requests and does not persist external records.

## Safety boundary

Connector input is bounded to subject, learner level, language, free-only mode, search terms, source identifier, and result count. Output requires an HTTPS canonical URL, approved-source validation, explicit free-access evidence, source attribution, bounded text, and an access timestamp. Tracking and affiliate parameters are removed during normalization. Arbitrary URLs, HTTP URLs, credential-bearing URLs, and unsupported hosts are rejected.

The connector states distinguish disabled, configured, unavailable, rate-limited, verified, and failed. A missing free-access evidence record never becomes a free recommendation. Connector output is still subject to the existing Resource Curator and roadmap-resource validation before display.

## Fixtures and future integrations

The fixture normalizers cover the shape boundaries for an official YouTube response, official documentation, a recognized course platform, and a university/open-course source. They accept injected test mappings only; they do not contact those providers. Video embedding is eligible only when the record explicitly allows it and the canonical URL is an approved HTTPS embed URL. A source may support official links without supporting embeds.

Future API keys must remain backend-only and use a dedicated secret boundary. Each official API or permitted link mechanism needs source-specific terms, rate-limit handling, freshness/re-verification, attribution, and free-access verification before activation. Roadmap.sh remains link-only: no scraping, copying, or redistribution is permitted.

## Source capabilities and federated search

Phase 3 Task 39 exposes only safe source capabilities: source identifier, display label, category, configured/enabled/available flags, API-key requirement, and a bounded unavailable reason. It never returns keys, endpoints, workspace identifiers, or provider responses.

The allowlist currently contains YouTube, official documentation, university/open-course resources, and approved learning platforms. YouTube is the only live-capable transport and remains disabled unless its backend-only key and explicit enablement are present. The other categories use disabled deterministic fixtures until an official, permitted contract is verified.

Search accepts an explicit source filter. Without one, only currently available connectors are considered; unavailable connectors are never called. Results are bounded, normalized through the shared safe projection, ordered deterministically, and deduplicated by canonical URL and normalized title. Search is user-initiated only and results are not persisted. Resource progress is unaffected.

## Saved resources

Phase 3 Task 40 stores only the normalized safe projection in the caller-owned `saved_learning_resources` boundary. It does not retain raw provider responses, credentials, prompts, storage paths, or provider identifiers beyond safe display metadata. Canonical URLs must use an approved HTTPS host and verified free-access evidence; duplicates are rejected per caller. Anonymous users cannot save or list resources. The local additive migration defines restrictive authenticated owner RLS and has not been deployed.
