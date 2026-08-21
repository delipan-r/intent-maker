# Artifact Migration Guide

## 1.6.0 or 1.7.0 to 1.8.0

Artifact `1.8.0` requires explicit client ownership. Ownership is never inferred
from paths, payload text, or the active user. Migration rejects an existing
foreign envelope owner or nested review/metadata owner and recomputes integrity.

```python
from itirf import migrate_artifact

migrated_json = migrate_artifact(legacy_json, "client-a")
```

For repository data, use `migrate-client-data`. It is dry-run by default:

```powershell
$env:ITIRF_OPERATOR_SUBJECT = "migration-operator"
itirf --deployment-root C:\deployments\client-a --data-root D:\itirf-data `
	migrate-client-data reviews legacy.json `
	D:\itirf-data\client-a\reviews.json --client-id client-a
```

The destination must be below the manifest-bound client storage namespace.
Review the payload-free count and source digest, then repeat with `--apply`.
Apply creates hashed source and prior-destination backups, writes atomically,
persists an integrity-protected report, and appends a deployment-owned audit
event. Invalid or mixed-owner records are quarantined and block destination
replacement. Use `feedback` or `artifacts` in place of `reviews` as needed.

Use `--canary` to write under the client's canary namespace without replacing
the intended destination. After verification, rehearse rollback:

```powershell
itirf --deployment-root C:\deployments\client-a --data-root D:\itirf-data `
	rollback-client-data D:\itirf-data\client-a\migrations\REPORT.json `
	--client-id client-a
```

Rollback verifies report, destination, and backup hashes before restoring the
previous destination or removing a newly created destination. Never merge
partial output or retry a mixed/foreign source.

Unsupported source or target versions fail closed. Multi-version jumps require
an explicit migration function and tests for each adjacent version. Review-case
schema changes must preserve immutable history and the original reviewed result.