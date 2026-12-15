# Independent D2 signer candidate – do not activate yet

This branch is derived from the exact MID-Data #13 candidate
34727e8345ae2053d95c75987db7a8387402dd3d and adds a manual-only workflow for
the immutable independent app-side signer candidate
c41f9220328fdd982cc0a5b170076db80bbf7e1c.
The caller's job is D2 authority. It uses no secrets inheritance, deployment,
app write, repository write, production Pages permission, or scheduler.
Only after promoted App trust roots, exact Data owner approval of the
actual merged caller profile, a legitimate independent native receipt,
original three cycles/72 fields, existing full geometry and no-data/UTC
checks, old-reader and rollback qualification, may it replace the existing
MID D2 signing schedule. The current schedule and producer/consumer path
remain untouched. The Data activation/change of production profile is not
approved by this branch. Future signer job scoped attestations/ID-token
permissions must be confirmed/qualified before any live run.
No extra rights or triggering action have been performed.

## Paired consumer preparation (not active)

The draft Full producer alone now calls the paired App `d2_authority_consumer.py`
in `select` and `attach` slots; the original artifact ID/run and `digest-mismatch:
error` remain mandatory. Both calls read the same policy from the exact promoted
Science checkout. The policy defaults to legacy-v1 until a separate qualified
App release pins the exact immutable signer and registered Data caller workflow.
Selection is persisted outside the extracted artifact and included in the existing
Full evidence artifact, along with native admission result when present. No
extra schedules, new jobs, publishing permissions, or user inputs are introduced.
Do not merge the paired Data change before the App consumer and legacy policy
are promoted and compatibility qualified. After the legitimate exact Data owner
approval, perform real manual signer qualification, old-reader/Full verification
and only then separately activate independent policy and transfer schedule after
observed replacement coverage. Offline checks are not a live SLSA proof.
