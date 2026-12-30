# CommitGuard Security & Quality Ruleset

## 1. SQL Injection & Query Safety (CRITICAL)
- Reject any string interpolation (`f"..."`, `.format()`, `%`, `+`) inside SQL queries (`SELECT`, `INSERT`, `UPDATE`, `DELETE`).
- Require parameterized placeholders (`?`, `%s`, `:param`) or ORM bindings.

## 2. Authentication & Session Integrity (CRITICAL)
- Never remove password, token, or signature verification checks (`verify_signature=False`, removing `and pwd`, skipping JWT validation).
- All privileged routes must enforce authentication before querying database records.

## 3. Error Handling & External Calls (HIGH)
- Network calls (Stripe, HTTP clients, DB connections) must specify timeouts and handle transient exceptions cleanly.
- Never silently swallow exceptions or return success unconditionally.

## 4. Test Coverage & Signal Discipline (MEDIUM)
- Changes to authentication, billing, or session logic require corresponding unit/regression test cases.
- Suppress cosmetic style nitpicks (variable naming, helper length, formatting) to keep false-alarm rates below 5%.
