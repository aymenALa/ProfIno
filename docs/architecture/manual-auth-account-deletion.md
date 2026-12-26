# Manual Supabase Auth-account deletion

ProfIno can delete the authenticated caller's application data through the existing privacy boundary. This includes the profile, communication preferences, roadmap progress, saved resources, conversations and messages, documents, chunks, and private Storage objects supported by the configured repositories.

The current application exposes Supabase Anonymous Auth session creation, lookup, refresh, and sign-out. Permanent-user signup and password sign-in remain the responsibility of the approved Supabase Auth surface; this task does not invent a second credential flow or store credentials in ProfIno browser state.

The Supabase Auth account is deliberately not deleted by the application. Supabase account deletion requires a server-only administrator capability, which ProfIno does not expose. The account workflow therefore returns `application_data_deleted_auth_manual`, signs the caller out, clears the session cookies, and tells an administrator to complete the Auth deletion in the Supabase Dashboard.

## Operational procedure

1. Verify the requester's identity through the approved support or account-management process.
2. Ask the caller to use **Prepare account for manual removal** and confirm that the application reports successful deletion.
3. Verify the bounded privacy summary no longer reports the caller's application records. Do not copy tokens, identifiers, document contents, or personal data into the record.
4. In the linked Supabase Dashboard, open Authentication → Users and manually delete the verified Auth user.
5. Verify the user no longer appears in the Dashboard and record only the completion category and request reference.

For controlled testing, use a dedicated permanent test account, create data only through supported ProfIno APIs, run the confirmed aggregate deletion, verify application-data cleanup and ownership isolation, repeat the deletion for idempotency, and then manually delete the test Auth user in the Dashboard. Never use a real learner account or an anonymous account for this procedure.
