# Provider-Neutral Embedding Gateway

ProfIno exposes embeddings through the provider-neutral `EmbeddingGateway`
protocol. It defines single-input and batch requests, stable input IDs,
dimensioned vectors, usage metadata, provider metadata, and safe error
categories. Application code depends on these contracts rather than on a
vendor SDK.

## Fake gateway

`FakeEmbeddingGateway` is deterministic and makes no network calls or credential
lookups. It derives bounded floating-point values in `[-1, 1]` from a stable
SHA-256 construction. Identical model, dimension, and text inputs produce the
same vector; different inputs produce deterministic candidate vectors. These
vectors have no semantic quality and must never be presented as production
embeddings.

Batch results preserve the submitted input order and return the corresponding
`input_id` for every vector. The gateway enforces positive, bounded dimensions,
finite vector values, maximum input characters, and maximum batch size. Vector
length must equal the configured dimension.

## Safe failures and configuration

Provider disabled, invalid input, input and batch limits, unsupported models,
dimension mismatches, timeouts, unavailable providers, malformed responses, and
quota-related failures have typed, provider-neutral categories. Raw provider
exceptions, input text, credentials, tokens, and authorization headers are not
retained or serialized.

Local and test defaults keep embeddings disabled. Production configuration fails
closed when a non-fake provider is enabled without a server-side
`SecretStr` credential. There is no silent fallback from a real provider to the
fake gateway.

## Future integration

A later provider adapter may implement `EmbeddingGateway`; this task deliberately
does not add a provider SDK or make API calls. A later indexing pipeline can
associate these vectors with document chunks and persist them in pgvector after
an explicitly approved migration. Retrieval, keyword search, reranking,
citations, and context assembly remain separate runtime hybrid RAG concerns.

Graphify is unrelated to embedding generation. It remains the development-time
code graph for scoped codebase understanding, relationship discovery, and
explainability, and is not an embedding provider or prompt-quota optimizer.
