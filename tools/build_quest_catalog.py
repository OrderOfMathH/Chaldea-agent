"""Build local quest references from public Atlas and Chaldea game data only."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'dev' / 'fgo_automata'
sys.path.insert(0, str(APP))
from quest_catalog import DEFAULT


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def create_schema(db):
    db.executescript('''
    CREATE TABLE quests(region TEXT NOT NULL,quest_id INTEGER NOT NULL,search_text TEXT NOT NULL,
                        summary_json TEXT NOT NULL,detail_json TEXT NOT NULL,PRIMARY KEY(region,quest_id));
    CREATE TABLE phases(region TEXT NOT NULL,quest_id INTEGER NOT NULL,phase INTEGER NOT NULL,
                        enemy_hash TEXT NOT NULL,source_kind TEXT NOT NULL,raw_json TEXT NOT NULL,
                        source_json TEXT NOT NULL,PRIMARY KEY(region,quest_id,phase,enemy_hash,source_kind));
    CREATE TABLE refs(region TEXT NOT NULL,kind TEXT NOT NULL,id INTEGER NOT NULL,
                      raw_json TEXT NOT NULL,source_json TEXT NOT NULL,PRIMARY KEY(region,kind,id));
    ''')


def add_phase(db, raw, source, region='JP'):
    if not isinstance(raw, dict) or type(raw.get('id')) is not int or type(raw.get('phase')) is not int:
        raise ValueError('Expected a QuestPhase JSON object with integer id and phase')
    if not isinstance(raw.get('enemyHash'), str) or not raw['enemyHash']:
        raise ValueError('QuestPhase has no explicit enemyHash; cannot identify its enemy version')
    db.execute('INSERT INTO phases VALUES (?,?,?,?,?,?,?)',
               (region, raw['id'], raw['phase'], raw['enemyHash'], source['kind'], dump(raw), dump(source)))


def build(output, atlas, chaldea_game, phase_inputs=()):
    """The caller chooses an absent destination; SQLite transactions expose build failures."""
    output, atlas = Path(output), Path(atlas)
    if output.exists():
        raise FileExistsError('Catalog already exists: %s' % output)
    output.parent.mkdir(parents=True, exist_ok=True)
    atlas_info = read(atlas / 'info.json')
    mappings, source_specs = {}, []
    source_specs.append((atlas / 'nice_war.json', dict(kind='atlas', file=str((atlas / 'nice_war.json').resolve()),
        url='https://api.atlasacademy.io/export/JP/nice_war.json', version=atlas_info)))
    game = Path(chaldea_game) if chaldea_game else None
    chaldea_version = None
    if game:
        chaldea_version = read(game / 'version.json')
        chaldea_version = {k: v for k, v in chaldea_version.items() if k != 'files'}
        for name in ('mappingData.2.json', 'mappingData.3.json'):
            mappings.update(read(game / name))
        for path in sorted(game.glob('wars.*.json')):
            source_specs.append((path, dict(kind='chaldea', file=str(path.resolve()),
                url='https://github.com/chaldea-center/chaldea-data', version=chaldea_version)))
    by_id = {}
    for path, source in source_specs:
        for war in read(path):
            for spot in war.get('spots', []):
                for quest in spot.get('quests', []):
                    record = dict(source=source, raw=quest, war_name=war.get('longName') or war.get('name'),
                                  spot_name=spot.get('name'))
                    records = by_id.setdefault(quest['id'], [])
                    if any(r['source']['kind'] == source['kind'] for r in records):
                        raise ValueError('Duplicate quest ID in %s: %s' % (source['kind'], quest['id']))
                    records.append(record)

    def translated(kind, name):
        return mappings.get(kind, {}).get(name, {}).get('CN') if name else None

    db = sqlite3.connect(str(output))
    try:
        create_schema(db)
        with db:
            for qid, records in by_id.items():
                # The current installed Chaldea snapshot supplies the display row.
                # Full Atlas and Chaldea records remain separate, with their own versions.
                chosen = records[-1]
                raw = chosen['raw']
                summary = dict(region='JP', quest_id=qid, name=raw.get('name'),
                    name_cn=translated('quest_names', raw.get('name')),
                    war_name=chosen['war_name'], war_name_cn=translated('war_names', chosen['war_name']),
                    spot_name=chosen['spot_name'], spot_name_cn=translated('spot_names', chosen['spot_name']),
                    phases=raw.get('phases', []), consume=raw.get('consume'),
                    consume_type=raw.get('consumeType'), recommend_level=raw.get('recommendLv'),
                    source=chosen['source'], data_only=True)
                text = ' '.join(str(summary.get(k) or '') for k in
                    ('quest_id', 'name', 'name_cn', 'war_name', 'war_name_cn', 'spot_name', 'spot_name_cn')).casefold()
                detail = dict(summary, source_records=records,
                    translation_source=dict(kind='chaldea_mapping', version=chaldea_version),
                    limitations=['只代表公开资料快照；未核实当前开放、账号解锁、AP或场上敌人。',
                                 'Atlas 与 Chaldea 原始字段分别保留，未合并为同一数据版本。'])
                db.execute('INSERT INTO quests VALUES (?,?,?,?,?)', ('JP', qid, text, dump(summary), dump(detail)))
            if game:
                for path in sorted(game.glob('questPhases.*.json')):
                    source = dict(kind='chaldea', file=str(path.resolve()),
                                  url='https://github.com/chaldea-center/chaldea-data', version=chaldea_version)
                    for raw in read(path):
                        add_phase(db, raw, source)
                for kind, name in (('skill', 'baseSkills.json'), ('function', 'baseFunctions.json'), ('td', 'baseTds.json')):
                    path = game / name
                    source = dict(kind='chaldea', file=str(path.resolve()),
                                  url='https://github.com/chaldea-center/chaldea-data', version=chaldea_version)
                    for raw in read(path):
                        key = 'funcId' if kind == 'function' else 'id'
                        db.execute('INSERT INTO refs VALUES (?,?,?,?,?)', ('JP', kind, raw[key], dump(raw), dump(source)))
            for path, url in phase_inputs:
                source = dict(kind='atlas', file=str(Path(path).resolve()), url=url,
                              version='historical_saved_response; see original receipt')
                add_phase(db, read(path), source)
        counts = dict(quests=db.execute('SELECT count(*) FROM quests').fetchone()[0],
                      phase_sources=db.execute('SELECT count(*) FROM phases').fetchone()[0],
                      reference_definitions=db.execute('SELECT count(*) FROM refs').fetchone()[0])
    finally:
        db.close()
    return dict(counts, region='JP', atlas_info=atlas_info, chaldea_version=chaldea_version,
                data_only=True, observed=False, game_inputs=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT)
    parser.add_argument('--atlas', type=Path, default=ROOT / 'atlas')
    parser.add_argument('--chaldea-game', type=Path)
    parser.add_argument('--phase', nargs=2, action='append', default=[], metavar=('JSON_FILE', 'SOURCE_URL'))
    args = parser.parse_args()
    result = build(args.output, args.atlas, args.chaldea_game, args.phase)
    (args.output.parent / 'build-result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
