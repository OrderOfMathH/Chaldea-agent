"""Opt-in field reader: preserve v3 and fix clipped MLB search in its CE row.

Frame-local row occurrences require current complete, undimmed row pixels.
They are not permanent friend IDs, source admission, clocks or input grants.
The same existing alpha template and thresholds run on the complete CE strip.
"""
import cv2
import time
import json
from support_navigation03_v3 import SupportNavigation03
from support_vision import read_image,crop,score_template
from support_policy import digest,freeze_support,match_support_requirements

VERSION='support-fields03-10-class-foreground01'


class SupportFields03(SupportNavigation03):
    def label_hit(self,region,ref,mask):
        if mask is None:return score_template(region,ref,(1.,))
        import numpy as np
        h,w=ref.shape[:2]
        if region is None or region.shape[0]<h or region.shape[1]<w:
            return dict(score=0.,box=None,reason='incomplete_class_label_roi')
        scores=cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED,mask=mask)
        finite=np.isfinite(scores)
        if not finite.any():
            return dict(score=0.,box=None,reason='class_label_correlation_undefined')
        scores[~finite]=-1
        _,score,_,(x,y)=cv2.minMaxLoc(scores)
        return dict(score=score,box=[x,y,w,h])

    def current_row(self,image,row,report):
        """Current occurrence, not a permanent friend ID or borrow result.

        mash support.rs anchors the hit just LEFT of the detail button. Reuse
        our existing anchor detector; require its undimmed colour and the
        complete row before exposing that hit area. See third_party/Mash-LICENSE.txt.
        """
        import numpy as np
        matches=[c for c in report['row_coverage'] if c['box']==row['box'] and c['complete']]
        row.update(candidate_id=None,selectable=None,selection_rect=None)
        proof=dict(reason='current_complete_unoccluded_row_required',anchor=None,color_error=None)
        row['diagnostics']['current_row']=proof
        if report['scene']!='support_list' or not report['list_generation'] or len(matches)!=1:return
        if not report['navigation03']['refresh']['present']:return
        anchor=matches[0]['anchor'];box=anchor['box'];patch=crop(image,box)
        ref=self.reader.template('screen_support/button_support_form_confirm')
        ref=cv2.resize(ref,(box[2],box[3]),interpolation=cv2.INTER_AREA)
        error=float(np.abs(patch.astype('float32')-ref.astype('float32')).mean())
        x,y,w,h=box;hit=[round(x-.030*1280)-8,round(y+h/2)-8,16,16]
        # Exact anchor colour rejects dimmed dialogs even where correlation
        # alone remains high. The hit is outside the detail button and inside
        # this complete row; no name/plan determines whether the row is enabled.
        visible=crop(image,hit);brightness=float(np.median(cv2.cvtColor(visible,cv2.COLOR_BGR2HSV)[:,:,2]))
        proof.update(anchor=anchor,color_error=error,hit_brightness=brightness,hit=hit)
        if error>20 or brightness<160:return
        rx,ry,rw,rh=row['box']
        if not (rx<=hit[0] and ry<=hit[1] and hit[0]+16<=rx+rw and hit[1]+16<=ry+rh):return
        eid=digest(dict(frame=report['frame_sha256'],generation=report['list_generation'],row=row['row_id'],
            anchor=box,hit=hit,version=VERSION))
        report['evidence'][eid]=dict(frame_id=report['frame_id'],list_generation=report['list_generation'],
            row_id=row['row_id'],field='selectable',box=hit,value=True,method='complete_undimmed_current_row_anchor')
        row.update(candidate_id=eid,selectable=True,selection_rect=hit,selection_evidence_id=eid)
        proof['reason']='current_row_hit_not_borrow_success'

    def basic_labels(self,image,row,report,native_image):
        """Same-row native field candidates; no track or selection permission."""
        from basic_faces03 import ASSETS
        from support_navigation03_v3 import sha
        import numpy as np
        if row['layout']!='grand':return
        if not hasattr(self,'basic_labels_cache'):
            entries=json.loads((ASSETS/'manifest.json').read_bytes())['support_fields']
            self.basic_labels_cache=[]
            for entry in entries:
                path=ASSETS/entry['file']
                if sha(path)!=entry['sha256']:raise ValueError('basic_support_label_changed')
                ref=read_image(path);mask=None
                if entry['field']=='class_name':
                    # The old rectangle includes animated blue Grand rays.
                    # Select the original gold/cream glyph, then remove its
                    # mixed antialias boundary. No current-frame pixels train it.
                    b,g,r=np.moveaxis(ref.astype('int16'),2,0)
                    mask=((r>b+5)&(g>b+5)).astype('uint8')*255
                    mask=cv2.erode(mask,np.ones((3,3),np.uint8))
                self.basic_labels_cache.append((entry,ref,mask))
        y=row['box'][1]
        row['regions'].update(class_name=[35,y,65,60],relation=[1118,y+116,75,62])
        for entry,ref,mask in self.basic_labels_cache:
            field=entry['field']
            if field.startswith('skill') and row.get('skill_panel')!='owned':continue
            box=row['regions'][field];region=crop(image,box);hit=self.label_hit(region,ref,mask)
            phase=[0,0]
            # A one-native-pixel scroll changes the 2:1 sampling phase. Search
            # the four actual pixel grids, without interpolation/threshold changes.
            # Other resolutions retain their original normalized path.
            if native_image.shape[:2]==(1440,2560):
                x,y,w,h=[round(v) for v in box]
                for dy,dx in ((0,1),(1,0),(1,1)):
                    raw=crop(native_image,[2*x+dx,2*y+dy,2*w,2*h])
                    if raw is None:continue
                    sampled=cv2.resize(raw,(w,h),interpolation=cv2.INTER_AREA)
                    candidate=self.label_hit(sampled,ref,mask)
                    if candidate['score']>hit['score']:hit,region,phase=candidate,sampled,[dx,dy]
            error=None
            if hit['box']:
                delta=np.abs(crop(region,hit['box']).astype('float32')-ref.astype('float32'))
                error=float(delta[mask>0].mean() if mask is not None else delta.mean())
            present=hit['score']>=.975 and error is not None and error<=12
            row['diagnostics']['basic_'+field]=dict(hit,color_error=error,present=present,
                sampling_phase_native_xy=phase,
                template_foreground='source_gold_glyph_eroded_1px' if mask is not None else 'complete_rectangle',
                template_sha256=entry['sha256'],independent_validation=False,source_frame_sha256=entry['source_frame_sha256'])
            if not present:continue
            value=entry['value'];prior=row['values'].get(field)
            if prior is not None and prior!=value:
                row['values'].pop(field,None);row['field_evidence_ids'].pop(field,None)
                row['diagnostics'].setdefault(field,{})['conflict']='native_field_label';continue
            eid=digest(dict(frame=report['frame_sha256'],generation=report['list_generation'],row=row['row_id'],
                field=field,box=box,asset=entry['sha256'],version=VERSION))
            report['evidence'][eid]=dict(frame_id=report['frame_id'],list_generation=report['list_generation'],
                row_id=row['row_id'],field=field,box=box,value=value,score=hit['score'],
                method='native_field_label_candidate_not_independent_acceptance',template_sha256=entry['sha256'])
            row['values'][field]=value;row['field_evidence_ids'][field]=eid

    def analyze(self,path,plan,*,list_generation=None,support_snapshot=None):
        started=time.perf_counter()
        report=super().analyze(path,plan,list_generation=list_generation,support_snapshot=support_snapshot)
        native_image=read_image(path)
        image=cv2.resize(native_image,(1280,720),interpolation=cv2.INTER_AREA)
        snapshot=freeze_support(plan) if support_snapshot is None else support_snapshot
        for row in report['support_rows']:
            if snapshot['conditions'].get('servant_id',{}).get('value')==405900:
                from basic_faces03 import references,match_face
                if not hasattr(self,'basic_face_refs'):
                    self.basic_sift=cv2.SIFT_create();self.basic_matcher=cv2.BFMatcher()
                    self.basic_face_refs=references(self.basic_sift)
                box=row['regions']['servant_id']
                hit=match_face(crop(image,box),self.basic_sift,self.basic_matcher,self.basic_face_refs)
                row['diagnostics']['basic_face']=hit
                value=hit['value'];prior=row['values'].get('servant_id')
                if value is not None and prior is not None and value!=prior:
                    row['values'].pop('servant_id',None);row['field_evidence_ids'].pop('servant_id',None)
                    hit['reason']='independent_identity_conflict'
                elif value is not None:
                    eid=digest(dict(frame=report['frame_sha256'],row=row['row_id'],value=value,box=box,method='basic_Atlas_face'))
                    report['evidence'][eid]=dict(frame_id=report['frame_id'],list_generation=list_generation,row_id=row['row_id'],
                        field='servant_id',box=box,value=value,method='Atlas_face_SIFT_RANSAC_candidate')
                    row['values']['servant_id']=value;row['field_evidence_ids']['servant_id']=eid
                self.basic_labels(image,row,report,native_image)
            # The old rightmost35 ROI cut the LEFT points off the visible star.
            # Use the already located complete CE strip, not another row/portrait.
            for field in ('mlb','ce_slot2_mlb','ce_slot3_mlb'):
                ce='craft_essence_id' if field=='mlb' else field.replace('_mlb','_id')
                box=row['regions'].get(ce)
                if box is None:continue
                # CE search margin extended eight pixels below the row. Keep
                # the field evidence inside this complete row, as required by
                # the original support_fields consumer (not an expanded row).
                box=[box[0],box[1],box[2],min(box[3],row['box'][1]+row['box'][3]-box[1])]
                rule=snapshot['conditions'].get(ce,{})
                if snapshot.get('ce_slot') and rule.get('mode')!='eq':
                    rule=dict(mode='eq',value=snapshot['ce_slot']['id'])
                if rule.get('mode')=='eq':
                    info=self.reader.ce(image,box,rule['value'])
                    row['regions'][ce]=box
                    row['diagnostics'][ce]=dict(info,method='equipface_complete_same_row',search_roi=box)
                    row['values'].pop(ce,None);row['field_evidence_ids'].pop(ce,None)
                    if info['value'] is not None:
                        eid=digest(dict(frame=report['frame_sha256'],generation=list_generation,row=row['row_id'],field=ce,box=box,version=VERSION))
                        report['evidence'][eid]=dict(frame_id=report['frame_id'],list_generation=list_generation,row_id=row['row_id'],
                            field=ce,box=box,value=info['value'],score=info['score'],method='equipface_complete_same_row')
                        row['values'][ce]=info['value'];row['field_evidence_ids'][ce]=eid
                hit=self.reader.mlb(crop(image,box))
                old=row['diagnostics'].get(field)
                row['diagnostics'][field]=dict(hit,method='existing_alpha_template_complete_same_row_CE_strip',
                    previous_narrow_roi=old,search_roi=box,reason='positive_marker' if hit['value'] is True else 'marker_not_established_not_non_MLB')
                row['values'].pop(field,None);row['field_evidence_ids'].pop(field,None)
                row['regions'][field]=box
                if hit['value'] is True:
                    eid=digest(dict(frame=report['frame_sha256'],generation=list_generation,row=row['row_id'],field=field,box=box,version=VERSION))
                    report['evidence'][eid]=dict(frame_id=report['frame_id'],list_generation=list_generation,row_id=row['row_id'],
                        field=field,box=box,value=True,score=hit['score'],method='existing_alpha_template_complete_same_row_CE_strip')
                    row['values'][field]=True;row['field_evidence_ids'][field]=eid
            row['occurrence_id']=row.get('candidate_id')
            self.current_row(image,row,report)
        report['evaluations']=[dict(match_support_requirements(snapshot,r),row_id=r['row_id'],
            scope='requirements_only',execution_ready=False) for r in report['support_rows']]
        report['field_reader_version']=VERSION
        report['elapsed_ms']=(time.perf_counter()-started)*1000
        report['elapsed_scope']='complete_support_wrapper_including_second_decode'
        return report
