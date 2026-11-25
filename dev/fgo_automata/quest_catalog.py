"""Read-only Atlas/Chaldea quest references. No live enemy or input binding."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3


DEFAULT = Path(__file__).resolve().parent / 'catalog' / 'quests' / 'quests.sqlite3'


def _positive(value, label):
    if type(value) is not int or value <= 0:
        raise ValueError('%s must be a positive integer' % label)


def attach_quest(plan, region, quest_id, phase, enemy_hash=None):
    """Bind planning data only; do not change navigation or runtime entities."""
    _positive(quest_id, 'quest_id')
    _positive(phase, 'phase')
    if region not in ('JP', 'NA', 'CN', 'TW', 'KR'):
        raise ValueError('Unknown quest region')
    if enemy_hash is not None and (not isinstance(enemy_hash, str) or not enemy_hash.strip()):
        raise ValueError('enemy_hash must be a nonempty string or None')
    reentry = plan.get('quest_reentry', {})
    if reentry.get('enabled') and reentry.get('region') not in (None, region):
        raise ValueError('所选区服与现有重进设置冲突；请先核对重进设置')
    result = deepcopy(plan)
    result['quest_reference'] = dict(region=region, quest_id=quest_id, phase=phase,
                                    enemy_hash=enemy_hash, source='static_catalog', observed=False,
                                    navigation_quest_identity=reentry.get('quest_identity'),
                                    navigation_match='unverified')
    return result


def _ids(value, key, defined_by=None):
    result = set()
    if isinstance(value, dict):
        if type(value.get(key)) is int and (defined_by is None or defined_by in value):
            result.add(value[key])
        for item in value.values():
            result.update(_ids(item, key, defined_by))
    elif isinstance(value, list):
        for item in value:
            result.update(_ids(item, key, defined_by))
    return result


def _buff_ids(value):
    result = set()
    if isinstance(value, dict):
        for buff in value.get('buffs', []):
            if type(buff.get('id')) is int:
                result.add(buff['id'])
        for item in value.values():
            result.update(_buff_ids(item))
    elif isinstance(value, list):
        for item in value:
            result.update(_buff_ids(item))
    return result


class QuestCatalog:
    def __init__(self, path=DEFAULT):
        self.path = Path(path).resolve()
        self.db = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)
        self.db.row_factory = sqlite3.Row

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def search(self, query='', region='JP', limit=50, offset=0):
        if type(limit) is not int or not 1 <= limit <= 500 or type(offset) is not int or offset < 0:
            raise ValueError('Invalid result window')
        terms = str(query).casefold().split()
        clauses = ['region=?'] + ['instr(search_text,?)>0'] * len(terms)
        args = [region] + terms
        where = ' FROM quests WHERE ' + ' AND '.join(clauses)
        count = self.db.execute('SELECT count(*)' + where, args).fetchone()[0]
        rows = self.db.execute('SELECT summary_json' + where + ' ORDER BY quest_id LIMIT ? OFFSET ?',
                               args + [limit, offset]).fetchall()
        return dict(total=count, records=[json.loads(r[0]) for r in rows], data_only=True)

    def get(self, region, quest_id):
        _positive(quest_id, 'quest_id')
        row = self.db.execute('SELECT detail_json FROM quests WHERE region=? AND quest_id=?',
                              (region, quest_id)).fetchone()
        if row is None:
            return None
        result = json.loads(row[0])
        result['cached_phases'] = [dict(phase=r[0], enemy_hash=r[1]) for r in self.db.execute(
            'SELECT DISTINCT phase,enemy_hash FROM phases WHERE region=? AND quest_id=? ORDER BY phase,enemy_hash',
            (region, quest_id))]
        return result

    def phase_versions(self, region, quest_id, phase):
        _positive(quest_id, 'quest_id')
        _positive(phase, 'phase')
        rows = self.db.execute('SELECT enemy_hash,raw_json,source_json FROM phases '
                              'WHERE region=? AND quest_id=? AND phase=? ORDER BY enemy_hash,source_kind',
                              (region, quest_id, phase)).fetchall()
        versions = {}
        for row in rows:
            raw, source = json.loads(row[1]), json.loads(row[2])
            for item in raw.get('availableEnemyHashes', []):
                versions.setdefault(item, dict(enemy_hash=item, cached=False, source=source))
            versions[row[0]] = dict(enemy_hash=row[0], cached=True, source=source)
        return dict(versions=[versions[k] for k in sorted(versions)], data_only=True)

    def reference(self, kind, reference_id, region='JP'):
        row = self.db.execute('SELECT raw_json,source_json FROM refs WHERE region=? AND kind=? AND id=?',
                              (region, kind, reference_id)).fetchone()
        return dict(raw=json.loads(row[0]), source=json.loads(row[1])) if row else None

    def get_phase(self, region, quest_id, phase, enemy_hash):
        _positive(quest_id, 'quest_id')
        _positive(phase, 'phase')
        if not isinstance(enemy_hash, str) or not enemy_hash:
            raise ValueError('请选择明确的敌方数据版本 enemy_hash')
        rows = self.db.execute('SELECT raw_json,source_json FROM phases '
            'WHERE region=? AND quest_id=? AND phase=? AND enemy_hash=? ORDER BY source_kind',
            (region, quest_id, phase, enemy_hash)).fetchall()
        if not rows:
            return None
        # The full Atlas payload sorts before Chaldea's compact representation.
        raw, source = json.loads(rows[0][0]), json.loads(rows[0][1])
        stages = []
        for stage in raw.get('stages', []):
            enemies = []
            for index, enemy in enumerate(stage.get('enemies', [])):
                skill_refs = []
                skills = enemy.get('skills') or {}
                for number in (1, 2, 3):
                    skill_refs.append(('skill', skills.get('skillId%s' % number), 'active',
                                       skills.get('skill%s' % number)))
                passive = enemy.get('classPassive') or {}
                for field in ('classPassive', 'addPassive'):
                    for skill in passive.get(field, []):
                        skill_refs.append(('skill', skill.get('id'), 'passive', skill))
                for sid in passive.get('appendPassiveSkillIds') or []:
                    skill_refs.append(('skill', sid, 'append_passive', None))
                td = enemy.get('noblePhantasm') or {}
                skill_refs.append(('td', td.get('noblePhantasmId'), 'noble_phantasm', td.get('noblePhantasm')))
                definitions = []
                missing = []
                for kind, sid, role, inline in skill_refs:
                    if sid in (None, 0):
                        continue
                    definition = (dict(raw=inline, source=source) if inline and 'functions' in inline
                                  else self.reference(kind, sid, region))
                    if definition is not None:
                        definitions.append(dict(kind=kind, id=sid, role=role, **definition))
                    else:
                        missing.append(dict(kind=kind, id=sid, role=role))
                function_ids = sorted(_ids(enemy, 'funcId') | _ids(definitions, 'funcId'))
                functions = []
                missing_functions = []
                inline_functions = _ids(enemy, 'funcId', 'funcType') | _ids(definitions, 'funcId', 'funcType')
                for fid in function_ids:
                    definition = self.reference('function', fid, region)
                    if definition is not None:
                        functions.append(dict(id=fid, **definition))
                    elif fid not in inline_functions:
                        missing_functions.append(fid)
                enemies.append(dict(index=index, npc_id=enemy.get('npcId'), name=enemy.get('name'),
                    hp=enemy.get('hp'), level=enemy.get('lv'), class_name=enemy.get('svt', {}).get('className'),
                    deck=enemy.get('deck'), deck_id=enemy.get('deckId'), traits=enemy.get('traits'),
                    skills=enemy.get('skills'), class_passive=enemy.get('classPassive'),
                    noble_phantasm=enemy.get('noblePhantasm'), ai=enemy.get('ai'),
                    enemy_script=enemy.get('enemyScript'), function_ids=function_ids,
                    buff_ids=sorted(_buff_ids(enemy) | _buff_ids(definitions) | _buff_ids(functions)),
                    skill_definitions=definitions, function_definitions=functions,
                    missing_skill_references=missing, missing_function_references=missing_functions))
            stages.append(dict(wave=stage.get('wave'), field_ai=stage.get('fieldAis'), enemies=enemies))
        return dict(region=region, quest_id=quest_id, phase=phase, enemy_hash=enemy_hash,
                    name=raw.get('name'), stages=stages,
                    field_traits=dict(individuality=raw.get('individuality'),
                                      phase_individuality=raw.get('phaseIndividuality'),
                                      battle_bg=raw.get('battleBg')),
                    source=source, source_records=[dict(source=json.loads(r[1]), raw=json.loads(r[0])) for r in rows],
                    raw=raw, data_only=True, observed=False,
                    limitations=['静态敌方记录不是本场敌人；npcId 与召唤记录不能当实时唯一身份。',
                                 'AI/fieldAis 保留原引用，不表示完整敌方 AI 已解析或模拟。',
                                 '技能和状态为资料定义，当前生效、层数、持续与触发结果未观测。',
                                 '缺失字段保留未知；Chaldea 精简数据的默认值未推测补齐。'])
