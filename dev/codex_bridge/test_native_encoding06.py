"""Static schema/launcher checks; no native SDK imports or invocation."""
import ast,json,unittest
from pathlib import Path
from task_schemas import OWNER_SCOPE

ROOT=Path(__file__).resolve().parents[2]
class NativeEncodingTests(unittest.TestCase):
    def test_exported_schema_matches_source(self):
        saved=json.loads((Path(__file__).parent/'schemas/task-owner-launch-scope.schema.json').read_text())
        for value in (saved,OWNER_SCOPE):
            self.assertEqual(value['properties']['device_config']['properties']['capture_encoding']['enum'],
                ['adb_png','adb_raw_rgba_v1','adb_raw_gzip_v1','mumu_native_rgba_v1'])
    def test_launchers_explicit_only_keep_defaults(self):
        for name,default in [('run_owned_team01.py','adb_raw_gzip_v1'),('run_owned_poststate01.py','adb_raw_rgba_v1')]:
            tree=ast.parse((ROOT/'tools'/name).read_text(encoding='utf-8'))
            calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and
                n.func.attr=='add_argument' and n.args and isinstance(n.args[0],ast.Constant) and n.args[0].value=='--capture-encoding']
            self.assertEqual(len(calls),1);kw={k.arg:ast.literal_eval(k.value) for k in calls[0].keywords}
            self.assertIn('mumu_native_rgba_v1',kw['choices']);self.assertEqual(kw['default'],default)
            self.assertNotIn('auto',kw['choices']);self.assertNotIn('native_rgba_v1',kw['choices'])
            self.assertTrue(any(isinstance(n,ast.keyword) and n.arg=='capture_encoding' and isinstance(n.value,ast.Attribute) and n.value.attr=='capture_encoding' for n in ast.walk(tree)))

if __name__=='__main__':unittest.main()
