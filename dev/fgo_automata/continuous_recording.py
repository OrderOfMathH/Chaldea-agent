"""Bounded, lossless, unannotated capture recording plus real timestamp sidecar.

Frames are written before the inference queue, so queue drops do not erase raw
evidence. Lossless RGB playback FPS is nominal; use sidecar timestamps for
timing/coverage. Slow capture/encoding gaps are explicit, never interpolated.
"""
import json
from fractions import Fraction
from pathlib import Path
import time


class ContinuousRecorder:
    def __init__(self, directory, fps=10, max_bytes=512*1024*1024, max_frames=1800):
        if not 0 < fps <= 30 or not 1 <= max_frames <= 27000 or not 0 < max_bytes <= 2*1024**3:
            raise ValueError('Bounded recording parameters required')
        self.directory=Path(directory)
        self.directory.mkdir(parents=True,exist_ok=True)
        self.path=self.directory/'capture-original.mkv'
        if self.path.exists() or (self.directory/'capture-times.jsonl').exists():
            raise FileExistsError('Keep previous continuous evidence')
        self.fps,self.max_bytes,self.max_frames=fps,max_bytes,max_frames
        self.writer=self.stream=self.sidecar=None
        self.count=0;self.last_stamp=None;self.gaps=[];self.write_times=[];self.closed=False
        self.geometry=None

    def write(self, item):
        import av
        if self.closed:raise RuntimeError('Recorder is closed')
        if self.count>=self.max_frames or (self.path.exists() and self.path.stat().st_size>=self.max_bytes):
            raise RuntimeError('Continuous evidence storage limit reached; stop observation')
        image=item['image'];height,width=image.shape[:2]
        if self.writer is None:
            self.geometry=(width,height)
            self.writer=av.open(str(self.path),'w')
            self.stream=self.writer.add_stream('libx264rgb',rate=Fraction(str(self.fps)))
            self.stream.width=width;self.stream.height=height;self.stream.pix_fmt='rgb24'
            self.stream.codec_context.thread_count=2
            self.stream.options={'preset':'ultrafast','crf':'0','tune':'zerolatency'}
            self.sidecar=(self.directory/'capture-times.jsonl').open('x',encoding='utf-8')
        if (width,height)!=self.geometry:raise RuntimeError('Capture geometry changed')
        stamp=item['captured_ms']
        if self.last_stamp is not None:
            if stamp<=self.last_stamp:raise RuntimeError('Capture clock reversed')
            self.gaps.append(stamp-self.last_stamp)
        start=time.monotonic()*1000
        frame=av.VideoFrame.from_ndarray(image,format='rgb24')
        frame.pts=self.count;frame.time_base=Fraction(1)/Fraction(str(self.fps))
        for packet in self.stream.encode(frame):self.writer.mux(packet)
        end=time.monotonic()*1000
        self.write_times.append(end-start)
        record=dict(frame_id=item['frame_id'],video_frame=self.count,captured_ms=stamp,
                    capture_ms=item['capture_ms'],record_write_ms=end-start,
                    source_gap_ms=None if self.last_stamp is None else stamp-self.last_stamp)
        self.sidecar.write(json.dumps(record)+'\n');self.sidecar.flush()
        self.count+=1;self.last_stamp=stamp

    def close(self):
        if self.closed:return
        self.closed=True
        try:
            if self.writer is not None:
                try:
                    if self.stream:
                        for packet in self.stream.encode():self.writer.mux(packet)
                finally:self.writer.close()
        finally:
            if self.sidecar is not None:self.sidecar.close()

    def metadata(self):
        return dict(codec='libx264rgb',crf=0,preset='ultrafast',threads=2,
                    lossless=True,unannotated=True,frames=self.count,
                    nominal_fps=self.fps,timing='capture-times.jsonl; playback FPS is not real time',
                    max_capture_gap_ms=max(self.gaps) if self.gaps else None,
                    mean_write_ms=sum(self.write_times)/len(self.write_times) if self.write_times else None,
                    max_write_ms=max(self.write_times) if self.write_times else None,
                    bytes=self.path.stat().st_size if self.path.exists() else 0,closed=self.closed)
