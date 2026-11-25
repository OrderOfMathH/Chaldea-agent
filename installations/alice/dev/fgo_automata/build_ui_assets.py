"""Build display-only manifests from existing audited local sources. No controller imports."""
import hashlib
import io
import json
import zipfile
from pathlib import Path
from PIL import Image


ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def main():
    project = ROOT.parents[1]
    catalog = read(ROOT / 'catalog/atlas-local.json')
    index = read(project / 'research/maafgo_atlas_asset_index.json')
    audit = read(project / 'research/maafgo_9399e82-audit.json')
    entries, conflicts = {}, []
    def add(url, purpose, region, identity, local=None):
        if not url:
            return
        item = entries.setdefault(url, dict(url=url, purpose=purpose, region=region,
            refs=[], file=None, status='not_cached', source='Atlas snapshot', pixels_verified_against_atlas=False))
        item['refs'].append(identity)
        if local and (ROOT/'catalog'/local).is_file():
            raw = (ROOT/'catalog'/local).read_bytes()
            with Image.open(io.BytesIO(raw)) as im:
                item.update(file=local, size=list(im.size), sha256=hashlib.sha256(raw).hexdigest(),
                            status='cached', source='existing Atlas display cache')
    for r in catalog['records']:
        for asc, url in r.get('portrait_urls', {}).items():
            add(url, 'servant_portrait', r['region'], dict(svt_id=r['svt_id'], ascension=asc))
        for asc, url in r['face_urls'].items():
            add(url, 'servant_face', r['region'], dict(svt_id=r['svt_id'], ascension=asc), r['faces'].get(asc))
        for s in r['skills']:
            add(s.get('icon_url'), 'skill_icon', r['region'], dict(skill_id=s['skill_id']), s.get('icon'))
        for n in r['noble_phantasms']:
            add(n.get('icon_url'), 'np_icon', r['region'], dict(np_id=n['np_id']), n.get('icon'))
    archive = Path(audit['archive'])
    with zipfile.ZipFile(str(archive)) as z:
        prefix = audit['root_directories'][0] + '/'
        for match in index['matches']:
            url = match['atlas_url']; item = entries.get(url)
            if not item or item['region'] != match['atlas_region']:
                conflicts.append(dict(url=url, reason='region_or_url_mismatch')); continue
            raw = z.read(prefix + match['source_path'])
            blob = hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
            if blob != match['source_blob']:
                conflicts.append(dict(url=url, reason='source_blob_changed')); continue
            with Image.open(io.BytesIO(raw)) as im:
                im.load(); size = list(im.size)
            if size != match['png_size']:
                conflicts.append(dict(url=url, reason='size_changed')); continue
            if item['file']:
                continue
            local = 'display-cache/maa/' + Path(match['source_path']).name
            target = ROOT/'catalog'/local; target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or target.read_bytes() != raw:
                target.write_bytes(raw)
            item.update(file=local, size=size, sha256=hashlib.sha256(raw).hexdigest(), status='cached',
                source='MaaFgo exact Atlas URL filename + region + ascension mapping',
                source_path=match['source_path'], source_blob=blob, source_commit=index['source_commit'])
    equip_path = project/'atlas/nice_equip.json'
    digest = hashlib.sha256(equip_path.read_bytes()).hexdigest()
    equips = []
    for r in read(equip_path):
        faces = r.get('extraAssets', {}).get('faces', {}).get('equip', {})
        url = faces.get(str(r['id']))
        graphs = r.get('extraAssets', {}).get('charaGraph', {}).get('equip', {})
        row = dict(id=r['id'], name=r['name'], original_name=r.get('originalName'), region='JP',
            collection_no=r.get('collectionNo'), rarity=r.get('rarity'), max_level=r.get('lvMax'),
            face_url=url, art_url=graphs.get(str(r['id'])), source_sha256=digest,
            effects=[dict(detail=s.get('detail', ''), limit_count=s.get('condLimitCount'),
                          skill_id=s['id']) for s in r.get('skills', [])])
        equips.append(row)
        add(url, 'craft_essence_face', 'JP', dict(equip_id=r['id']))
        add(row['art_url'], 'craft_essence_art', 'JP', dict(equip_id=r['id']))
    masters = {}
    for r in read(project/'atlas/nice_mystic_code.json'):
        urls = r.get('extraAssets', {}).get('item', {})
        masters[str(r['id'])] = urls
        for gender, url in urls.items():
            add(url, 'mystic_code', 'JP', dict(master_id=r['id'], gender=gender))
        for s in r.get('skills', []):
            add(s.get('icon'), 'skill_icon', 'JP', dict(skill_id=s['id']))
    fields = {key: sum(r.get(key) is None or (key != 'rarity' and not r.get(key)) for r in catalog['records'])
              for key in ('class_name', 'rarity', 'noble_phantasms', 'aliases')}
    manifest = dict(schema_version='display-assets-1', purpose='display_only_not_recognition_or_execution',
        source_commit=index['source_commit'], license=index['license'], entries=entries,
        summary=dict(servants=len(catalog['records']), face_associations=len(index['matches']),
                     face_urls=sum(e['purpose']=='servant_face' for e in entries.values()),
                     local_adopted=sum(e['status']=='cached' for e in entries.values()),
                     not_cached=sum(e['status']=='not_cached' for e in entries.values()),
                     conflicts=len(conflicts), missing_fields=fields), conflicts=conflicts)
    for name, data in [('display-assets.json', manifest), ('equipment-local.json',
                      dict(craft_essences=equips, master_images=masters))]:
        (ROOT/'catalog'/name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(manifest['summary'], ensure_ascii=False))


def extend_portraits():
    """Incrementally enrich the shared catalogs; preserve other chats' additions."""
    source=ROOT.parents[1]/'atlas/nice_servant.json'
    raw=source.read_bytes();digest=hashlib.sha256(raw).hexdigest()
    rows={r['id']:r for r in json.loads(raw.decode('utf-8-sig'))}
    catalog=read(ROOT/'catalog/atlas-local.json')
    manifest=read(ROOT/'catalog/display-assets.json')
    for record in catalog['records']:
        if record['source_sha256']!=digest:raise ValueError('Atlas snapshot changed; rebuild and review sources')
        urls=rows[record['svt_id']].get('extraAssets',{}).get('charaGraph',{}).get('ascension',{})
        record['portrait_urls']=urls
        for asc,url in urls.items():
            manifest['entries'].setdefault(url,dict(url=url,purpose='servant_portrait',region=record['region'],
                refs=[dict(svt_id=record['svt_id'],ascension=asc)],file=None,status='not_cached',
                source='Atlas snapshot',source_sha256=digest,pixels_verified_against_atlas=False))
    manifest['summary']['portrait_urls']=sum(e['purpose']=='servant_portrait' for e in manifest['entries'].values())
    for name,value in [('atlas-local.json',catalog),('display-assets.json',manifest)]:
        path=ROOT/'catalog'/name;tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)


if __name__ == '__main__':
    import sys
    if '--extend-portraits' in sys.argv:extend_portraits()
    else:main()
