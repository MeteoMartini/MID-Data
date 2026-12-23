"""An old Pages copy right after a deployment (51047764717) must not end the run."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import assemble_site as site


class BaselineRootTest(unittest.TestCase):
    def read(self, served):
        delays = []
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'latest.json').write_bytes(b'new')
            with patch.object(site, 'previous_pointer', side_effect=[(raw, b'', {}) if raw else None for raw in served]):
                try:
                    return site.await_archived_root(tmp, sleeper=delays.append)[0], delays
                except ValueError as error:
                    return str(error), delays

    def test_matching_root_is_accepted_without_waiting(self):
        self.assertEqual(self.read([b'new']), (b'new', []))

    def test_old_copy_is_read_again_and_never_adopted(self):
        self.assertEqual(self.read([b'old', b'old', b'new']), (b'new', [5, 10]))

    def test_lasting_or_missing_root_still_stops(self):
        for raw in (b'old', None):
            result, delays = self.read([raw] * 5)
            self.assertIn('archived/public full/Fast root drift', result)
            self.assertEqual(delays, [5, 10, 20, 30])


if __name__ == '__main__':
    unittest.main()
