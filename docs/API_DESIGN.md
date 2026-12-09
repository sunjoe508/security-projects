# Project MACHINE API design (planned)

Prefix: `/api/v1/`

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health/` | Minimal service health |
| POST | `/identities/` | Create synthetic identity |
| GET | `/identities/{id}/` | Read authorized identity |
| POST | `/identities/search/` | Search permitted fields |
| POST | `/duplicates/scan/` | Run duplicate rules |
| GET | `/duplicates/` | List candidate pairs |
| POST | `/verifications/` | Create simulated verification |
| GET | `/verifications/{id}/` | Read verification session |
| GET | `/cases/` | List authorized cases |
| POST | `/cases/{id}/resolve/` | Record review outcome |
| GET | `/audit-events/` | Authorized audit review |

These endpoints are a design target; the initial scaffold implements server-rendered pages first.
No production API or government integration is implemented in this version.
