# Communication preferences

ProfIno communication preferences are separate from the learner profile. Profile data personalizes learning experiences; communication preferences are explicit consent choices for optional newsletters and educational or product updates.

All choices default to opted out. A learner must opt in explicitly and can revoke consent at any time. ProfIno does not sell learner data, and this feature does not send email or contact an email provider. Future delivery requires a separately approved provider, caller-scoped delivery data, and a clear unsubscribe mechanism.

The record is private to the authenticated caller. Anonymous sessions cannot persist or read communication preferences. The API returns only the bounded preference projection; it never returns owner identifiers, contact information, provider data, credentials, or raw errors.

Deletion removes the preference record. Retention and deletion details for any future delivery system must be defined and approved with that provider; this document does not make legal retention guarantees.
