"""Read-only JP support screenshot candidates, independent of display assets.

Uses frame-bound evidence and the existing support policy. Never clicks, starts
a controller, promotes itself to verified_adapter, or guesses a missing field.
"""
import hashlib
from copy import deepcopy
import json
from pathlib import Path
import time
from urllib.request import build_opener

import cv2
import numpy as np
from support_mash_cv import (_support_score_anchor_from_row_anchor,
    _support_panel_kind_from_anchor, _support_skill_slots_from_anchor,
    _read_support_skill_level_info_from_icon)
from support_policy import freeze_support, match_support_requirements, digest
from display_assets import AtlasRedirect

ROOT=Path(__file__).resolve().parent
ASSETS=ROOT/'recognition/support'


def read_image(path,flags=cv2.IMREAD_COLOR):
    raw=Path(path).read_bytes()
    if len(raw)>32*1024*1024:raise ValueError('图片过大')
    image=cv2.imdecode(np.frombuffer(raw,dtype=np.uint8),flags)
    if image is None or image.shape[0]*image.shape[1]>16000000:raise ValueError('图片无法读取或尺寸过大')
    return image


def gray(image):
    return cv2.cvtColor(image,cv2.COLOR_BGR2GRAY) if image.ndim==3 else image


def crop(image,box):
    x,y,w,h=[int(round(v)) for v in box]
    if w<2 or h<2 or x<0 or y<0 or x+w>image.shape[1] or y+h>image.shape[0]:return None
    return image[y:y+h,x:x+w]


def score_template(region,template,scales=(1.0,)):
    best=dict(score=0.0,box=None)
    if region is None or template is None:return best
    region=gray(region);template=gray(template)
    for scale in scales:
        w=max(2,int(round(template.shape[1]*scale)));h=max(2,int(round(template.shape[0]*scale)))
        if w>region.shape[1] or h>region.shape[0]:continue
        ref=cv2.resize(template,(w,h),interpolation=cv2.INTER_AREA)
        if ref.std()<5 or region.std()<5:continue
        result=cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED)
        _,score,_,point=cv2.minMaxLoc(result)
        if np.isfinite(score) and score>best['score']:best=dict(score=float(score),box=[point[0],point[1],w,h])
    return best


def prepare_ce_templates(root,identities):
    """Explicitly requested CE artwork only; never treats display portraits as templates."""
    raw_path=Path(root).parents[1]/'atlas/nice_equip.json'
    records={r['id']:r for r in json.loads(raw_path.read_text(encoding='utf-8'))}
    outcomes=[]
    for identity in sorted(set(identities)):
        record=records.get(identity)
        if not record:outcomes.append(dict(id=identity,error='资料ID不存在'));continue
        url=record.get('extraAssets',{}).get('equipFace',{}).get('equip',{}).get(str(identity))
        expected='https://static.atlasacademy.io/JP/EquipFaces/f_%s0.png'%identity
        if url!=expected:outcomes.append(dict(id=identity,error='没有明确EquipFaces关联'));continue
        folder=Path(root)/'recognition/support/equip';folder.mkdir(parents=True,exist_ok=True)
        path=folder/('%s.png'%identity)
        try:
            if path.is_file() and path.with_suffix('.json').is_file():
                meta=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
                if (meta.get('id')==identity and meta.get('region')=='JP' and meta.get('url')==url and
                        meta.get('sha256')==hashlib.sha256(path.read_bytes()).hexdigest()):
                    outcomes.append(dict(id=identity,cached=True));continue
            with build_opener(AtlasRedirect()).open(url,timeout=8) as response:
                if response.geturl()!=url:raise ValueError('来源已改变')
                raw=response.read(8*1024*1024+1)
            if len(raw)>8*1024*1024:raise ValueError('素材过大')
            im=cv2.imdecode(np.frombuffer(raw,dtype=np.uint8),cv2.IMREAD_COLOR)
            if im is None or im.shape[:2]!=(68,150):raise ValueError('礼装条形素材尺寸不符')
            tmp=path.with_suffix('.tmp');tmp.write_bytes(raw);tmp.replace(path)
            meta=dict(id=identity,region='JP',url=url,sha256=hashlib.sha256(raw).hexdigest(),size=[150,68],
                      source_sha256=hashlib.sha256(raw_path.read_bytes()).hexdigest(),purpose='recognition_candidate_only')
            path.with_suffix('.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
            outcomes.append(dict(id=identity,cached=False))
        except Exception as exc:outcomes.append(dict(id=identity,error=str(exc)))
    return outcomes


def required_ce_ids(plan):
    conditions=plan.get('support_conditions') or {}
    return [rule['value'] for key,rule in conditions.items()
            if key in ('craft_essence_id','ce_slot2_id','ce_slot3_id') and rule.get('mode')=='eq']


class SupportVision:
    def __init__(self,root=ROOT):
        self.root=Path(root);self.assets=self.root/'recognition/support';self.cache={}
        self.manifest=json.loads((self.assets/'manifest.json').read_text(encoding='utf-8'))
        for name,entry in self.manifest['entries'].items():
            path=(self.assets/name).resolve()
            if self.assets.resolve() not in path.parents or hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']:
                raise ValueError('识别模板完整性检查失败：'+name)
        self.profile='jp-support-2560-anchors-v1'

    def template(self,key):
        if key not in self.cache:
            path=self.assets/(key+'.png');entry=self.manifest['entries'].get(key+'.png')
            if entry is None or hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']:
                raise ValueError('识别模板未登记或哈希改变：'+key)
            self.cache[key]=read_image(path)
        return self.cache[key]

    def anchors(self,image):
        ref=self.template('screen_support/button_support_form_confirm')
        ref=cv2.resize(gray(ref),(round(ref.shape[1]/2),round(ref.shape[0]/2)))
        box=[1075,175,130,545];region=crop(image,box)
        result=cv2.matchTemplate(gray(region),ref,cv2.TM_CCOEFF_NORMED);rows=[]
        for _ in range(5):
            _,score,_,point=cv2.minMaxLoc(result)
            if score<.82:break
            x,y=point;absolute=[box[0]+x,box[1]+y,ref.shape[1],ref.shape[0]]
            rows.append(dict(box=absolute,score=float(score)))
            result[max(0,y-70):min(result.shape[0],y+70),:]=-1
        return sorted(rows,key=lambda r:r['box'][1])

    def np_level(self,region):
        scores=[]
        for value in range(1,6):
            hit=score_template(region,self.template('np/%d'%value),(.75,.85,.95,1.0,1.05,1.15,1.25))
            scores.append(dict(value=value,**hit))
        scores.sort(key=lambda r:r['score'],reverse=True)
        best=scores[0];margin=best['score']-scores[1]['score']
        return dict(value=best['value'] if best['score']>=.80 and margin>=.05 else None,
                    score=best['score'],margin=margin,candidates=scores)

    def label_values(self,image,regions,layout):
        """User-reviewed field crops; no tag alone proves the whole row qualified."""
        path=self.assets/'labels.json'
        labels=json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
        groups={}
        for label in labels:
            if label.get('region')!='JP' or label.get('layout')!=layout:continue
            key=label.get('field');box=regions.get(key)
            if box is None:continue
            target=(self.assets/label['file']).resolve()
            if self.assets.resolve() not in target.parents:continue
            if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest()!=label.get('sha256'):continue
            hit=score_template(crop(image,box),read_image(target),(.95,1.0,1.05))
            groups.setdefault(key,[]).append(dict(value=label['value'],label=label['id'],**hit))
        results={}
        for key,items in groups.items():
            items.sort(key=lambda x:x['score'],reverse=True);best=items[0]
            competing=[i['score'] for i in items[1:] if i['value']!=best['value']]
            if best['score']>=.94 and (not competing or best['score']-max(competing)>=.06):results[key]=best
        return results

    def ce(self,image,box,identity):
        result=dict(value=None,score=0.0,reason='缺少独立礼装识别素材')
        path=self.assets/'equip'/('%s.png'%identity)
        if not path.exists() or not path.with_suffix('.json').exists():return result
        meta=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
        if (meta.get('id')!=identity or meta.get('region')!='JP' or
                meta.get('url')!='https://static.atlasacademy.io/JP/EquipFaces/f_%s0.png'%identity or
                hashlib.sha256(path.read_bytes()).hexdigest()!=meta.get('sha256')):
            result['reason']='礼装模板校验失败';return result
        ref=read_image(path)[13:-13,:]
        ref=cv2.resize(ref,(156,44),interpolation=cv2.INTER_AREA)
        hit=score_template(crop(image,box),ref,(.90,.95,1.0))
        result.update(value=identity if hit['score']>=.88 else None,score=hit['score'],
                      reason='礼装图像匹配（候选）' if hit['score']>=.88 else '该槽图像未达到所选礼装的匹配阈值')
        return result

    def mlb(self,region):
        # Use the source alpha mask. Transparent corners are not black pixels
        # on the screen. Require both colour similarity and shape correlation.
        if region is None:return dict(value=None,score=0.0,shape=0.0)
        raw=read_image(self.assets/'shared/icon_mlb_mark.png',cv2.IMREAD_UNCHANGED)
        best=dict(value=None,score=0.0,shape=0.0)
        for scale in (.35,.40,.45,.50,.55):
            ref=cv2.resize(raw,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            if ref.shape[0]>region.shape[0] or ref.shape[1]>region.shape[1]:continue
            mask=(ref[:,:,3]>128).astype('uint8')*255
            color=cv2.matchTemplate(region,ref[:,:,:3],cv2.TM_CCORR_NORMED,mask=mask)
            shape=cv2.matchTemplate(region,ref[:,:,:3],cv2.TM_CCOEFF_NORMED,mask=mask)
            valid=np.isfinite(color)&np.isfinite(shape)&(color>=.95)&(shape>=.50)
            if valid.any():
                candidates=np.where(valid,color,-1);_,score,_,(x,y)=cv2.minMaxLoc(candidates)
                if score>best['score']:best=dict(value=True,score=float(score),shape=float(shape[y,x]))
        return best

    def analyze(self,image_path,plan,context=None,list_generation='offline-1',captured_ms=None,*,support_snapshot=None):
        start=time.monotonic();original=read_image(image_path)
        h,w=original.shape[:2]
        if abs(w/h-16/9)>.02:raise ValueError('需要完整16:9日服截图；裁图/黑边须先核对，不能猜坐标')
        image=cv2.resize(original,(1280,720),interpolation=cv2.INTER_AREA)
        frame_hash=hashlib.sha256(Path(image_path).read_bytes()).hexdigest()
        scene_hit=score_template(crop(image,[0,75,90,110]),self.template('shared/screen_support_select'),(.48,.50,.52))
        snapshot=freeze_support(plan) if support_snapshot is None else deepcopy(support_snapshot)
        from support_policy import validate_snapshot
        validate_snapshot(snapshot)
        report=dict(schema_version='support-vision-1',source='experimental_vision',scene='unknown',region='JP',
                    profile=self.profile,frame_id=frame_hash,frame_sha256=frame_hash,list_generation=list_generation,
                    original_size=[w,h],normalized_size=[1280,720],coordinate_space='normalized_image_pixels_not_device_clicks',
                    captured_ms=time.time()*1000 if captured_ms is None else captured_ms,
                    device_dispatch=False,execution_ready=False,policy_sha256=snapshot['sha256'],
                    support_rows=[],row_coverage=[],evaluations=[],evidence={},scene_score=scene_hit['score'],
                    limitations=['本地候选，未授权设备点击','缺失字段保持未知；不由计划值代填','不跨截图合并主动/追加技能面板'])
        report.update({k:(context or {}).get(k) for k in ('run_id','quest_attempt_id','identity_generation')})
        if scene_hit['score']<.85:
            report['reason']='助战页面锚点未确认';return report
        report['scene']='support_list'
        for index,anchor in enumerate(self.anchors(image)):
            x,y,aw,ah=anchor['box']
            complete=y>=190 and y+164<=720
            report['row_coverage'].append(dict(anchor=anchor,box=[24,y-20,1185,184],
                complete=complete,reason='complete_supported_row' if complete else 'clipped_or_header_overlap'))
            if not complete:continue  # clipped rows cannot provide full-field evidence
            rowid='%s:%s:%d'%(list_generation,frame_hash[:12],index)
            row=dict(row_id=rowid,selectable=None,values={},field_evidence_ids={},
                     id_namespaces=dict(servant_id='atlas_svt_id',craft_essence_id='atlas_equip_id',
                                        ce_slot2_id='atlas_equip_id',ce_slot3_id='atlas_equip_id'),
                     box=[24,y-20,1185,184],diagnostics={},regions={},layout='unknown')
            def record(key,value,box,score,method):
                evidence_id=digest(dict(frame=frame_hash,generation=list_generation,row=rowid,key=key,box=box,value=value))
                report['evidence'][evidence_id]=dict(frame_id=frame_hash,list_generation=list_generation,row_id=rowid,
                    field=key,box=box,value=value,score=score,method=method)
                if value is not None:row['values'][key]=value;row['field_evidence_ids'][key]=evidence_id
                row['diagnostics'][key]=dict(value=value,score=score,method=method)
            # Positive ribbon evidence only. Absence never proves non-Grand.
            badgebox=[30,y+137,180,32]
            grand_score=max(score_template(crop(image,badgebox),self.template('screen_support/'+key),(.48,.5,.52))['score']
                for key in ('text_grand_servant_support_bottom_line','text_grand_servant_support_bottom_line_2'))
            grand=grand_score>=.82;row['layout']='grand' if grand else 'ordinary_candidate'
            record('grand',True if grand else None,badgebox,grand_score,'grand_ribbon')
            npbox=[335,y+95,490,57];row['regions']['np_level']=npbox
            npinfo=self.np_level(crop(image,npbox));record('np_level',npinfo['value'],npbox,npinfo['score'],'np_template_competition')
            row['diagnostics']['np_level'].update(margin=npinfo['margin'],candidates=npinfo['candidates'])
            a=dict(x=x/1280.0,y=y/720.0,w=aw/1280.0,h=ah/720.0,source='buttonTemplate')
            scoreanchor=_support_score_anchor_from_row_anchor(a)
            panel=_support_panel_kind_from_anchor(image,scoreanchor);row['skill_panel']=panel
            if panel is not None:
                for slot,r in enumerate(_support_skill_slots_from_anchor(scoreanchor,panel),1):
                    box=[r['x']*1280,r['y']*720,r['w']*1280,r['h']*720];icon=crop(image,box)
                    info=_read_support_skill_level_info_from_icon(icon) if icon is not None else dict(level=None,score=0,source='clipped')
                    key=('append' if panel=='append' else 'skill')+str(slot);row['regions'][key]=box
                    # The upstream generic fallback can read a white-on-white
                    # "10" as "1". Preserve that diagnostic but never accept it.
                    accepted=info['source'] in ('support_template','support_template10') and info['score']>=.70
                    record(key,info['level'] if accepted else None,box,info['score'],'mash_'+info['source'])
                    if not accepted:row['diagnostics'][key].update(raw_candidate=info['level'],reason='专用数字证据不足，通用回退不放行')
            row['regions'].update(servant_id=[42,y+10,170,128],servant_level=[40,y-18,175,35],
                                  relation=[1165,y+48,40,110],class_name=[35,y-20,45,50],ascension=[42,y+10,170,128])
            for slot in range(1,4 if grand else 2):
                box=[220,y+14+(slot-1)*46,170,50] if grand else [34,y+113,190,59]
                key='craft_essence_id' if slot==1 else 'ce_slot%d_id'%slot
                mlb='mlb' if slot==1 else 'ce_slot%d_mlb'%slot
                row['regions'][key]=box;row['regions'][mlb]=[box[0]+box[2]-35,box[1],35,box[3]]
                rule=snapshot['conditions'].get(key,{})
                if rule.get('mode')=='eq':
                    info=self.ce(image,box,rule['value']);record(key,info['value'],box,info['score'],'equipface_artwork')
                    row['diagnostics'][key]['reason']=info['reason']
                hit=self.mlb(crop(image,row['regions'][mlb]))
                record(mlb,hit['value'],row['regions'][mlb],hit['score'],'mlb_positive_only')
                row['diagnostics'][mlb]['shape']=hit['shape']
            for key,hit in self.label_values(image,row['regions'],row['layout']).items():
                # Conflicting independent readers must not resolve in favor of a label.
                previous=row['values'].get(key)
                if previous is not None and previous!=hit['value']:
                    row['values'].pop(key,None);row['field_evidence_ids'].pop(key,None)
                    row['diagnostics'][key]['conflict']='reference_label';continue
                record(key,hit['value'],row['regions'][key],hit['score'],'reviewed_reference:'+hit['label'])
            report['support_rows'].append(row)
            # This evaluates requirements only. Actual selectable state remains unverified.
            evaluation=match_support_requirements(snapshot,row)
            evaluation.update(row_id=rowid,scope='requirements_only',execution_ready=False)
            report['evaluations'].append(evaluation)
        report['elapsed_ms']=round((time.monotonic()-start)*1000,2)
        report['reason']='逐字段候选已生成；可选性和设备适配未验收，不能自动借用'
        return report


def save_reference_label(image_path,report,row_id,field,value,root=ROOT):
    """Explicit user assignment of one cropped field; not blanket row approval."""
    from party_loadout import validate_condition
    validate_condition(field,dict(mode='eq',value=value))
    if hashlib.sha256(Path(image_path).read_bytes()).hexdigest()!=report['frame_sha256']:
        raise ValueError('截图已改变，请重新识别')
    row=next(r for r in report['support_rows'] if r['row_id']==row_id)
    if field not in row['regions']:raise ValueError('该行没有此字段的完整识别区域')
    image=cv2.resize(read_image(image_path),(1280,720),interpolation=cv2.INTER_AREA)
    patch=crop(image,row['regions'][field])
    if patch is None:raise ValueError('区域不完整')
    identity=digest(dict(frame=report['frame_sha256'],row=row_id,field=field,value=value))
    directory=Path(root)/'recognition/support';(directory/'labels').mkdir(parents=True,exist_ok=True)
    filename='labels/'+identity+'.png';ok,encoded=cv2.imencode('.png',patch)
    if not ok:raise ValueError('无法写入标签图像')
    (directory/filename).write_bytes(encoded.tobytes())
    entry=dict(id=identity,field=field,value=value,region='JP',layout=row['layout'],file=filename,
               sha256=hashlib.sha256(encoded.tobytes()).hexdigest(),source_frame=report['frame_sha256'],
               annotation='user_assigned_reference',independent_validation=False)
    path=directory/'labels.json';labels=json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
    labels=[l for l in labels if l['id']!=identity]+[entry]
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(labels,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)
    return entry


def main():
    import argparse
    parser=argparse.ArgumentParser(description='Offline support screenshot review; no game input')
    parser.add_argument('--image',required=True);parser.add_argument('--plan',required=True)
    parser.add_argument('--output',required=True);parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--label-report');parser.add_argument('--label-row');parser.add_argument('--label-field');parser.add_argument('--label-value')
    args=parser.parse_args()
    plan=json.loads(Path(args.plan).read_text(encoding='utf-8-sig'));folder=Path(args.output);folder.mkdir(parents=True,exist_ok=True)
    if args.label_report:
        save_reference_label(args.image,json.loads(Path(args.label_report).read_text(encoding='utf-8')),
                             args.label_row,args.label_field,json.loads(args.label_value))
    prepared=prepare_ce_templates(ROOT,required_ce_ids(plan)) if args.prepare else []
    report=SupportVision().analyze(args.image,plan)
    report['prepared_assets']=prepared
    overlay=cv2.resize(read_image(args.image),(1280,720),interpolation=cv2.INTER_AREA)
    for i,(row,evaluation) in enumerate(zip(report['support_rows'],report['evaluations']),1):
        x,y,w,h=[int(v) for v in row['box']];color=(0,100,240) if evaluation['status']=='mismatch' else (0,190,220)
        cv2.rectangle(overlay,(x,y),(x+w,y+h),color,2)
        cv2.putText(overlay,'Row %d NP=%s %s (candidate)'%(i,row['values'].get('np_level','?'),evaluation['status']),
                    (x+10,y+20),cv2.FONT_HERSHEY_SIMPLEX,.6,color,2)
    ok,png=cv2.imencode('.png',overlay)
    if ok:(folder/'overlay.png').write_bytes(png.tobytes())
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
