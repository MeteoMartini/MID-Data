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
