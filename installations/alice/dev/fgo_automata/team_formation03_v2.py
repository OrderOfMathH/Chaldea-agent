"""Reuse frozen Team v2 SUPPORT ink in the original Formation v1 workflow.

No device/Store access. No new controls, coordinates, thresholds or face bank.
The original 01 native projection must explicitly pin/adapt this reader type.
"""
import json
from pathlib import Path
import team_formation03_v1 as base
from team_formation03_v1 import ROLES,sha
from team_navigation03_v2 import TeamNavigation03

APP=Path(__file__).resolve().parent
ASSETS=APP/'recognition/team_formation03_v2'
VERSION='team-formation03-2'
DEPENDENCIES={
    'team_formation03_v1.py':'284aa32ead779425fbbe8173dc65553aee8cdda8977635b6d30a706a861cb5a5',
    'team_formation03_delta.py':'d3c3fad743a9d55cde0c387f81c5c664b16573b6fcc946d15a3d5d8d33699ec8',
    'team_navigation03_v2.py':'52355df7b98e7d9c00536e79c68417f5dfdf97e31bce585f54f9fe308d119d19',
    'recognition/team_formation03_v1/manifest.json':'06911b16378a33655b06f77fd3ab536528214d2732a0159a58b8436b6fc4cec1',
    'recognition/team_navigation03_v2/manifest.json':'5103a2e36cbd745ad72e99bdde00a6802d77b2ce8042b5decacf58fb7600ae1e',
}


class FormationNavigation03(base.FormationNavigation03):
    def __init__(self):
        for name,expected in DEPENDENCIES.items():
            if sha(APP/name)!=expected:raise ValueError('frozen_formation_dependency_changed:'+name)
        super().__init__()
        self.base_assets_sha256=self.assets_sha256
        self.delta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf8'))
        if self.delta['dependencies']!=DEPENDENCIES:raise ValueError('formation_dependency_manifest_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json')
        self.config_reader=TeamNavigation03();self.returned_reader=TeamNavigation03()
        # Exactly the old private-instance page substitution. Face slots,
        # drag caption, BASE comparison and every action coordinate are inherited.
        self.config_reader.templates['page']=self.refs['configuration_title']
        self.config_reader.templates['start']=self.refs['confirm']

    def analyze(self,path,*,frame_id=None):
        report=super().analyze(path,frame_id=frame_id)
        report.update(version=VERSION,base_formation_assets_sha256=self.base_assets_sha256,
            support_reader_version='team-navigation03-2',current_clock=None,
            execution_eligible=False)
        return report

    def analyze_returned_team(self,path):
        report=super().analyze_returned_team(path)
        report.update(formation_version=VERSION,formation_assets_sha256=self.assets_sha256,
            base_formation_assets_sha256=self.base_assets_sha256,current_clock=None,
            execution_eligible=False)
        return report
