"""Normalize saved Atlas/Chaldea/Mooncell snapshots; never downloads or observes."""
from collections import defaultdict,Counter
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urljoin,unquote

from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1];APP=ROOT/'dev/fgo_automata'
RAW=ROOT/'research/buff_data_20261026';OUT=APP/'catalog/status'
sys.path.insert(0,str(APP))
from buff_catalog import VERSION


def load(name):return json.loads((RAW/(name+'.json')).read_text(encoding='utf-8'))
def write(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_mooncell(source):
    doc=source['parse'];soup=BeautifulSoup(doc['text']['*'],'html.parser')
    rows=[]
    for ti,table in enumerate(soup.select('table.wikitable')):
        section=table.find_previous(['h2','h3','h4'])
        category=section.get_text(' ',strip=True).replace('[编辑]','').strip() if section else None
        parent=table.find_previous('h2')
        group=parent.get_text(' ',strip=True).replace('[编辑]','').strip() if parent else None
        for ri,row in enumerate(table.find_all('tr')):
            cells=row.find_all('td',recursive=False)
            if len(cells)!=2:continue
            text=cells[1].get_text('\n',strip=True)
            # Full cell text, notes, alternative/obsolete icons are retained.
            title=text.split('\n',1)[0]
            icons=[]
            for im in cells[0].find_all('img'):
                anchor=im.find_parent('a');source_url=im.get('srcset','').split(' ')[0] or im.get('src')
                icons.append(dict(url=urljoin('https://fgo.wiki/',source_url),thumbnail_url=urljoin('https://fgo.wiki/',im.get('src','')),
                    file_page=urljoin('https://fgo.wiki/',anchor.get('href','')) if anchor else None,
                    declared_size=[im.get('width'),im.get('height')]))
            rows.append(dict(wiki_key='mooncell:%s:%s:%s'%(doc['revid'],ti,ri),name_cn=title,text_cn=text,
                category=category,group=group,anchor=row.get('id'),icons=icons,
                icon_notes=cells[0].get_text(' ',strip=True),has_strikethrough=bool(row.find(['s','del'])),
                source_revision=doc['revid'],source_url='https://fgo.wiki/w/'+unquote('%E7%8A%B6%E6%80%81%E4%B8%80%E8%A7%88')+'?oldid='+str(doc['revid']),
                license='CC-BY-NC-SA-4.0 for wiki text; game assets separately owned',atlas_candidates=[]))
    return rows


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    coverage=load('atlas-coverage');names=load('chaldea-buff-names');details=load('chaldea-buff-detail')
    revision=load('reference-manifest')['revisions']['data']
    enums=load('chaldea-enums');type_names=enums.get('buff_type',{})
    raw_regions={r:load('atlas-'+r+'-buffs') for r in coverage['regions']}
    jp={b['id']:b for b in raw_regions['JP']}
    functions=defaultdict(list);chaldea_buffs={};chaldea_conflicts=[]
    for func in load('chaldea-base-functions'):
        for buff in func.get('buffs',[]):
            bid=buff['id'];functions[bid].append(func['funcId'])
            if bid in chaldea_buffs and chaldea_buffs[bid]!=buff:chaldea_conflicts.append(bid)
            chaldea_buffs[bid]=buff
    records=[];icons=defaultdict(lambda:dict(record_keys=[],wiki_keys=[]));types=Counter()
    for region,buffs in raw_regions.items():
        seen=set()
        for buff in buffs:
            bid=buff['id']
            if bid in seen:raise ValueError('Duplicate regional Buff ID')
            seen.add(bid)
            canonical=jp.get(bid,{})
            name_jp=canonical.get('originalName',canonical.get('name'))
            detail_jp=canonical.get('detail')
            translated=dict(names.get(name_jp,{}));translated_details=dict(details.get(detail_jp,{}))
            if name_jp:translated['JP']=name_jp
            if detail_jp:translated_details['JP']=detail_jp
            # Native fields and mapped names are separate; CN here is a UI
            # translation, never a claim about the player's installed region.
            key=region+':'+str(bid)
            record=dict(record_key=key,region=region,buff_id=bid,name_native=buff.get('name'),
                detail_native=buff.get('detail'),name_jp=name_jp,name_cn=translated.get('CN'),
                names=translated,details=translated_details,buff_type=buff['type'],type_names=type_names.get(buff['type'],{}),
                display_name=translated.get('CN') or type_names.get(buff['type'],{}).get('CN') or name_jp or buff.get('name') or buff['type'],
                display_name_kind='translated_buff_name' if translated.get('CN') else 'translated_type_fallback' if type_names.get(buff['type'],{}).get('CN') else 'native_name_or_type_enum',
                chinese_name_exact=bool(translated.get('CN')),
                icon_url=buff.get('icon'),atlas_raw=buff,
                icon_kind='placeholder' if (buff.get('icon') or '').endswith('/bufficon_0.png') else 'asset_reference' if buff.get('icon') else 'none_declared',
                used_in_chaldea_base_functions=bid in chaldea_buffs if region=='JP' else None,
                function_ids_jp=sorted(set(functions.get(bid,[]))) if region=='JP' else [],
                source=dict(atlas_snapshot='atlas-'+region+'-buffs.json',atlas_snapshot_sha256=coverage['regions'][region]['sha256'],
                    chaldea_data_commit=revision['commit_sha'],chaldea_data_git_tree=revision['tree_sha'],translation_method='exact_jp_name_or_detail_key'),
                observation=dict(status='reference_only',live_buff_id=None,duration=None,stacks=None,target=None,verified_for_execution=False))
            records.append(record);types[(region,buff['type'])]+=1
            if record['icon_url']:icons[record['icon_url']]['record_keys'].append(key)
    wiki=parse_mooncell(load('mooncell-parse'))
    by_name=defaultdict(list)
    for record in records:
        if record['region']=='JP' and record['name_cn']:by_name[record['name_cn']].append(record['record_key'])
    for row in wiki:
        row['atlas_candidates']=by_name.get(row['name_cn'],[])
        row['mapping_method']='exact_translated_name_candidates_only'
        for icon in row['icons']:icons[icon['url']]['wiki_keys'].append(row['wiki_key'])
    with (OUT/'buffs.jsonl').open('w',encoding='utf-8') as f:
        for record in records:f.write(json.dumps(record,ensure_ascii=False,separators=(',',':'))+'\n')
    with (OUT/'buffs.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['record_key','region','buff_id','display_name','name_cn','name_jp','name_native','buff_type','detail_native','icon_url']
        writer=csv.DictWriter(f,fields,extrasaction='ignore');writer.writeheader();writer.writerows(records)
    write(OUT/'mooncell-statuses.json',wiki)
    write(OUT/'buff-types.json',dict(schema_version=VERSION,names=type_names,counts=[dict(region=r,buff_type=t,count=n) for (r,t),n in sorted(types.items())],atlas_actions=load('atlas-buff-actions')))
    write(OUT/'icon-index.json',[dict(url=url,**value) for url,value in sorted(icons.items())])
    missing=[b for bid,b in chaldea_buffs.items() if bid not in jp]
    write(OUT/'chaldea-only-buffs.json',missing)
    database=OUT/'status.sqlite3'
    # Rebuild only this tool's derived database, never the existing plan or Atlas library.
    with sqlite3.connect(database) as db:
        db.executescript('DROP TABLE IF EXISTS buffs; DROP TABLE IF EXISTS metadata; CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE buffs(region TEXT,buff_id INTEGER,buff_type TEXT,icon_url TEXT,search_text TEXT,record_json TEXT,PRIMARY KEY(region,buff_id)); CREATE INDEX buff_icons ON buffs(region,icon_url); CREATE INDEX buff_types ON buffs(region,buff_type);')
        db.execute('INSERT INTO metadata VALUES (?,?)',('schema_version',VERSION))
        for row in records:
            searchable=json.dumps([row['buff_id'],row['names'],row['name_native'],row['details'],row['detail_native'],row['buff_type'],row['type_names']],ensure_ascii=False).casefold()
            db.execute('INSERT INTO buffs VALUES (?,?,?,?,?,?)',(row['region'],row['buff_id'],row['buff_type'],row['icon_url'],searchable,json.dumps(row,ensure_ascii=False,separators=(',',':'))))
    summary=dict(schema_version=VERSION,regions={r:dict(records=len(b),actual_types=len({x['type'] for x in b}),**{k:v for k,v in coverage['regions'][r].items() if k in ('failed_types','all_documented_types_queried','conflicting_ids')}) for r,b in raw_regions.items()},
        total_regional_records=len(records),unique_buff_ids=len({r['buff_id'] for r in records}),
        jp_chinese_names=sum(bool(r['name_cn']) for r in records if r['region']=='JP'),
        jp_unnamed=sum(not r['name_jp'] for r in records if r['region']=='JP'),
        jp_placeholder_icons=sum(r['icon_kind']=='placeholder' for r in records if r['region']=='JP'),
        wiki_rows=len(wiki),wiki_images=sum(len(r['icons']) for r in wiki),wiki_revision=load('mooncell-parse')['parse']['revid'],
        wiki_exact_name_candidate_rows=sum(bool(r['atlas_candidates']) for r in wiki),
        icon_urls=len(icons),shared_icon_urls=sum(len(v['record_keys'])>1 for v in icons.values()),
        chaldea_embedded_buffs=len(chaldea_buffs),chaldea_only_buffs=len(missing),chaldea_conflicting_ids=sorted(set(chaldea_conflicts)),
        data_only=True,recognition_verified=False,game_actions=0)
    write(OUT/'coverage.json',summary)
    write(OUT/'source-hashes.json',{str(p.relative_to(ROOT)):sha(p) for p in sorted(RAW.glob('*.json'))})
    print(json.dumps(summary,ensure_ascii=True,indent=2))


if __name__=='__main__':main()
