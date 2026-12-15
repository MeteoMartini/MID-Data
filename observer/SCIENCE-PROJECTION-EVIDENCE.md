# Read-only Science/consumer dependency projection (F, dormant)

Existing protected MID-Data publication is unchanged. This donor does not add
a workflow, publisher, credential, schedule, data format, App release or
authority. The legacy complete compatibility check remains mandatory.

On 2026-12-15, complete non-truncated Git recursive trees were fetched from
MeteoMartini/MID, and all tree objects independently SHA-1 read-back verified:

- promoted .615 source 377b6e473eb8f705292a1cec4048cfa436224362,
  root 9cab55086d3ddcabc3615aa38dd47a6c291a10cf (4,781 tree entries);
- candidate #1207 d607d78f73f50313252f8655851e0d356379a0cd,
  root beddfc8202af680adad5ad51d0b766098ebb29fc (4,801 entries).

The raw-Git observation conservatively retains the current compatibility
path set, with every new runtime RUC tool going into the science partition
by default except seven individually named publisher/consumer admission
modules. Worker JS resides in the separately observed reader/admission
partition. These are **not** substitute science or decoder trust decisions.

Both trees contain 132 identical science projection paths:
`b543af6a15e76e36ccb9ddbbbe22eb6f2d0160f8b5972c060cbfda9c9d0effb9`.
Consumer/admission changes are eight exact paths (13 -> 16 included paths);
the raw projection union changes from
`89e8a6993707e699ab4add2b3933799f94107f7a5840cbddcf0b062cc79bf363`
to `28c5198499fe27ec7442fe424530b13c1868966a95d31667344ba28b3ec8d602`.
The actual changed paths are:

* tools/ruc/independent_fast_oidc.mjs
* tools/ruc/independent_publisher_authority.mjs
* tools/ruc/install_fast_pages.py
* tools/ruc/publisher_authority_policy.mjs
* tools/ruc/publisher_profile_git.mjs
* tools/ruc/resolve_fast_pages_base.py
* tools/ruc/verify_independent_fast.mjs
* worker-src/00-core-observations.js

An identical science projection is not a test of original bytes, numerical
equivalence, signatures, source freshness, full reader compatibility or the
qualified source lifecycle. The different consumer/admission projection MUST
continue to require independent gates. The observer never grants publication,
activation or release. The combined legacy fingerprint is not altered.
Current stable -> candidate observation only, no promoted candidate claim.

Next after actual App Stable promotion and the existing MID-Data #13
publisher handover: qualify an independently pinned science source with the
complete original calculation and decoder/readback gates. D2 signatory
migration remains separately qualified; never activate this donor in place
of those source or consumer gates. No permanent parallel publisher/scheduler.

### Protected science source observation
The additional read-only helper explicitly binds the requested source SHA
to the expected Git tree from authenticated repository API metadata, checks
actual protected mid-stable and exact/ancestor relation, independently
reconstructs the full Git tree and rereads the protected Stable ref.
Unprotected, divergent, forged, truncated or drifting observations fail
closed. This is observation of a genuine promoted source, not a replacement
for independent producer/decoder requirements or a grant of publication
authority. The helper is deliberately not invoked by a production workflow.

An ancestor of the protected Stable branch may be an intermediate commit
that never became public Stable; the observation deliberately emits
`ancestor-of-protected-stable` and does not attest historical promotion.
Historical release/catalog evidence and actual source authority
qualification must be checked independently before activation.
