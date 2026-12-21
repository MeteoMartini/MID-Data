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
REPOSITORY_ID = '1495237160'
OWNER_ID = '75040651'
SIGNER_WORKFLOW = 'MeteoMartini/MID-Data/.github/workflows/d2-original-qualification.yml'
PREDICATE = 'https://slsa.dev/provenance/v1'
SHA40 = re.compile(r'^[0-9a-f]{40}$')


def verified_identity(row, digest, source_commit_sha, run_id, run_attempt):
    """Inspect only the CLI-verified certificate and statement from the same row."""
    if not isinstance(row, dict):
        return False
    result = row.get('verificationResult')
    if not isinstance(result, dict):
        return False
    signature, statement = result.get('signature'), result.get('statement')
    if not isinstance(signature, dict) or not isinstance(statement, dict):
        return False
    certificate = signature.get('certificate')
    if not isinstance(certificate, dict):
        return False
    workflow = 'https://github.com/' + SIGNER_WORKFLOW + '@refs/heads/main'
    expected = {
        'issuer': 'https://token.actions.githubusercontent.com',
        'sourceRepositoryURI': 'https://github.com/' + REPOSITORY,
        'sourceRepositoryIdentifier': REPOSITORY_ID,
        'sourceRepositoryOwnerIdentifier': OWNER_ID,
        'sourceRepositoryDigest': source_commit_sha,
        'sourceRepositoryRef': 'refs/heads/main',
        'buildSignerURI': workflow,
        'buildSignerDigest': source_commit_sha,
        'subjectAlternativeName': workflow,
        'runnerEnvironment': 'github-hosted',
        'buildTrigger': 'workflow_dispatch',
        'runInvocationURI': (
            f'https://github.com/{REPOSITORY}/actions/runs/{run_id}/attempts/{run_attempt}'
        ),
    }
    if any(certificate.get(key) != value for key, value in expected.items()):
        return False
    subjects = statement.get('subject')
    return (
        statement.get('predicateType') == PREDICATE
        and isinstance(subjects, list)
        and any(isinstance(subject, dict)
                and isinstance(subject.get('digest'), dict)
                and subject['digest'].get('sha256') == digest
                for subject in subjects)
    )


def verify_signed_release_index(index_file: Path, source_commit_sha: str, *,
                                bundle_file: Path, run_id: int, run_attempt: int,
                                runner=None) -> str:
    """Reverify signed subject bytes, trusted protected signer and exact source SHA.

    The protected release actor must independently recreate and attest the
    original 72-field, three-run DWD approval. This consumer MUST NOT create
    the attestation, accept a self-issued manifest, or honor an untrusted PR
    workflow. GitHub CLI performs certificate, Sigstore and transparency
    verification. A signed but wrong subject is rejected.
    """
    if not isinstance(source_commit_sha, str) or not SHA40.fullmatch(source_commit_sha):
        raise ValueError('Trusted protected release source commit absent')
    if type(run_id) is not int or run_id <= 0 or type(run_attempt) is not int or run_attempt <= 0:
        raise ValueError('Exact original D2 run and attempt absent')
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
        '--signer-digest', source_commit_sha,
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
    # CLI signature/transparency verification remains mandatory. Repository names
    # alone cannot bind immutable IDs after a rename. Mutable predicate claims
    # cannot supply missing certificate extensions or another run/attempt.
    if not any(verified_identity(row, digest, source_commit_sha, run_id, run_attempt)
               for row in proof):
        raise ValueError('Signed native D2 subject or certificate differs from exact original identity')
    return digest
