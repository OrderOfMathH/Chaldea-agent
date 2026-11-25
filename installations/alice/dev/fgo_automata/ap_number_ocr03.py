"""Isolated AP OCR candidate: local Mash PP-OCR model, ONNX Runtime CPU.

Recognition-only PP-OCR preprocessing/greedy CTC; no image capture or input.
Caller supplies a complete, currently calibrated numeric ROI and page anchors.
"""
from pathlib import Path
import re
import cv2
import numpy as np
import onnxruntime as ort


class ApNumberOcr03:
    def __init__(self, model_path, dictionary_path):
        options=ort.SessionOptions()
        options.intra_op_num_threads=1
        options.inter_op_num_threads=1
        options.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
        self.session=ort.InferenceSession(str(model_path),sess_options=options,
            providers=['CPUExecutionProvider'])
        self.input_name=self.session.get_inputs()[0].name
        self.characters=['blank']+Path(dictionary_path).read_text(encoding='utf-8').splitlines()+[' ']

    def recognize(self, rgb):
        # PP-OCR recognition: BGR, aspect-preserving 48px height, zero padding
        # after normalization; CTC blank=0 and adjacent repeats are removed.
        h,w=rgb.shape[:2]
        if h<1 or w<1:raise ValueError('empty_numeric_roi')
        target_h=48
        target_w=max(320,int(np.ceil(target_h*w/h)))
        resized_w=min(target_w,int(np.ceil(target_h*w/h)))
        bgr=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
        resized=cv2.resize(bgr,(resized_w,target_h)).astype(np.float32)/127.5-1.
        tensor=np.zeros((1,3,target_h,target_w),np.float32)
        tensor[0,:,:,:resized_w]=resized.transpose(2,0,1)
        prediction=self.session.run(None,{self.input_name:tensor})[0][0]
        ids=prediction.argmax(axis=1)
        text=[];confidences=[];prior=None
        for step,index in enumerate(ids):
            if index and index!=prior:
                text.append(self.characters[int(index)])
                confidences.append(float(prediction[step,index]))
            prior=index
        return dict(text=''.join(text),confidence=float(np.mean(confidences)) if confidences else 0.,
            character_confidences=confidences)

    def read(self,rgb,*,minimum=.90,pattern=r'(0|[1-9][0-9]*)'):
        raw=self.recognize(rgb)
        result=dict(raw,value=None,minimum=minimum,reason='OCR_text_not_complete_integer')
        match=re.fullmatch(pattern,raw['text'])
        if match is None:return result
        if raw['confidence']<minimum:return dict(result,reason='OCR_confidence_below_candidate_floor')
        return dict(result,value=int(match.group(1)),reason='complete_numeric_OCR_candidate')

    def ap_pair(self,rgb,*,minimum=.90):
        raw=self.recognize(rgb)
        result=dict(raw,current=None,maximum=None,minimum=minimum,reason='OCR_text_not_complete_AP_pair')
        match=re.fullmatch(r'(0|[1-9][0-9]*)/(0|[1-9][0-9]*)',raw['text'])
        if match is None:return result
        if raw['confidence']<minimum:return dict(result,reason='OCR_confidence_below_candidate_floor')
        return dict(result,current=int(match.group(1)),maximum=int(match.group(2)),reason='complete_AP_pair_OCR_candidate')
