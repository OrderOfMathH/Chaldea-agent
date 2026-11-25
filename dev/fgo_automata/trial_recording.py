"""Asynchronous bounded segment recording; timing stays in each sidecar."""
from pathlib import Path
import queue
import shutil
import threading
import time

from continuous_recording import ContinuousRecorder


class SegmentedTrialRecording:
    def __init__(self,directory,fps=20,max_bytes=2*1024**3,segment_seconds=8):
        self.directory=Path(directory);self.fps=fps;self.max_bytes=max_bytes
        self.directory.mkdir(parents=True,exist_ok=True)
        self.segment_seconds=segment_seconds
        self.queue=queue.Queue(maxsize=32);self.stop=threading.Event()
        self.error=None;self.last_written=None;self.armed_ms=None
        self.completed=[];self.current=None;self.current_started=None;self.frames=0
        self.thread=threading.Thread(target=self.work,daemon=True)
        self.thread.start()

    def put(self,item):
        if self.error:raise RuntimeError(self.error)
        if self.armed_ms is None:self.armed_ms=item['captured_ms']
        if item['captured_ms']-self.armed_ms>90000:
            raise RuntimeError('Bounded trial recording duration reached')
        try:self.queue.put_nowait(item)
        except queue.Full:raise RuntimeError('Recording queue full; evidence continuity cannot be guaranteed')

    def bytes_written(self):
        total=sum(s['bytes'] for s in self.completed)
        current=self.current
        if current:total+=current.metadata()['bytes']
        return total

    def readiness(self,now_ms,minimum_remaining_seconds=45):
        remaining=self.max_bytes-self.bytes_written()
        # Budget conservatively for 2 MiB encoded per frame rather than idle
        # compression. A fresh recorder has >45s budget at 20fps and 2GiB cap.
        budget_seconds=remaining/(2*1024**2*self.fps)
        free=shutil.disk_usage(str(self.directory)).free
        fresh=self.last_written is not None and 0<=now_ms-self.last_written<=500
        return dict(ready=not self.error and fresh and budget_seconds>=minimum_remaining_seconds and free>=self.max_bytes,
            last_written_ms=self.last_written,recording_frames=self.frames,
            budget_remaining_seconds=budget_seconds,budget_remaining_bytes=remaining,
            free_disk_bytes=free,recording_error=self.error)

    def finish_segment(self):
        if self.current:
            self.current.close();self.completed.append(self.current.metadata());self.current=None

    def work(self):
        try:
            while not self.stop.is_set() or not self.queue.empty():
                try:item=self.queue.get(timeout=.05)
                except queue.Empty:continue
                if self.bytes_written()>=self.max_bytes:
                    raise RuntimeError('Total segmented evidence budget reached')
                if self.current and (item['captured_ms']-self.current_started>=self.segment_seconds*1000 or self.current.metadata()['bytes']>=400*1024**2):
                    self.finish_segment()
                if self.current is None:
                    path=self.directory/('segment-%03d'%len(self.completed))
                    self.current=ContinuousRecorder(path,self.fps,max_bytes=512*1024**2,max_frames=1200)
                    self.current_started=item['captured_ms']
                self.current.write(item);self.last_written=item['captured_ms'];self.frames+=1
        except Exception as exc:self.error=str(exc)
        finally:
            try:self.finish_segment()
            except Exception as exc:self.error='recording finish: '+str(exc)

    def close(self):
        self.stop.set();self.thread.join(8)
        if self.thread.is_alive():raise RuntimeError('Recording cleanup pending')

    def metadata(self):
        return dict(segments=self.completed,total_bytes=self.bytes_written(),frames=self.frames,
            source_pixels_preserved=False,resampled_resolution=[1280,720],lossless_after_resampling=True,
            timing='segment sidecars; nominal FPS is not a clock',recording_error=self.error)
