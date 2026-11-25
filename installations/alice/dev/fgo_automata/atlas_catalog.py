"""Offline Atlas display adapter. No downloads, device calls or BBC action encoding."""
import argparse
import hashlib
import json
from pathlib import Path


def read_source(path):
    raw = Path(path).read_bytes()
    return json.loads(raw.decode('utf-8-sig')), hashlib.sha256(raw).hexdigest()


def build_catalog(atlas, root, region='JP', bbc_path=None):
    atlas, root = Path(atlas), Path(root)
    servants, digest = read_source(atlas / 'nice_servant.json')
    info, info_hash = read_source(atlas / 'info.json')
    sample, _ = read_source(root / 'catalog' / 'sample.json')
    cached = {a['url']: a['file'] for a in sample['assets']
              if (root / 'catalog' / a['file']).is_file()}
    labels = {s['svt_id']: s['name'] for s in sample['records'] if s['region'] == region}
    aliases, bbc_rows = {}, []
    sources = {'nice_servant.json': digest, 'info.json': info_hash}
    if bbc_path:
        bbc, bbc_hash = read_source(bbc_path)
        sources['bbc_servant_info'] = bbc_hash
        for name, row in bbc.items():
            sn = str(row.get('SN', ''))
            if not sn.isdigit():
                continue
            sid = int(sn)
            aliases.setdefault(sid, []).extend([name] + row.get('other_name', []))
            bbc_rows.append({'name': name, 'sn': sn, 'atlas_id_present':
                             any(s['id'] == sid for s in servants)})

    def skill(s):
        return dict(skill_id=s['id'], number=s.get('num'), name=s['name'],
                    detail=s.get('detail', ''), cool_down=s.get('coolDown', []),
                    strength_status=s.get('strengthStatus'), priority=s.get('priority'),
                    unlock_ascension=s.get('condLimitCount'), unlock_level=s.get('condLv'),
                    cond_quest_id=s.get('condQuestId'), cond_quest_phase=s.get('condQuestPhase'),
                    icon=cached.get(s.get('icon')), icon_url=s.get('icon'),
                    functions=[{k: f.get(k) for k in ('funcId', 'funcType', 'funcTargetType',
                                                     'funcTargetTeam', 'funcPopupText')}
                               for f in s.get('functions', [])])

    records = []
    ids = set()
    for s in servants:
        sid = s['id']
        if sid in ids:
            raise ValueError('Duplicate Atlas servant ID: %s' % sid)
        ids.add(sid)
        urls = s.get('extraAssets', {}).get('faces', {}).get('ascension', {})
        records.append(dict(svt_id=sid, collection_no=s.get('collectionNo'), region=region,
            name=labels.get(sid, s['name']), original_name=s['name'], class_name=s['className'],
            rarity=s.get('rarity'), aliases=sorted(set(aliases.get(sid, []))),
            cards=[{'1': 'A', '2': 'B', '3': 'Q'}.get(str(c), str(c)) for c in s.get('cards', [])],
            faces={k: cached.get(v) for k, v in urls.items()}, face_urls=urls,
            portrait_urls=s.get('extraAssets', {}).get('charaGraph', {}).get('ascension', {}),
            skills=[skill(x) for x in s.get('skills', [])],
            noble_phantasms=[dict(np_id=n['id'], name=n['name'], detail=n.get('detail', ''),
                card=n.get('card'), strength_status=n.get('strengthStatus'),
                icon=cached.get(n.get('icon')), icon_url=n.get('icon'))
                for n in s.get('noblePhantasms', [])],
            source_file='nice_servant.json', source_sha256=digest,
            source_url='https://api.atlasacademy.io/export/%s/nice_servant.json' % region))
    mystic_codes = []
    master_path = atlas / 'nice_mystic_code.json'
    if master_path.is_file() and master_path.stat().st_size:
        masters, master_hash = read_source(master_path)
        sources['nice_mystic_code.json'] = master_hash
        for master in masters:
            mystic_codes.append(dict(id=master['id'], name=master['name'], region=region,
                detail=master.get('detail',''), max_level=master['maxLv'],
                skills=[dict(skill(s), display_order=index+1) for index,s in enumerate(master['skills'])],
                source_sha256=master_hash,
                source_url='https://api.atlasacademy.io/export/%s/nice_mystic_code.json'%region))
    return dict(schema_version='display-catalog-1', region=region, info=info, mystic_codes=mystic_codes,
                purpose='display_only_not_recognition', sources=sources,
                bbc_mapping_status='SN equality candidates; not verified recognition or execution',
                bbc_candidates=bbc_rows, records=records)


def search_records(catalog, query):
    terms = query.casefold().split()
    def matches(r):
        haystack = ' '.join(str(x) for x in [r['svt_id'], r.get('collection_no'),
            r['name'], r.get('original_name', ''), r['class_name']] + r.get('aliases', [])).casefold()
        return all(term in haystack for term in terms)
    return sorted((r for r in catalog.values() if matches(r)),
                  key=lambda r: (r.get('collection_no') or 999999, r['svt_id']))


def describe_record(record, number=None):
    lines = ['%s / %s / %s · ID %s · 图鉴 %s' % (record['name'], record['region'],
             record['class_name'], record['svt_id'], record.get('collection_no')),
             '别名：' + ' / '.join(record.get('aliases', [])),
             '常规卡组：' + ''.join(record.get('cards', [])),
             '技能版本、解锁条件和冷却为资料；玩家实际强化、等级和剩余冷却待确认。']
    for s in record['skills']:
        if number is not None and s['number'] != number:
            continue
        lines += ['', '技能 %s · %s · ID %s · strengthStatus=%s' %
                  (s['number'], s['name'], s['skill_id'], s.get('strength_status')),
                  s.get('detail') or '本快照无技能说明',
                  '冷却 Lv1→10：' + '/'.join(str(n) for n in s.get('cool_down', [])),
                  '解锁条件原值：灵基=%s，等级=%s，任务=%s/%s' %
                  (s.get('unlock_ascension'), s.get('unlock_level'),
                   s.get('cond_quest_id'), s.get('cond_quest_phase'))]
    if number is None:
        for n in record['noble_phantasms']:
            lines += ['', '宝具 · %s · ID %s · strengthStatus=%s' %
                      (n['name'], n['np_id'], n.get('strength_status')), n.get('detail', '')]
    lines += ['', '来源：' + record.get('source_url', ''),
              '快照 SHA256：' + record['source_sha256'],
              '以上版本均为候选，不自动选择强化版本或推断技能目标。']
    return '\n'.join(lines)


def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--atlas', type=Path, default=root.parents[1] / 'atlas')
    parser.add_argument('--region', choices=['JP', 'NA', 'CN', 'TW', 'KR'], default='JP')
    parser.add_argument('--bbc', type=Path, help='Optional same-region servant_info JSON; aliases only')
    args = parser.parse_args()
    data = build_catalog(args.atlas, root, args.region, args.bbc)
    target = root / 'catalog' / 'atlas-local.json'
    staging = target.with_suffix('.tmp')
    staging.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    staging.replace(target)
    print('%d servants, %d skill variants -> %s' %
          (len(data['records']), sum(len(r['skills']) for r in data['records']), target))


if __name__ == '__main__':
    main()
