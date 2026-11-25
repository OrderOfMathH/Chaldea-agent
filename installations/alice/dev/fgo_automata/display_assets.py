"""Bounded background display image loading; Tk is updated only by its main thread."""
from collections import OrderedDict
import hashlib
import io
import json
import os
from pathlib import Path
import queue
import threading
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler
from PIL import Image, ImageDraw, ImageTk


def permitted_url(url):
    p = urlsplit(url)
    return (p.scheme == 'https' and p.hostname == 'static.atlasacademy.io' and
            p.port in (None, 443) and not p.username and not p.password and
            not p.query and not p.fragment and '..' not in p.path.split('/') and
            p.path.startswith(('/JP/', '/NA/', '/CN/', '/TW/', '/KR/')) and p.path.endswith('.png'))


class AtlasRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not permitted_url(newurl):raise ValueError('下载重定向来源不受信任')
        return super(AtlasRedirect,self).redirect_request(req,fp,code,msg,headers,newurl)


def placeholder(size):
    im = Image.new('RGBA', size, '#e8edf3'); d = ImageDraw.Draw(im)
    w, h = size; d.rectangle((2, 2, w-3, h-3), outline='#98a7bb')
    d.text((max(4,w//2-3), max(4,h//2-5)), '?', fill='#526175')
    return im


class AssetStore:
    def __init__(self, root, opener=None):
        self.folder = Path(root)/'catalog'
        path = self.folder/'display-assets.json'
        self.entries = json.loads(path.read_text(encoding='utf-8'))['entries'] if path.exists() else {}
        self.opener = opener or build_opener(AtlasRedirect()).open
        self.states = {}; self.tasks = queue.Queue(maxsize=96); self.results = queue.Queue()
        self.pending = set(); self.closed = False; self.online = os.environ.get('FGO_UI_OFFLINE') != '1'
        self.locks = {}; self.lock_guard = threading.Lock()
        self.decoded = OrderedDict()
        for _ in range(3):
            worker = threading.Thread(target=self._work); worker.daemon = True; worker.start()

    def path(self, key):
        entry = self.entries.get(key)
        relative = (entry or {}).get('file')
        if relative is None:
            if entry:
                relative = 'display-cache/atlas/' + hashlib.sha256(key.encode('utf-8')).hexdigest() + '.png'
            elif not key or '://' in key:
                raise ValueError('没有可信图像映射')
            else:
                relative = key
        path = (self.folder/relative).resolve()
        if self.folder.resolve() not in path.parents:
            raise ValueError('图像路径超出展示缓存')
        return path

    def load(self, key, size, refresh=False):
        with self.lock_guard:
            lock = self.locks.setdefault(key, threading.Lock())
        with lock:
            return self._load(key, size, refresh)

    def _load(self, key, size, refresh=False):
        path = self.path(key)
        downloaded = self.folder/'display-cache/atlas'/(hashlib.sha256(str(key).encode('utf-8')).hexdigest()+'.png')
        if key in self.entries and downloaded.is_file():path = downloaded
        if refresh and key in self.entries and self.online:
            path = self.folder/'display-cache/atlas'/(hashlib.sha256(key.encode('utf-8')).hexdigest()+'.png')
        if not path.is_file() or refresh and key in self.entries and self.online:
            if key not in self.entries or not permitted_url(key):
                raise ValueError('未缓存；没有可信下载来源')
            if not self.online:
                raise ValueError('离线：未缓存；可联网后重试')
            with self.opener(key, timeout=8) as response:
                if not permitted_url(response.geturl()):
                    raise ValueError('下载重定向来源不受信任')
                raw = response.read(8*1024*1024+1)
            if len(raw) > 8*1024*1024:
                raise ValueError('图像超过8MiB限制')
            with Image.open(io.BytesIO(raw)) as im:
                if im.format != 'PNG' or im.width*im.height > 16000000:
                    raise ValueError('图像类型或尺寸不受支持')
                im.load()
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix('.tmp'); temp.write_bytes(raw); temp.replace(path)
            # Each asset owns its sidecar; unrelated workers never overwrite a shared manifest.
            metadata=dict(url=key,file=str(path.relative_to(self.folder)),size=list(Image.open(io.BytesIO(raw)).size),
                          sha256=hashlib.sha256(raw).hexdigest(),downloaded_at=time.time(),purpose='display_only')
            path.with_suffix('.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
        raw=path.read_bytes()
        if len(raw)>8*1024*1024:raise ValueError('缓存图像超过8MiB限制')
        entry=self.entries.get(key) or {}
        if path==self.path(key) and entry.get('sha256') and hashlib.sha256(raw).hexdigest()!=entry['sha256']:
            raise ValueError('缓存哈希已变化，请从Atlas刷新')
        if path==downloaded and path.with_suffix('.json').is_file():
            meta=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
            if meta.get('url')!=key or meta.get('sha256')!=hashlib.sha256(raw).hexdigest():
                raise ValueError('下载缓存校验失败，请从Atlas刷新')
        with Image.open(io.BytesIO(raw)) as src:
            if src.width*src.height>16000000:raise ValueError('缓存图像尺寸过大')
            src.load(); im = src.convert('RGBA'); im.thumbnail(size)
        canvas = Image.new('RGBA', size, '#f4f6fa')
        canvas.paste(im, ((size[0]-im.width)//2, (size[1]-im.height)//2), im)
        return canvas, '已缓存 · ' + ('Maa展示素材' if '/maa/' in path.as_posix() else 'Atlas展示素材')

    def request(self, key, size, refresh=False):
        token = (key, size)
        if self.closed or token in self.pending:
            return
        if not refresh and (token in self.decoded or token in self.states):
            return
        try:
            self.tasks.put_nowait((key, size, refresh)); self.pending.add(token)
            self.states[token] = '加载中…'
        except queue.Full:
            self.states[token] = '队列繁忙，请重试'

    def _work(self):
        while not self.closed:
            try: key, size, refresh = self.tasks.get(timeout=.25)
            except queue.Empty: continue
            try:
                im, status = self.load(key, size, refresh)
            except Exception as exc:
                im, status = None, '缺图：' + str(exc)[:130]
            self.results.put(((key, size), im, status)); self.tasks.task_done()

    def drain(self):
        changes = []
        while True:
            try: token, im, status = self.results.get_nowait()
            except queue.Empty: break
            self.pending.discard(token); self.states[token] = status
            if im is not None:
                self.decoded[token] = im
                while len(self.decoded) > 180: self.decoded.popitem(last=False)
            changes.append((token, im))
        return changes


class TkImages:
    def __init__(self, owner, root):
        self.owner = owner; self.store = AssetStore(root); self.photos = {}
        self.timer = owner.after(75, self.poll)
        owner.bind('<Destroy>', self.close, add='+')

    def photo(self, key, size):
        token = (key, size)
        if token not in self.photos:
            self.photos[token] = ImageTk.PhotoImage(placeholder(size), master=self.owner)
            self.store.request(key, size)
        return self.photos[token]

    def status(self, key, size):
        return self.store.states.get((key,size), '未缓存')

    def retry(self, key, size, refresh=False):
        failed=self.store.states.get((key,size),'').startswith('缺图')
        self.store.states.pop((key,size), None); self.store.decoded.pop((key,size), None)
        self.store.request(key, size, refresh or failed)

    def poll(self):
        for token, im in self.store.drain():
            if im is not None and token in self.photos: self.photos[token].paste(im)
        self.timer = self.owner.after(75, self.poll)

    def close(self, event):
        if event.widget == self.owner:
            self.store.closed = True
            self.owner.after_cancel(self.timer)
