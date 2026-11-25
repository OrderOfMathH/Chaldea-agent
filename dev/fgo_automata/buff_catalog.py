"""Offline status reference queries. Catalog facts are never live observations.

IDs are scoped by region. Many Buff IDs intentionally share the same icon;
matching an icon cannot establish duration, stacks, target or unique identity.
"""
import json
from pathlib import Path
import sqlite3

VERSION='automata-buff-catalog-1'
DEFAULT=Path(__file__).resolve().parent/'catalog/status/status.sqlite3'


class BuffCatalog:
    def __init__(self,path=DEFAULT):
        self.path=Path(path).resolve()
        self.db=sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True)
        self.db.row_factory=sqlite3.Row
        version=self.db.execute('SELECT value FROM metadata WHERE key=?',('schema_version',)).fetchone()
        if version is None or version[0]!=VERSION:
            self.close();raise ValueError('Unsupported Buff catalog')

    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    def get(self,region,buff_id):
        if type(buff_id) is not int:raise ValueError('Integer Buff ID required')
        row=self.db.execute('SELECT record_json FROM buffs WHERE region=? AND buff_id=?',(region,buff_id)).fetchone()
        return json.loads(row[0]) if row else None

    def search(self,text='',region='JP',buff_type=None,limit=50,offset=0):
        if type(limit) is not int or not 1<=limit<=500 or type(offset) is not int or offset<0:raise ValueError('Invalid result window')
        clauses=['region=?','instr(search_text,?)>0'];args=[region,str(text).casefold()]
        if buff_type is not None:clauses.append('buff_type=?');args.append(buff_type)
        sql=' FROM buffs WHERE '+' AND '.join(clauses)
        count=self.db.execute('SELECT count(*)'+sql,args).fetchone()[0]
        rows=self.db.execute('SELECT record_json'+sql+' ORDER BY buff_id LIMIT ? OFFSET ?',args+[limit,offset]).fetchall()
        return dict(total=count,records=[json.loads(r[0]) for r in rows],schema_version=VERSION,data_only=True)

    def for_icon(self,region,icon_url):
        rows=self.db.execute('SELECT record_json FROM buffs WHERE region=? AND icon_url=? ORDER BY buff_id',(region,icon_url)).fetchall()
        records=[json.loads(r[0]) for r in rows]
        return dict(status='catalog_candidates' if records else 'unknown',candidates=records,
                    unique_catalog_match=len(records)==1,live_buff_id=None,duration=None,stacks=None,
                    observed=False,verified_for_execution=False,
                    reason='icon_shared_or_context_unverified')

    def icon_asset(self,icon_url):
        """Return cached reference art; this does not bless a CV template."""
        if not hasattr(self,'_assets'):
            manifest=self.path.parent/'icon-assets.json'
            self._assets={r['url']:r for r in json.loads(manifest.read_text(encoding='utf-8'))['icons']}
        row=self._assets.get(icon_url)
        if row is None or row['status']!='ok':return None
        path=(self.path.parent/row['file']).resolve()
        if self.path.parent not in path.parents:raise ValueError('Icon path outside catalog')
        if not path.is_file():return None
        return dict(path=str(path),sha256=row['sha256'],width=row['width'],height=row['height'],
                    reference_art=True,recognition_verified=False)


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',type=Path,default=DEFAULT)
    parser.add_argument('--region',default='JP',choices=('JP','NA','CN','TW','KR'))
    parser.add_argument('--id',type=int)
    parser.add_argument('--search',default='')
    parser.add_argument('--type')
    parser.add_argument('--limit',type=int,default=10)
    parser.add_argument('--out',type=Path,help='Save a UTF-8 JSON result')
    args=parser.parse_args()
    with BuffCatalog(args.db) as catalog:
        result=catalog.get(args.region,args.id) if args.id is not None else catalog.search(args.search,args.region,args.type,args.limit)
    if args.out:args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    import sys
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
