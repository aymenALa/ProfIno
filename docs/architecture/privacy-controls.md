# Learner privacy controls

ProfIno stores caller-owned profile preferences, communication preferences, roadmap progress, saved learning-resource metadata, conversations, and uploaded document records according to the enabled application backends. Shared curriculum roadmaps and public resource definitions are not learner-owned data.

The privacy API exposes a bounded summary and JSON export for authenticated permanent callers. Exports contain safe projections only; credentials, cookies, owner identifiers, storage paths, raw provider responses, and raw document contents are excluded.

Task 44 deletion covers communication preferences, roadmap progress, saved resources, conversations/messages, documents/chunks, Storage objects, and the learner profile through existing caller-scoped services. It requires explicit confirmation, uses deterministic ordering, reports completed and failed categories safely, and does not modify shared curriculum. The profile delete RLS policy is additive and remains local until separately authorized for deployment.

Communication consent remains separate from personalization and is independently revocable. This documentation does not make legal or regulatory guarantees; future retention and account-deletion behavior requires explicit product and privacy review.
