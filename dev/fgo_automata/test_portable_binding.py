"""Only temporary files and a stand-in at the existing device-factory boundary."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import task_owner_host as owner
import current_entry_grant
import first_inspect_owner
import s1_grant

class PortableBinding(unittest.TestCase):
    def exercise(self, configured):
        with tempfile.TemporaryDirectory() as name, ExitStack() as stack:
            root = Path(name)
            scope = root/'scope.json'
            scope.write_text(json.dumps(dict(permission='supervised_entry_local', expires={},
                                             device_config=dict(install='fixture',instance=1))))
            request = root/'request.json'
            request.write_text(json.dumps(dict(root=name,task_id='fixture',scope_file=str(scope))))
            value = '1234567'
            stack.enter_context(patch.dict(os.environ, {'CHALDEA_ORIGINAL_INSTANCE_CREATED':value if configured else ''}))
            stack.enter_context(patch.object(s1_grant,'INSTANCE_DIGEST',hashlib.sha256(value.encode()).hexdigest()))
            service = MagicMock()
            service.family_budget.return_value = {'remaining':{'timeout_ms':50}}
            service._row.return_value = {'run_family':'fixture'}
            service.path.return_value = root
            service.task_status.return_value = {}
            stack.enter_context(patch.object(owner,'TaskService', return_value=service))
            stack.enter_context(patch.object(owner,'validate_scope', return_value=({},10)))
            stack.enter_context(patch.object(owner,'SessionHost'))
            stack.enter_context(patch.object(owner,'publish'))
            transport = stack.enter_context(patch('launcher.open_device_session', side_effect=ValueError('fixture_factory_reached')))
            if configured:
                self.assertEqual(first_inspect_owner.original_device(),dict(instance='1',created_timestamp=int(value)))
                self.assertEqual(current_entry_grant.original_instance_created(),int(value))
            expected = 'fixture_factory_reached' if configured else 'original_instance_binding_unavailable'
            with self.assertRaisesRegex(ValueError, expected):
                owner.run(request)
            if configured:
                self.assertEqual(transport.call_args.kwargs['expected_created_timestamp'], int(value))
            else:
                transport.assert_not_called()

    def test_missing_original_binding_refuses_before_factory(self):
        self.exercise(False)

    def test_fixture_binding_reaches_original_factory_boundary(self):
        self.exercise(True)

