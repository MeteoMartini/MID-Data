"""Re-admit an equivalent promoted decoder without requiring idle application Main."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

CHANGED = 'promoted decoder contract changed; retain public data and requalify'
SOURCES = ('tools/ruc/*.mjs', 'worker-src/*.js', 'src/ruc*.ts', 'src/forecastFusion.ts')
IMPORT = re.compile(r'''(?<![\w$.'"])(?:from|import|require)\s*\(?\s*(['"])([^'"\n]+)\1''')

# Whole comment lines only: '//' inside a string (URL) must never hide a following import.
COMMENT_LINE = re.compile(r'(?m)^[ \t]*//.*$')


def current():
    p=json.loads(subprocess.check_output(['gh','api','--hostname','github.com','repos/MeteoMartini/MID/git/ref/heads/mid-stable'],timeout=30))
    sha=p.get('object',{}).get('sha','')
    if not re.fullmatch('[a-f0-9]{40}',sha):raise ValueError('promoted decoder SHA')
    return sha


def imported_packages(root):
    """Packages reachable from the fingerprinted decoder sources, also indirectly."""
    root = Path(root).resolve()
    todo = [path for pattern in SOURCES for path in root.glob(pattern) if not path.name.startswith('test_')]
    seen, packages = set(), set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        if path.suffix == '.json':
            continue
        for _, name in IMPORT.findall(COMMENT_LINE.sub('', path.read_text())):
            if name.startswith('.'):
                base = str((path.parent / name.split('?')[0]).resolve())
                found = [Path(base + end) for end in ('', '.ts', '.tsx', '.mjs', '.js') if Path(base + end).is_file()]
                if not found or not found[0].is_relative_to(root):
                    raise ValueError('unresolved decoder import: ' + name)
                todo.append(found[0])
            elif not name.startswith('node:') and re.search('[A-Za-z0-9]', name):
                packages.add('/'.join(name.split('/')[:2 if name.startswith('@') else 1]))
    return packages


def decoder_lock(root):
    """Exact lock entries of those packages and everything they install."""
    entries = json.loads((Path(root) / 'package-lock.json').read_text())['packages']
    result = {}
    todo = [('', name, False) for name in sorted(imported_packages(root))]
    while todo:
        parent, name, optional = todo.pop()
        # Node resolution: nearest nested installation first.
        scope = parent
        while True:
            key = (scope + '/' if scope else '') + 'node_modules/' + name
            if key in entries or not scope:
                break
            scope = scope.rpartition('/node_modules/')[0] if '/node_modules/' in scope else ''
        if key not in entries:
            if optional:
                continue
            raise ValueError('decoder package missing from lock: ' + name)
        if key in result:
            continue
        entry = result[key] = entries[key]
        lenient = set(entry.get('optionalDependencies', {})) | {
            peer for peer, meta in entry.get('peerDependenciesMeta', {}).items() if meta.get('optional')}
        for field in ('dependencies', 'optionalDependencies', 'peerDependencies'):
            todo += [(key, child, child in lenient) for child in entry.get(field, {})]
    return result


def equivalent(old, new, compatibility):
    """Accept the same fingerprint, or a lock change no decoder source can reach."""
    old, new = Path(old), Path(new)
    before = compatibility(old)
    if before == compatibility(new):
        return {'unrelatedLockfileChange': False}
    packages = decoder_lock(new)
    if packages != decoder_lock(old):
        raise ValueError(CHANGED)
    # Everything except the lock must still match the promoted fingerprint.
    # new is a throwaway checkout used only for this comparison.
    shutil.copyfile(old / 'package-lock.json', new / 'package-lock.json')
    if before != compatibility(new):
        raise ValueError(CHANGED)
    return {'unrelatedLockfileChange': True, 'decoderPackages': sorted(packages)}


def main():
    sys.path.insert(0,str(Path('.mid/tools/ruc').resolve()))
    from prepared_snapshot import compatibility
    expected=os.environ['EXPECTED_STABLE'];actual=current();proof={'unrelatedLockfileChange':False}
    if actual!=expected:
        subprocess.run(['git','-C','.mid','fetch','--no-tags','--depth=128','origin',actual],check=True,timeout=60)
        subprocess.run(['git','-C','.mid','merge-base','--is-ancestor',expected,actual],check=True,timeout=30)
        subprocess.run(['git','-C','.mid','worktree','add','--detach','../.mid-decoder-recheck',actual],check=True,timeout=60)
        proof=equivalent('.mid','.mid-decoder-recheck',compatibility)
    if current()!=actual:raise ValueError('decoder drift during independent data readmission')
    print(json.dumps({'schema':'mid.data.decoder-fence.v1','originalDecoderSha':expected,'currentDecoderSha':actual,'equivalent':True,'applicationMainIdleRequired':False,**proof}))


if __name__=='__main__':main()
