"""Refresh ONLY the six video-roster records/assets; never used at editor startup."""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).parent
SAMPLE = [(605200, '蛇女房'), (505500, '久远寺有珠'), (1001800, 'Kazuradrop'),
          (205400, '幼体／提亚马特'), (106500, '领主洛格雷斯'), (1102200, '终结的伊丽莎白')]


def build():
    folder = ROOT / 'catalog'; folder.mkdir(exist_ok=True)
    assets = folder / 'images'; assets.mkdir(exist_ok=True)
    urls = {}
    def asset(url):
        name = hashlib.sha256(url.encode()).hexdigest()[:20] + '.png'
        urls[url] = name
        return 'images/' + name
    records = []
    for sid, label in SAMPLE:
        source = ROOT / 'reference' / ('servant-%d.json' % sid)
        data = json.loads(source.read_text(encoding='utf-8'))
        records.append(dict(svt_id=sid, collection_no=data['collectionNo'], region='JP', class_name=data['className'],
            name=label, original_name=data['name'], cards=[{'1':'A','2':'B','3':'Q'}[str(c)] for c in data['cards']],
            faces={k:asset(v) for k,v in data['extraAssets']['faces']['ascension'].items()},
            skills=[dict(skill_id=s['id'], number=s['num'], name=s['name'], icon=asset(s['icon']),
                         strength_status=s['strengthStatus'], unlock_ascension=s['condLimitCount']) for s in data['skills']],
            noble_phantasms=[dict(np_id=n['id'], name=n['name'], icon=asset(n['icon']),
                                 strength_status=n['strengthStatus']) for n in data['noblePhantasms']],
            source_url='https://api.atlasacademy.io/nice/JP/servant/%d' % sid,
            source_sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
    def download(pair):
        url,name=pair; path=assets/name
        if not path.exists():
            with urlopen(url, timeout=30) as response: path.write_bytes(response.read())
        return dict(url=url, file='images/'+name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    with ThreadPoolExecutor(max_workers=4) as pool:
        images=list(pool.map(download, urls.items()))
    result=dict(schema_version='display-catalog-1', retrieved_on='2026-10-18', region='JP',
                source='Atlas Academy API', purpose='display_only_not_recognition',
                records=records, assets=images)
    (folder/'sample.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('%d servants, %d display images' % (len(records),len(images)))


if __name__ == '__main__': build()
