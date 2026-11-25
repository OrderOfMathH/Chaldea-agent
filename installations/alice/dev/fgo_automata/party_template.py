"""UI05 template based on the existing, user-confirmed 02 T1 plan."""
from copy import deepcopy
import hashlib
from pathlib import Path
from party_loadout import equipment_catalog, sync_support_equipment
from turn_plan import load_plan, save_plan, validate

ROOT=Path(__file__).resolve().parent


def build(root=ROOT):
    source=Path(root)/'plans/alice-max-t1-test-1.0.json'
    plan=deepcopy(load_plan(source))
    plan.update(plan_id='alice-t1-ui05-template',title='有珠T1 · 六人编队模板')
    plan['support_conditions'].update(relation=dict(mode='eq',value='friend'),
        servant_level=dict(mode='min',value=70),np_level=dict(mode='min',value=5),
        craft_essence_id=dict(mode='eq',value=9402100),mlb=dict(mode='eq',value=True))
    for i in range(1,4):plan['support_conditions']['skill%d'%i]=dict(mode='min',value=10)
    records={r['id']:r for r in equipment_catalog(root)['craft_essences']}
    plan=sync_support_equipment(plan,records)
    support=next(m for m in plan['party'] if m.get('is_support') is True)
    support['craft_essence']['display_name']='天堂之孔 / 魔性菩萨'
    plan['ui_template_source']=dict(file=str(source.relative_to(root)),sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        support_override='2026-10-23 UI05 user image2: friend only, level >=70, NP5, skills10/10/10, MLB',
        equipment_source='user image3 + local Atlas No.400 / 9402100',execution_verified=False)
    plan['review_notes']=[n for n in plan.get('review_notes',[]) if not n.startswith('助战五宝')]
    plan['review_notes'].append('UI05截图模板：泳装提亚马特至少五宝、主技能10/10/10、仅好友、从者至少70级、天堂之孔满破；灵基不限、礼装等级未指定。02原版文件不变。')
    validate(plan);return plan


if __name__=='__main__':
    target=ROOT/'plans/alice-t1-ui05-template.json'
    if target.exists():raise SystemExit('Template already exists; keep user edits. Use the editor to load/reset explicitly.')
    save_plan(build(),target);print(target)
