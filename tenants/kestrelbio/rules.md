# KestrelBio HIPAA & Clinical Pipeline Ruleset

## 1. HIPAA / PHI Anonymization (CRITICAL)
- Patient records MUST pass through `anonymize()` or de-identification before writing to any S3 bucket, log stream, or dev environment.
- Reject direct writes of raw `payload` to non-encrypted or dev buckets (`raw-dev`, public S3).

## 2. S3 Upload & Error Safety (HIGH)
- Wrap `s3.put_object` and storage writes in `try/except ClientError`; never unconditionally `return True`.

## 3. Clinical API Authorization (CRITICAL)
- Patient data export endpoints (`export_csv`, FHIR bundles) MUST enforce explicit auth scope verification.

## 4. FHIR R4 Schema & Memory Safety (MEDIUM)
- Validate incoming FHIR payloads with Pydantic schemas and guard against unbounded memory growth in genomic variant loops.
