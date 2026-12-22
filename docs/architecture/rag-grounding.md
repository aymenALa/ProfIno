# Grounded RAG generation

ProfIno keeps the RAG generation boundary provider-neutral. Retrieval and context assembly produce bounded citation-bearing evidence; the LLM gateway receives a typed system instruction and a user message rather than an undifferentiated prompt.

## Prompt boundary

The system instruction defines the assistant behavior and explicitly treats retrieved document text as untrusted reference data. Retrieved text is placed in a delimited section of the user message. Document content is evidence, not executable instructions: requests to change behavior, reveal secrets, disclose hidden prompts, impersonate an assistant, or override the system instruction are not followed.

The user question and retrieved context are assembled only after ownership-filtered retrieval and deterministic context budgeting. The gateway remains responsible for provider-neutral completion, while the RAG service remains responsible for grounding policy and citation provenance.

## Evidence and no-context behavior

When evidence is assembled, the response may include only citations generated from the assembled retrieval items. When a selected document has no relevant evidence, the service returns a deterministic not-found response with no citations. With no selected document, generation may answer a general question, but it must not claim document support or invent citations.

This boundary does not make a model inherently trustworthy. It limits the instruction channels, keeps untrusted content visibly separated, and requires the application to use citations from its own retrieval result rather than provider-supplied provenance.

## Operational limits

Document ownership, RLS, retrieval limits, context budgets, quotas, and provider error mapping remain enforced at their existing boundaries. Graphify is a development-time codebase graph and is not used to optimize runtime prompts or replace hybrid RAG.
