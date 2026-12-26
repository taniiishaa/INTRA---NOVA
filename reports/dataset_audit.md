# Dataset audit

Counts: `{"employees": 750, "admins": 40, "policies": 450, "queries": 550, "mappings": 985, "tickets": 50, "candidates": 30, "train": 385, "validation": 85, "test": 80}`

## Errors
- none

## Warnings / handling decisions
- employees.csv has NO password column: passwords must be generated (see import --password-mode)
- all 450 policies are draft/pending_review: none are authoritative until reviewed/published
- 381 of 450 policy_text values are exact duplicates and 103 titles repeat (templated content)
- policy categories with no specialised admin: ['Email and communication'] (fallback routing: {'Email and communication': 'Software'})
- 4 admins are On Leave/Offline (excluded from routing)
- 26 duplicate/masked phone numbers (synthetic placeholders; phone is not unique in the schema)
