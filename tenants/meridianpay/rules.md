# MeridianPay PCI-DSS & Ledger Compliance Ruleset

## 1. PCI-DSS PAN / PII Log Protection (CRITICAL)
- Never log raw card numbers (`cardNum`, `pan`, `cvv`, `ssn`) to stdout, files, or telemetry sinks.
- Require tokenized `card_id` or masked last-4 format in all log statements.

## 2. Double-Spend & Transaction Atomicity (CRITICAL)
- Balance checks and debits MUST execute inside a serializable transaction (`BeginSerialTx` / `SELECT ... FOR UPDATE`).
- Never separate `GetBalance` and `Debit` outside a transactional lock.

## 3. Webhook Signature Verification (CRITICAL)
- Incoming payment provider webhooks (Stripe, Adyen, SEPA) MUST verify HMAC signatures before processing payloads.

## 4. Idempotency Enforcement (HIGH)
- Every money-movement endpoint or transfer function must accept and enforce an `idempotency_key` to prevent duplicate debits on retries.
