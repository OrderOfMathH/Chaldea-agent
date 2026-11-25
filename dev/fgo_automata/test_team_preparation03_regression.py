"""Frozen team-v1 tests with a fixed synthetic PRE-effect regression view.

Original live Store has advanced. Never roll it back to run historical tests.
"""
import json
from types import SimpleNamespace
import test_team_navigation03_v1 as frozen

FIXTURE=frozen.APP/'evidence/team_preparation03_20261031/regression-fixture/entry'

class FrozenTeamWithImmutableFixture(frozen.TeamTests):
    @classmethod
    def setUpClass(cls):
        cls.reader=frozen.TeamNavigation03()
        cls.reports=[cls.reader.analyze(p) for p in frozen.FILES]
        cls.entry_state=json.loads((FIXTURE/'state.json').read_text(encoding='utf-8'))
    def entry(self):
        return SimpleNamespace(directory=FIXTURE,state=frozen.deepcopy(self.entry_state))
