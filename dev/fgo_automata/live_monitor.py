"""Bounded read-only capture -> latest-frame queue -> YOLO region preview.

Raw detections are never promoted to verified_fusion or dispatched as inputs.
Run in .venv-vision, outside the old BBC Python host. STOP/interrupt only stops
this observer, keeping the game open. UI parent may terminate a stuck observer.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import threading
import time
import traceback

from PIL import Image,ImageDraw

from mumu_capture import NativeMuMuCapture,RawAdbCapture
from yolo_detector import LocalYoloDetector


def replace_shared(temporary,target):
    # Windows readers briefly hold delete-sharing locks. Retry only file
    # publication, never a screenshot/game command; bound it to 80 milliseconds.
    for attempt in range(9):
        try:Path(temporary).replace(target);return
        except PermissionError:
            if attempt==8:raise
            time.sleep(.01)


def atomic_json(path,value):
    path=Path(path);tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');replace_shared(tmp,path)


class LatestFrameQueue:
    def __init__(self):self.queue=queue.Queue(maxsize=1);self.dropped=0
    def put(self,item):
        try:self.queue.put_nowait(item)
        except queue.Full:
            try:self.queue.get_nowait();self.dropped+=1
            except queue.Empty:pass
            self.queue.put_nowait(item)
    def get(self,timeout=.1):return self.queue.get(timeout=timeout)


def region_state(detections):
    labels={d['label'] for d in detections if d['confidence']>=.6}
    return 'battle_skill_page_candidate' if 'attack_button' in labels else 'unknown'


class LiveMonitor:
    def __init__(self,root,source,detector,directory=None,duration=60,fps=10,max_age_ms=500,save_interval=2,save_max=120,recorder=None,break_detector=None):
        if not 0<duration<=900 or not 0<fps<=30 or not 0<max_age_ms<=5000:
            raise ValueError('Bounded duration/FPS/freshness required')
        if not .2<=save_interval<=60 or type(save_max) is not int or not 1<=save_max<=500:
            raise ValueError('Bounded sample storage required')
        self.root=Path(root);self.source=source;self.detector=detector
        self.break_detector=break_detector
        name='vision-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-')+str(os.getpid())
        self.directory=Path(directory) if directory else self.root/'runs'/name
        self.directory.mkdir(parents=True,exist_ok=directory is not None)
        self.duration,self.interval,self.max_age_ms=duration,1/fps,max_age_ms
        self.save_interval,self.save_max=save_interval,save_max
        self.cancel=threading.Event();self.done=threading.Event();self.frames=LatestFrameQueue()
        self.captured=self.processed=self.stale=self.saved=0;self.last_save=0
        self.error=None;self.capture_metadata={};self.latencies=[];self.capture_times=[];self.inference_times=[]
        self.recorder=recorder

    def stopped(self):
        return self.cancel.is_set() or (self.directory/'STOP').exists()

    def log(self,event,**fields):
        record=dict(event=event,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),monotonic_ms=time.monotonic()*1000)
        record.update(fields)
        with (self.directory/'events.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps(record,ensure_ascii=False)+'\n');f.flush()

    def produce(self):
        try:
            if self.stopped():return
            self.capture_metadata=self.source.connect()
            atomic_json(self.directory/'status.json',dict(phase='ready_readonly',game_actions=0))
            end=time.monotonic()+self.duration
            while not self.stopped() and time.monotonic()<end:
                start=time.monotonic();image=self.source.capture();returned=time.monotonic()
                if self.stopped():break
                self.captured+=1
                item=dict(frame_id=self.captured,image=image,captured_ms=start*1000,
                          capture_ms=(returned-start)*1000)
                if self.recorder:self.recorder.write(item)
                self.frames.put(item)
                self.cancel.wait(max(0,self.interval-(time.monotonic()-start)))
        except Exception as exc:
            self.error=str(exc)
        finally:
            try:
                if self.recorder:self.recorder.close()
            except Exception as exc:self.error='recording cleanup: '+str(exc)
            try:self.source.close();self.capture_metadata=self.source.metadata()
            except Exception as exc:self.error='cleanup: '+str(exc)
            self.done.set()

    def process(self,item):
        if self.stopped():return
        age=time.monotonic()*1000-item['captured_ms']
        if age>self.max_age_ms:
            self.stale+=1;self.log('stale_frame_dropped',frame_id=item['frame_id'],age_ms=age);return
        image=Image.fromarray(item['image']);started=time.monotonic()
        # PIL RGB is explicit: YOLO interprets numpy arrays as BGR.
        prediction=self.detector.predict(image)
        finished=time.monotonic();inference_ms=(finished-started)*1000
        total_ms=finished*1000-item['captured_ms']
        if self.stopped():return
        expired=total_ms>self.max_age_ms
        self.processed+=1;self.capture_times.append(item['capture_ms']);self.inference_times.append(inference_ms)
        detections=prediction['detections'];state='unknown' if expired else region_state(detections)
        output=dict(schema_version='vision-preview-1',source=prediction['source'],frame_id=item['frame_id'],
            captured_ms=item['captured_ms'],capture_ms=item['capture_ms'],inference_ms=inference_ms,end_to_end_ms=total_ms,
            model_sha256=prediction['weights_sha256'],detections=detections,screen_candidate=state,
            expired=expired,phase='unknown',break_observed=None,actual_critical=[None,None,None],
            attack_finished=None,battle_result='unknown',sl_allowed=False,executable=False,
            reason='UI-region seed model; no verified Break/critical/Extra fusion',
            counts=dict(captured=self.captured,processed=self.processed,queue_dropped=self.frames.dropped,stale=self.stale,saved=self.saved))
        request=self.directory/'snapshot.request'
        if getattr(self.detector,'manifest',{}).get('names') in ({0:'critical_damage_popup'},{'0':'critical_damage_popup'}):
            output['reason']='Experimental damage popup boxes; actor/card/negative evidence unverified'
            output['damage_popup_candidate']=any(d['label']=='critical_damage_popup' for d in detections)
        output['storage_capped']=self.saved>=self.save_max
        if prediction['source']=='fast_cards_unverified':
            output['card_candidates']=prediction
            output['reason']=prediction['reason']
            if not expired and prediction.get('card_page_candidate'):
                output['screen_candidate']='command_cards_candidate'
        if self.break_detector is not None and not expired:
            output['break_popup_candidates']=self.break_detector.predict(image)
        if request.exists() and self.saved>=self.save_max:
            request.unlink();output['snapshot_rejected']='sample_limit_reached'
        if self.saved<self.save_max and (request.exists() or finished-self.last_save>=self.save_interval):
            path=self.directory/('frame-%06d.png'%item['frame_id']);image.save(path,compress_level=1)
            output['sample']=dict(path=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            self.saved+=1;self.last_save=finished
            if request.exists():request.unlink();output['snapshot_requested']=True
        draw=ImageDraw.Draw(image)
        for card in output.get('card_candidates',{}).get('cards',[]):
            box=card['xyxy'];draw.rectangle(box,outline='#ffb000',width=3)
            label='%s: %s / %s ?'%(card['slot'],card['color'] or 'unknown',card['owner'] or 'unknown')
            draw.text((box[0]+4,box[1]+4),label,fill='#ffb000')
        for candidate in output.get('break_popup_candidates',{}).get('candidates',[]):
            if candidate.get('present') is True:
                box=candidate['xyxy'];draw.rectangle(box,outline='#ffb000',width=3)
                draw.text((box[0],max(0,box[1]-18)),'Break? unverified',fill='#ffb000')
        for d in detections:
            box=d['xyxy'];draw.rectangle(box,outline='#00ff80',width=4)
            draw.text((box[0],max(0,box[1]-18)),d['label']+' %.2f'%d['confidence'],fill='#00ff80')
        image.thumbnail((960,540));temp=self.directory/'preview.tmp.jpg';image.save(temp,quality=85);replace_shared(temp,self.directory/'preview.jpg')
        total_ms=time.monotonic()*1000-item['captured_ms']
        output['end_to_end_ms']=total_ms;output['published_ms']=time.monotonic()*1000
        if total_ms>self.max_age_ms:
            self.stale+=1;output['expired']=True;output['screen_candidate']='unknown'
        if 'card_candidates' in output:
            output['card_candidates'].update(frame_id=item['frame_id'],captured_ms=item['captured_ms'],
                expired=output['expired'],usable_for_preview=not output['expired'])
        self.latencies.append(total_ms)
        output['counts'].update(saved=self.saved,stale=self.stale,queue_dropped=self.frames.dropped)
        self.log('observation',**output);atomic_json(self.directory/'latest.json',output)

    def run(self):
        lock=None;thread=None;outcome='failed'
        try:
            lock=os.open(str(self.root/'probe.lock'),os.O_CREAT|os.O_EXCL|os.O_WRONLY)
            os.write(lock,json.dumps(dict(pid=os.getpid(),run=str(self.directory),mode='readonly_vision')).encode())
            self.log('started',mode=getattr(self.detector,'scope','readonly_yolo'),duration=self.duration,target_fps=1/self.interval,game_actions=0)
            thread=threading.Thread(target=self.produce,daemon=True);thread.start()
            while not self.stopped():
                try:item=self.frames.get()
                except queue.Empty:
                    if self.done.is_set():break
                    continue
                self.process(item)
                if self.done.is_set() and self.frames.queue.empty():break
            outcome='stopped' if self.stopped() else ('failed' if self.error else 'duration_complete')
        except KeyboardInterrupt:
            outcome='stopped';self.cancel.set()
        except Exception as exc:
            self.error=str(exc);self.log('error',error=str(exc),traceback=traceback.format_exc())
        finally:
            self.cancel.set()
            if thread:thread.join(timeout=5)
            stuck=bool(thread and thread.is_alive())
            if stuck:outcome='cleanup_pending';self.error='Native capture still in flight; parent must terminate this observer only'
            if lock is not None:
                os.close(lock)
                if not stuck:(self.root/'probe.lock').unlink()
            elapsed=list(self.latencies)
            def metrics(values):
                if not values:return None
                values=sorted(values);return dict(mean_ms=sum(values)/len(values),p95_ms=values[min(len(values)-1,int(.95*len(values)))],max_ms=values[-1])
            result=dict(outcome=outcome,error=self.error,captured=self.captured,processed=self.processed,
                queue_dropped=self.frames.dropped,stale=self.stale,saved=self.saved,
                capture=metrics(self.capture_times),inference=metrics(self.inference_times),end_to_end=metrics(elapsed),
                cleanup=self.capture_metadata,game_actions=0,sl_executed=False,recognition_scope=getattr(self.detector,'scope','experimental_regions_only'),
                recording=self.recorder.metadata() if self.recorder else None)
            self.log('finished',**result);atomic_json(self.directory/'result.json',result)
        return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--install',required=True);p.add_argument('--instance',type=int,default=0)
    p.add_argument('--weights',type=Path);p.add_argument('--manifest',type=Path)
    p.add_argument('--cards-only',action='store_true',help='JP fixed-ROI card preview without loading YOLO')
    p.add_argument('--card-bindings',type=Path,help='Explicit current-front candidate bank; never uses old bindings automatically')
    p.add_argument('--directory',type=Path);p.add_argument('--duration',type=float,default=60);p.add_argument('--fps',type=float,default=10)
    p.add_argument('--device',default='0');p.add_argument('--backend',choices=['native','adb-raw'],default='native')
    p.add_argument('--record-continuous',action='store_true',help='Lossless original frames + timestamps, before inference drops')
    p.add_argument('--break-preview',action='store_true',help='Experimental Break word candidates only; never enables SL')
    args=p.parse_args();root=Path(__file__).resolve().parent
    if args.directory is None:
        args.directory=root/'runs'/('vision-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-')+str(os.getpid()))
    args.directory.mkdir(parents=True,exist_ok=True)
    atomic_json(args.directory/'status.json',dict(phase='loading_model',game_actions=0))
    if args.cards_only:
        from fast_cards import FastCardDetector,load_bindings
        detector=FastCardDetector(bindings=load_bindings(args.card_bindings))
        atomic_json(args.directory/'card-assets.json',dict(files=detector.files,bindings=detector.bindings,
            working_width=detector.working_width,game_actions=0))
    else:
        if args.weights is None or args.manifest is None:p.error('YOLO mode requires --weights and --manifest')
        manifest=json.loads(args.manifest.read_text(encoding='utf-8'))
        detector=LocalYoloDetector(args.weights,manifest,device=args.device)
    if (args.directory/'STOP').exists():
        if args.cards_only:detector.close()
        atomic_json(args.directory/'result.json',dict(outcome='stopped_before_capture',game_actions=0));return
    atomic_json(args.directory/'status.json',dict(phase='warming_model',game_actions=0))
    warmup=time.monotonic();detector.predict(Image.new('RGB',(640,360)))
    atomic_json(args.directory/'status.json',dict(phase='model_warmed',warmup_ms=(time.monotonic()-warmup)*1000,game_actions=0))
    atomic_json(args.directory/'warmup.json',dict(warmup_ms=(time.monotonic()-warmup)*1000,game_actions=0))
    source=(NativeMuMuCapture if args.backend=='native' else RawAdbCapture)(args.install,args.instance)
    recorder=None
    if args.record_continuous:
        from continuous_recording import ContinuousRecorder
        recorder=ContinuousRecorder(args.directory,fps=args.fps,max_frames=min(27000,int(args.duration*args.fps)+30))
    break_detector=None
    if args.break_preview:
        from break_detector import BreakTemplateDetector
        break_detector=BreakTemplateDetector()
    monitor=LiveMonitor(root,source,detector,args.directory,args.duration,args.fps,recorder=recorder,break_detector=break_detector)
    try:result=monitor.run()
    finally:
        if args.cards_only:detector.close()
        atomic_json(args.directory/'status.json',dict(phase='finished',game_actions=0))
    print(json.dumps(dict(directory=str(monitor.directory),result=result),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
