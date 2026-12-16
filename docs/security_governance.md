# Security & Governance Specification

## 1. Data Classification

| Class | Examples | Handling |
|---|---|---|
| Billing | CUR rows, costs, commitments | Confidential financial data; read-only, aggregated in the UI |
| Utilization | CPU/memory/latency per resource | Internal; no customer content |
| AI metadata | token counts, model IDs, latency, retry counts, hashes | Internal; **no prompt or completion content** |
| Decisions | owner identity, notes, accepted/rejected state | Governance record; append-only audit |
| Secrets | DB URL, hash salt, AWS read-only credentials | Environment only; never committed or logged |

## 2. Privacy: Prompt Redaction by Construction

The strongest privacy control is a schema that cannot hold prompt text.

- **Forbidden columns:** `prompt_text`, `completion_text`, `messages`, `body`, `content`. `backend/tests/test_privacy.py` introspects every DuckDB table and SQLAlchemy model and fails if any such column exists.
- **Hashing at the edge:** the AI Gateway computes `prompt_hash` and `prompt_prefix_hash` before any log leaves the gateway. The engine receives only hashes.
- **Salted hashes:** `sha256(PROMPT_HASH_SALT + "\x1f" + normalized_text)[:16]`. The salt is per-deployment, so hashes cannot be rainbow-tabled across customers.
- **Truncation is intentional:** 16 hex chars (64 bits) is enough to group repeats inside one deployment and too short to serve as a content fingerprint across deployments.
- **Sampled prompt hashes for shadow eval:** recommendations may carry up to 10 `prompt_hash` values so a human can retrieve the corresponding prompt from the gateway's own governed store. The FinOps database still holds no text.
- **Logs:** request/response logging is off by default. If enabled, only method, path, status, duration, and `run_id` are logged — never bodies.

## 3. Least-Privilege Access (Production AWS Model)

The prototype reads local files. The production deployment must use these minimum permissions:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadCurExport",
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:ListBucket"],
      "Resource": [
        "arn:aws:s3:::xyz-cur-export",
        "arn:aws:s3:::xyz-cur-export/*"
      ]
    },
    {
      "Sid": "ReadGatewayLogs",
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:ListBucket"],
      "Resource": [
        "arn:aws:s3:::xyz-ai-gateway-logs",
        "arn:aws:s3:::xyz-ai-gateway-logs/*"
      ]
    },
    {
      "Sid": "DescribeForValidationOnly",
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeInstances",
        "ec2:DescribeInstanceTypes",
        "rds:DescribeDBInstances",
        "savingsplans:DescribeSavingsPlans",
        "ce:GetCostAndUsage"
      ],
      "Resource": "*"
    },
    {
      "Sid": "DenyAnyMutation",
      "Effect": "Deny",
      "Action": [
        "ec2:TerminateInstances",
        "ec2:StopInstances",
        "ec2:ModifyInstanceAttribute",
        "rds:ModifyDBInstance",
        "rds:DeleteDBInstance",
        "savingsplans:CreateSavingsPlan",
        "bedrock:*"
      ],
      "Resource": "*"
    }
  ]
}
```

The explicit `Deny` is deliberate: it survives a future policy attachment that accidentally grants write access.

## 4. Advisory-Only Execution Model

- The recommendation engine never calls a mutating AWS API.
- Accepting a recommendation writes an **approved change record**: recommendation ID, owner, note, timestamp, and a snapshot of the recommendation at decision time.
- Production roadmap (not built): acceptance opens a Terraform pull request against the owning service's repository, requiring normal code review and CI. See `roadmap.md` Phase 3 and ADR-006.
- This is a product decision as much as a security one: a FinOps tool that can terminate an instance without review is a liability, and engineering teams will not grant it credentials.

## 5. API Security

| Control | Implementation |
|---|---|
| Input validation | Pydantic models with enums for `decision`, `category`, `status`, `impact`; `note` max 500 chars; `owner` max 64 chars |
| SQL injection | All detector SQL is static text over named marts; any user-supplied filter is passed as a bound parameter, never interpolated |
| Path traversal | `DATA_DIR` is resolved and validated to stay under the configured root; request bodies cannot supply file paths |
| CORS | Explicit allowlist from `CORS_ORIGINS`; no wildcard |
| Error leakage | 500 responses return a generic `detail`; stack traces go to server logs only |
| Rate limiting | Prototype: single-process, no limit. Production: 60 req/min per client on `/ingest/run`, 600 req/min elsewhere |
| Auth | None in the prototype by design (single-user local). Production: OIDC + role claim (`finops_admin`, `finops_analyst`, `service_owner`) |
| Secrets | `.env` only, gitignored; `.env.example` contains placeholders; startup fails fast if `PROMPT_HASH_SALT` is missing in non-dev mode |

### 5.1 Decision Authorization (Production Target)

| Role | Read | Accept/reject | Trigger ingestion | Change thresholds |
|---|---|---|---|---|
| `finops_admin` | all | all | yes | yes |
| `finops_analyst` | all | own team only | yes | no |
| `service_owner` | own services | own services | no | no |
| `auditor` | all + audit | no | no | no |

The prototype records `owner` as a free-text actor and enforces none of this. The table exists so the production gap is explicit, not accidental.

## 6. Auditability

Every decision writes an immutable row:

```json
{
  "recommendation_id": "rec_7f3a91c2b0",
  "decision": "accepted",
  "owner": "platform-team",
  "note": "Approved for Q1 sprint.",
  "recommendation_snapshot": {
    "estimated_monthly_savings": 4820.50,
    "confidence_score": 92,
    "performance_impact": "low",
    "status": "pending",
    "rationale": "89.1% of requests share an identical 2,410-token prefix with no cache reads..."
  },
  "created_at": "2026-12-15T10:15:00Z"
}
```

Guarantees:

1. Append-only: no update or delete path exists in the ORM or API.
2. Snapshot, not reference: if the recommendation is later recalculated, the historical decision still shows the numbers the owner saw.
3. Actor, time, and rationale note are always present.
4. `/recommendations/{id}/audit` exposes the trail read-only.

## 7. Threat Summary

| Threat | Impact | Mitigation |
|---|---|---|
| Prompt/PII leakage into analytics store | Severe | Schema forbids text columns; salted hashes; privacy test |
| Over-broad AWS credentials | Severe | Read-only policy with explicit deny on mutation |
| Recommendation causes an outage | High | Advisory-only; impact badges; confidence caps; evidence required |
| Over-commitment recommendation (buy too much Savings Plan) | High | p10 floor sizing, not average; lock-in risk in `impact_summary`; confidence 78 |
| Tampered decision history | High | Append-only audit with snapshots |
| SQL injection via filters | High | Bound parameters only |
| Secret committed to git | High | `.gitignore`, pre-commit secret scan, `.env.example` |
| Hash collision across deployments | Low | Per-deployment salt |
| Stale price book produces wrong savings | Medium | Price book version recorded per run; drift warnings; reconciliation |
| Denial of service via repeated ingestion | Medium | Run lock, production rate limit |

## 8. Data Retention

| Data | Prototype | Production target |
|---|---|---|
| Raw Parquet | Local `data/`, regenerable | S3 with lifecycle to Glacier after 400 days |
| Warehouse marts | Rebuilt each run | Partitioned, 13-month retention |
| Recommendations | Retained | Retained while active + 24 months after `resolved` |
| Audit | Retained forever | Retained forever (compliance) |
| Gateway hashes | Regenerated | 13 months, matching CUR retention |

## 9. Compliance Notes

- The system stores no customer content, so GDPR/CCPA data-subject access is limited to owner identity and notes in the audit trail. A deletion request for an owner identifier is handled by pseudonymising `owner` in audit rows while preserving the decision record.
- Financial figures are internal management information, not statutory reporting; the engine is not a system of record for accounting.
- Every displayed saving is an estimate with a confidence score, never a booked number.
