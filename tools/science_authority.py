"""Resolve a Data-owned immutable science contract, never a moving App ref."""
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / 'contracts/science-authority.json'
SHA = re.compile(r'[a-f0-9]{40}')


def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('duplicate science-authority key')
        result[key] = value
    return result


def authority(path=CONTRACT):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
        raise ValueError('unsafe science authority')
    value = json.loads(path.read_bytes(), object_pairs_hook=unique_pairs)
    if (type(value) is not dict or set(value) != {'schema', 'repository', 'sourceSha', 'treeSha'}
            or value['schema'] != 'mid.data.science-authority.v1'
            or value['repository'] != 'MeteoMartini/MID'
            or any(type(value[k]) is not str or SHA.fullmatch(value[k]) is None
                   for k in ('sourceSha', 'treeSha'))):
        raise ValueError('invalid science authority')
    return value


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True, timeout=30).strip()


def verify(repo, pin):
    repo = Path(repo)
    if repo.is_symlink() or not repo.is_dir():
        raise ValueError('unsafe science checkout')
    if (git(repo, 'rev-parse', 'HEAD') != pin['sourceSha']
            or git(repo, 'rev-parse', 'HEAD^{tree}') != pin['treeSha']
            or git(repo, 'status', '--porcelain', '--untracked-files=no')):
        raise ValueError('science checkout differs from Data-owned immutable authority')
    return pin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('resolve', 'verify'))
    parser.add_argument('--checkout', type=Path)
    args = parser.parse_args()
    pin = authority()
    if args.mode == 'resolve':
        if args.checkout is not None:
            parser.error('resolve does not accept a checkout')
        print('science_sha=' + pin['sourceSha'])
        print('science_tree=' + pin['treeSha'])
    else:
        if args.checkout is None:
            parser.error('verify requires a checkout')
        print(json.dumps(verify(args.checkout, pin), sort_keys=True))


if __name__ == '__main__':
    main()
