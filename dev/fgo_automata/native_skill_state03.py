"""Read native skill state from current RGB with retained Maa CD recognition.

Ready templates and M1S1 CD7/M1S3 CD6 have current native frame evidence.
Other native cooldown digits remain unvalidated; no action is issued.
"""
from pathlib import Path
import hashlib,json
import cv2
from skill_state_pixels03 import read_rgb,green_digit_bank,text_reference,read_skill_state

APP=Path(__file__).resolve().parent
MASTER_READY=APP/'recognition/t1_gap03/native_master_8d20_20261110/assets/004.png'


class NativeSkillState03:
    def __init__(self):
        self.folder=APP/'recognition/battle_skills_np03_20261110_candidate'
        self.meta=json.loads((self.folder/'profile-fragment.json').read_text(encoding='utf-8'))
        maa=APP/'recognition/skill_state03_candidate'
        retained=cv2.resize(read_rgb(maa/'samples/maa-jp-cd.png'),(1280,720),interpolation=cv2.INTER_AREA)
        self.label=text_reference(cv2.resize(retained[600:617,37:73],None,fx=2,fy=2,interpolation=cv2.INTER_AREA))
        self.digits=green_digit_bank(maa/'digits',scale=2.)
        self.digits.append((6,*text_reference(read_rgb(maa/'native-digit-6.png'))))
        self.master_ready=read_rgb(MASTER_READY)
        master_label=cv2.resize(self.label[0],None,fx=1.05,fy=1.05,interpolation=cv2.INTER_AREA)
        self.master_label=(master_label,cv2.resize(self.label[1],(master_label.shape[1],master_label.shape[0]),interpolation=cv2.INTER_NEAREST))
        self.master_digits=green_digit_bank(maa/'digits',scale=2.2)
        self.buttons=[]
        for key,rule in self.meta['fields'].items():
            if not key.endswith('.ready'):continue
            stem=key[:-6];_,front,skill=stem.split('.');offset=(int(front)-1)*636+(int(skill)-1)*178
            asset=self.meta['assets'][rule['templates'][0]['asset']]
            self.buttons.append(dict(stem=stem,button_roi=rule['roi'],ready_templates=[read_rgb(self.folder/asset['file'])],
                cd_label_roi=[68+offset,1188,160+offset,1244],cd_number_roi=[164+offset,1170,234+offset,1234]))

    def analyze_rgb(self,rgb,*,frame_id,frame_sha256,page_visible):
        if list(rgb.shape[1::-1])!=[2560,1440]:raise ValueError('native_skill_original_geometry_required')
        result=dict(frame_id=frame_id,frame_sha256=frame_sha256,values={},evidence={},rows=[],accepted=False,
            current_native_CD_positive_validated=True,current_native_CD_validated_cases={'skill.1.1':[7],'skill.1.3':[6]})
        for item in self.buttons:
            stem=item['stem'];args={k:v for k,v in item.items() if k!='stem'}
            state=read_skill_state(rgb,page_visible=page_visible,cd_label_reference=self.label,digit_bank=self.digits,**args)
            result['rows'].append(dict(stem=stem,**state))
            for field in ('ready','enabled','cooldown'):
                key=stem+'.'+field;value=state[field]
                result['values'][key]=value
                result['evidence'][key]=dict(value=value,frame_id=frame_id,frame_sha256=frame_sha256,
                    roi_original_xyxy=item['cd_number_roi'] if field=='cooldown' else item['button_roi'],
                    reason=state['reason'],method='existing_Maa_prefix_and_complete_CD_number_or_positive_ready_template',
                    evidence_id=hashlib.sha256(json.dumps([frame_sha256,key,args['button_roi'],value]).encode()).hexdigest(),
                    diagnostics=state.get('diagnostics'))
        return result


    def analyze_master_rgb(self,rgb,*,pixel):
        """One current expanded-menu button, using the retained CD algorithm."""
        from t1_event_evidence03 import get
        if list(rgb.shape[1::-1])!=[2560,1440]:raise ValueError('native_master_original_geometry_required')
        button=[1744,556,1888,700];label=[1720,652,1814,712];number=[1790,620,1900,708]
        state=read_skill_state(rgb,page_visible=get(pixel,'master.menu') is True,button_roi=button,
            ready_templates=[self.master_ready],cd_label_roi=label,cd_label_reference=self.master_label,
            cd_number_roi=number,digit_bank=self.master_digits)
        result=dict(frame_id=pixel['frame_id'],frame_sha256=pixel['frame_sha256'],values={},evidence={},
            rows=[dict(stem='master.skill.1',**state)],accepted=False,current_native_master_CD_positive_validated=True,
            current_native_master_CD_validated_cases={'master.skill.1':[13]})
        for field in ('ready','enabled','cooldown'):
            key='master.skill.1.'+field;value=state[field];result['values'][key]=value
            result['evidence'][key]=dict(value=value,frame_id=pixel['frame_id'],frame_sha256=pixel['frame_sha256'],
                roi_original_xyxy=number if field=='cooldown' else button,reason=state['reason'],
                method='existing_Maa_prefix_and_complete_CD_number_or_positive_native_master_ready',
                evidence_id=hashlib.sha256(json.dumps([pixel['frame_sha256'],key,button,value]).encode()).hexdigest(),
                diagnostics=state.get('diagnostics'))
        return result


def merge_skill_state(pixel,states):
    """Same-frame current values only; positive contradictions remain unknown."""
    if any(pixel[key]!=states[key] for key in ('frame_id','frame_sha256')):
        raise ValueError('skill_state_frame_changed')
    for row in states['rows']:
        for field in ('ready','enabled','cooldown'):
            key=row['stem']+'.'+field;value=states['values'][key]
            if row['reason']=='conflicting_ready_and_CD_pixels':
                pixel['values'][key]=None;pixel['evidence'][key]=states['evidence'][key]
            elif value is not None:
                old=pixel['values'].get(key)
                if old is not None and (type(old)is not type(value) or old!=value):
                    pixel['values'][key]=None
                    pixel['evidence'][key]=dict(states['evidence'][key],value=None,reason='independent_skill_pixel_readers_disagree')
                else:
                    pixel['values'][key]=value;pixel['evidence'][key]=states['evidence'][key]
    return pixel
