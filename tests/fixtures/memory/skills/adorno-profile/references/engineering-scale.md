# Engineering, scale (synthetic profile, written for the tests)

- **Tenant key first**: every query on a shared collection filters on the tenant key.
- **Batch, never per-item I/O**: one query, then a map.
