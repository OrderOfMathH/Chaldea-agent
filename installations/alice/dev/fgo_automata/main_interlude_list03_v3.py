"""Stable glyph features/geometry, not animated-background RGB acceptance."""
from copy import deepcopy
import json
import cv2
import numpy as np
import main_interlude_list03_v1 as old
from support_vision import read_image

APP=old.APP;sha=old.sha;ASSETS=APP/'recognition/main_interlude_list03_v3'
VERSION='main-interlude-list03-3';ROLE=old.ROLE;PURPOSE=old.PURPOSE

class MainInterludeList03(old.MainInterludeList03):
    def __init__(self):
        meta=json.loads((ASSETS/'manifest.json').read_text(encoding='utf-8'))
        if sha(APP/'main_interlude_list03_v1.py')!=meta['base_code_sha256']:raise ValueError('frozen_list_v1_changed')
        super().__init__()
        if self.assets_sha256!=meta['base_assets_sha256']:raise ValueError('frozen_list_v1_assets_changed')
        self.assets_sha256=sha(ASSETS/'manifest.json');self.sift=cv2.SIFT_create(nfeatures=300,contrastThreshold=.01)
        self.glyphs={}
        for key,e in meta['entries'].items():
            p=ASSETS/e['file']
            if sha(p)!=e['sha256']:raise ValueError('list_glyph_asset_changed')
            ref=read_image(p);gray=cv2.cvtColor(ref,cv2.COLOR_BGR2GRAY);mask=np.zeros(gray.shape,np.uint8)
            x,y,w,h=e['feature_mask_xywh'];mask[y:y+h,x:x+w]=255
            kp,desc=self.sift.detectAndCompute(gray,mask)
            if desc is None or len(kp)<40:raise ValueError('reference_glyph_features_missing')
            self.glyphs[key]=(ref,gray,mask,kp,desc)

    def verify_glyphs(self,patch,glyph):
        ref,gray,mask,k1,d1=glyph;g=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
        k2,d2=self.sift.detectAndCompute(g,mask)
        if d2 is None or len(d2)<2:return None
        pairs=cv2.BFMatcher().knnMatch(d1,d2,k=2)
        matches=[p[0] for p in pairs if len(p)==2 and p[0].distance<.7*p[1].distance]
        points=[];targets=[];seen_a=set();seen_b=set()
        # Multiple SIFT orientations at one pixel are ONE physical glyph point.
        for m in sorted(matches,key=lambda m:m.distance):
            a=k1[m.queryIdx].pt;b=k2[m.trainIdx].pt;ka=tuple(np.round(a));kb=tuple(np.round(b))
            if ka in seen_a or kb in seen_b:continue
            seen_a.add(ka);seen_b.add(kb);points.append(a);targets.append(b)
        if len(points)<40:return None
        s=np.float32(points);t=np.float32(targets)
        # Fixed font size/layout: do not fit an unstable affine transform to a
        # 50-pixel-high text strip. Each distinct glyph point must itself agree
        # within 3 feature pixels (1.5 canonical pixels), with no rotation/scale.
        keep=(np.abs(t-s)<=3).all(axis=1);ss=s[keep];tt=t[keep];n=len(ss)
        if n<40:return None
        bins14=np.histogram(ss[:,0],bins=np.linspace(0,420,15))[0];bins6=np.histogram(ss[:,0],bins=np.linspace(0,420,7))[0]
        span=np.ptp(ss,axis=0);delta=np.median(tt-ss,axis=0)
        # SIFT extrema can disappear on one intact glyph under particle light;
        # local glyph completeness is checked by ALL 14 contour bins below,
        # rather than treating a missing detector extremum as missing text.
        geometric=(n/len(s)>=.85 and np.all(bins6>=4) and span[0]>=350 and span[1]>=20
            and np.max(np.abs(delta))<=2)
        if not geometric:return None
        reference_edges=cv2.Canny(gray,40,100);reference_edges[mask==0]=0
        observed_edges=cv2.Canny(g,40,100)
        distances=cv2.distanceTransform((observed_edges==0).astype('uint8'),cv2.DIST_L2,3)
        # 3 pixels in the 2x feature plane = 1.5 canonical pixels. Every
        # horizontal glyph segment must still have its own contour support.
        edge_bins=[float((distances[:,x:x+30][reference_edges[:,x:x+30]>0]<=3).mean()) for x in range(0,420,30)]
        edge_coverage=float((distances[reference_edges>0]<=3).mean())
        if edge_coverage<.985 or min(edge_bins)<.95:return None
        # Only local matched glyph neighbourhoods participate in dim/occlusion
        # photometry; moving diamonds outside the letters cannot dominate it.
        errors=[]
        for a,b in zip(ss,tt):
            x,y=np.round(a).astype(int);xx,yy=np.round(b).astype(int)
            if 2<=x<gray.shape[1]-2 and 2<=y<gray.shape[0]-2 and 2<=xx<g.shape[1]-2 and 2<=yy<g.shape[0]-2:
                errors.append(abs(float(np.median(gray[y-2:y+3,x-2:x+3]))-float(np.median(g[yy-2:yy+3,xx-2:xx+3]))))
        if not errors or np.median(errors)>10 or np.percentile(errors,90)>25:return None
        return dict(matching='SIFT_glyph_geometry',score=n/len(s),score_kind='geometric_inlier_ratio_not_NCC',
            unique_matches=len(s),unique_inliers=n,bins14=bins14.tolist(),bins6=bins6.tolist(),
            source_span_xy=span.tolist(),geometric_model='bounded_translation_only_fixed_font_size',median_displacement_xy=delta.tolist(),
            glyph_contour_coverage=edge_coverage,glyph_contour_bins14=edge_bins,
            color_error=float(np.median(errors)),glyph_photometry_p90=float(np.percentile(errors,90)),
            inlier_reference_xy=ss.tolist(),inlier_current_patch_xy=tt.tolist())

    def headings(self,im):
        scaled=cv2.resize(im,(2560,1440),interpolation=cv2.INTER_LINEAR);region=scaled[180:1200,1300:2436];found=[]
        for key,glyph in self.glyphs.items():
            ref=glyph[0];h,w=ref.shape[:2];scores=cv2.matchTemplate(region,ref,cv2.TM_CCOEFF_NORMED)
            for _ in range(5):
                _,proposal,_,(x,y)=cv2.minMaxLoc(scores)
                if proposal<.70:break  # retrieval only: NEVER an acceptance score
                proof=self.verify_glyphs(region[y:y+h,x:x+w],glyph)
                if proof is not None and not any(abs((y+180)/2-f['box'][1])<20 for f in found):
                    found.append(dict(proof,template=key,present=True,proposal_ncc=proposal,
                        box=[(x+1300)/2,(y+180)/2,w/2,h/2],feature_coordinate_space='2x_canonical_patch_xy'))
                scores[max(0,y-h):y+h,max(0,x-w):x+w]=-1
        return sorted(found,key=lambda r:r['box'][1])

    def analyze(self,path,*,frame_id=None):
        r=super().analyze(path,frame_id=frame_id);r['version']=VERSION
        r['title_semantics']='two_glyph_geometric_proofs_plus_original_close_menu_thumb_no_RGB_NCC_acceptance'
        return r

def home_to_main_interlude_candidate(before,after):
    if after.get('version')!=VERSION:raise ValueError('specific_v3_list_report_required')
    report=deepcopy(after);report['version']=old.VERSION
    result=old.home_to_main_interlude_candidate(before,report);result['after_reader_version']=VERSION
    return result
