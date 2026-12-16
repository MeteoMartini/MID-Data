"""Verify cryptographically signed independent original DWD ICON-D2 index approval.

P0 security boundary: caller-supplied hashes and productionApproved are not
authorization. Only a SLSA attestation from a separately protected approval
workflow on the exact trusted main release SHA may authorize the index.
No trusted signer is implemented here, and no pilot may self-approve.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess

REPOSITORY = 'MeteoMartini/MID-Data'
SIGNER_WORKFLOW = 'MeteoMartini/MID-Data/.github/workflows/d2-original-qualification.yml'
PREDICATE = 'https://slsa.dev/provenance/v1'
SHA40 = re.compile(r'^[0-9a-f]{40}$')


def verify_signed_release_index(index_file: Path, source_commit_sha: str, *, bundle_file: Path, runner=None) -> str:
    """Reverify signed subject bytes, trusted protected signer and exact source SHA.

    The protected release actor must independently recreate and attest the
    original 72-field, three-run DWD approval. This consumer MUST NOT create
    the attestation, accept a self-issued manifest, or honor an untrusted PR
    workflow. GitHub CLI performs certificate, Sigstore and transparency
    verification. A signed but wrong subject is rejected.
    """
    if not isinstance(source_commit_sha, str) or not SHA40.fullmatch(source_commit_sha):
        raise ValueError('Trusted protected release source commit absent')
    index = Path(index_file)
    if index.is_symlink() or not index.is_file():
        raise ValueError('Trusted original D2 index missing or symlinked')
    bundle = Path(bundle_file)
    if bundle.is_symlink() or not bundle.is_file() or not 0 < bundle.stat().st_size <= 2_000_000:
        raise ValueError('Original D2 attestation bundle missing or unsafe')
    raw = index.read_bytes()
    if not 0 < len(raw) <= 3_000_000:
        raise ValueError('Original D2 index bound')
    manifest = json.loads(raw)
    if manifest.get('schema') != 'mid.icon-d2.native-fields.v2' or manifest.get('productionApproved') is not True or manifest.get('sourceApprovalCommitSha') != source_commit_sha:
        raise ValueError('D2 signed candidate does not bind exact Data source')
    digest = hashlib.sha256(raw).hexdigest()
    command = [
        'gh', 'attestation', 'verify', str(index),
        '--repo', REPOSITORY, '--bundle', str(bundle), '--signer-workflow', SIGNER_WORKFLOW,
        '--source-ref', 'refs/heads/main',
        '--source-digest', source_commit_sha,
        '--predicate-type', PREDICATE,
        '--deny-self-hosted-runners', '--format', 'json',
    ]
    try:
        result = (runner or subprocess.run)(
            command, check=True, capture_output=True, text=True, timeout=60
        )
        proof = json.loads(result.stdout)
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired,
            TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError('Trusted D2 GitHub SLSA attestation absent or verification failed') from exc
    if not isinstance(proof, list) or not proof:
        raise ValueError('No signed original D2 release index attestation')
    # GitHub CLI verified certificate source identity and subject hash.
    # Inspect only the signed subject digest; never trust mutable predicates
    # to claim approval without the independent workflow identity above.
    if not any(
        isinstance(row, dict)
        and isinstance(row.get('verificationResult'), dict)
        and isinstance(row['verificationResult'].get('statement'), dict)
        and row['verificationResult']['statement'].get('predicateType') == PREDICATE
        and any(isinstance(subject, dict)
                and subject.get('digest', {}).get('sha256') == digest
                for subject in row['verificationResult']['statement'].get('subject', []))
        for row in proof
    ):
        raise ValueError('Signed native D2 release subject differs from exact source index')
    return digest
