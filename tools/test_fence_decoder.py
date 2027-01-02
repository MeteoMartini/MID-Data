"""Only decoder sources or packages reachable from them may stop a data publication."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import fence_decoder as fence


def fingerprint(root):
    """Same coupling as the promoted fingerprint: sources plus the complete lock."""
    names = ['src/forecastFusion.ts', 'src/rucDataCatalog.ts', 'tools/ruc/reader.mjs', 'package-lock.json']
    return hashlib.sha256(b'\0'.join((Path(root) / name).read_bytes() for name in names)).hexdigest()


class DecoderFenceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.lock = {'packages': {
            '': {'dependencies': {'pako': '2', 'es-toolkit': '1'}},
            'node_modules/pako': {'version': '2.1.0', 'integrity': 'a', 'dependencies': {'inner': '1'}},
            'node_modules/pako/node_modules/inner': {'version': '1.0.0', 'integrity': 'b'},
            'node_modules/inner': {'version': '9.0.0', 'integrity': 'c'},
            'node_modules/es-toolkit': {'version': '1.46.1', 'integrity': 'd'}}}
        self.old, self.new = self.tree('old'), self.tree('new')

    def tree(self, name):
        root = self.root / name
        for path, text in {
                'src/forecastFusion.ts': "import {a} from './shared';\nconst text='from',other=',';\n",
                'src/shared.ts': "import {inflate} from 'pako';\n",
                'src/rucDataCatalog.ts': 'export const v=1;\n',
                'tools/ruc/reader.mjs': "import {readFile} from 'node:fs/promises';\n",
                'worker-src/00.js': '//\n'}.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text)
        (root / 'package-lock.json').write_text(json.dumps(self.lock))
        return root

    def change(self, path, **values):
        lock = copy.deepcopy(self.lock)
        lock['packages'].setdefault(path, {}).update(values)
        (self.new / 'package-lock.json').write_text(json.dumps(lock))

    def test_identical_decoder_needs_no_exception(self):
        self.assertEqual(fence.equivalent(self.old, self.new, fingerprint), {'unrelatedLockfileChange': False})

    def test_unreachable_package_update_does_not_stop_publication(self):
        # .657 -> .658 changed only es-toolkit and stopped run 51280284525.
        self.change('node_modules/es-toolkit', version='1.53.2')
        self.assertEqual(fence.equivalent(self.old, self.new, fingerprint), {
            'unrelatedLockfileChange': True,
            'decoderPackages': ['node_modules/pako', 'node_modules/pako/node_modules/inner']})

    def test_reachable_or_nested_package_update_still_stops(self):
        for path in ('node_modules/pako', 'node_modules/pako/node_modules/inner'):
            self.change(path, integrity='changed')
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'promoted decoder contract changed'):
                fence.equivalent(self.old, self.new, fingerprint)

    def test_decoder_source_change_still_stops_with_and_without_lock_change(self):
        for version in ('1.46.1', '1.53.2'):
            self.change('node_modules/es-toolkit', version=version)
            (self.new / 'src/rucDataCatalog.ts').write_text('export const v=2;\n')
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'promoted decoder contract changed'):
                fence.equivalent(self.old, self.new, fingerprint)

    def test_new_package_or_unresolvable_import_still_stops(self):
        for source in ("import x from 'es-toolkit';\n", "import x from 'missing';\n", "import x from './absent';\n",
                       "const x=await import('virtual:thing');\n"):
            self.change('node_modules/es-toolkit', version='1.53.2')
            (self.new / 'src/shared.ts').write_text(source)
            with self.subTest(source=source), self.assertRaises(ValueError):
                fence.equivalent(self.old, self.new, fingerprint)

    def test_comment_wording_is_not_an_import(self):
        # MID 2027.1.2.1: 'rest from "snapshot" parses only if ...' was read as a package (run 53265236121).
        for root in (self.old, self.new):
            (root / 'worker-src/00.js').write_text('// the rest from "snapshot" parses only if ...\n  // require("ghost")\n')
        self.change('node_modules/es-toolkit', version='1.53.2')
        self.assertTrue(fence.equivalent(self.old, self.new, fingerprint)['unrelatedLockfileChange'])

    def test_import_after_a_url_on_the_same_line_is_still_found(self):
        (self.new / 'worker-src/00.js').write_text("const u='https://x.test'; const m=require('ghost');\n")
        self.assertIn('ghost', fence.imported_packages(self.new))


if __name__ == '__main__':
    unittest.main()
