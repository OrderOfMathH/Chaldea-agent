"""Paged thumbnail chooser for the existing Atlas catalog and PlanEditor."""
import tkinter as tk
from tkinter import ttk
from atlas_catalog import search_records, describe_record


CLASS_LABELS = {'saber':'剑', 'archer':'弓', 'lancer':'枪', 'rider':'骑', 'caster':'术',
    'assassin':'杀', 'berserker':'狂', 'shielder':'盾', 'ruler':'裁', 'avenger':'仇',
    'moonCancer':'月', 'alterEgo':'他', 'foreigner':'降', 'pretender':'伪', 'beast':'兽'}
NP_COLORS = {'1':'A', '2':'B', '3':'Q', 'arts':'A', 'buster':'B', 'quick':'Q'}


def np_colors(record):
    return set(NP_COLORS.get(str(n.get('card')), '未知') for n in record.get('noble_phantasms', [])) or {'未知'}


def filter_servants(catalog, query='', class_name='不限', rarity='不限', np_color='不限'):
    rows=search_records(catalog, query)
    if query.strip().isdigit():
        rows=[r for r in rows if query.strip() in (str(r['svt_id']),str(r.get('collection_no')))]
    return [r for r in rows
            if (class_name=='不限' or (r.get('class_name') or '未知')==class_name)
            and (rarity=='不限' or str(r.get('rarity') if r.get('rarity') is not None else '未知')==rarity)
            and (np_color=='不限' or np_color in np_colors(r))]


class CatalogPicker:
    PAGE_SIZE = 8

    def __init__(self, workbench, title, records, kind='servant', selected=None, on_apply=None, footer=None):
        self.workbench = workbench; self.editor = workbench.editor; self.images = workbench.asset_images
        self.kind = kind; self.records = records; self.on_apply = on_apply; self.page = 0
        self.selected_id = selected; self.current = None; self.visible = []; self.debounce = None
        self.win, frame = self.editor.dialog(title); self.win.geometry('960x650'); self.win.minsize(780,590)
        self.frame = frame
        self.query = tk.StringVar(); self.class_name = tk.StringVar(value='不限')
        self.rarity = tk.StringVar(value='不限'); self.np_color = tk.StringVar(value='不限')
        search = ttk.Frame(frame); search.pack(fill='x')
        ttk.Label(search,text='名称 / 别名 / ID').pack(side='left')
        self.entry = ttk.Entry(search,textvariable=self.query,width=30); self.entry.pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(search,text='清空筛选',command=self.clear).pack(side='left')
        filters = ttk.Frame(frame); filters.pack(fill='x',pady=6)
        if kind == 'servant':
            classes = sorted(set(r.get('class_name') or '未知' for r in records.values()))
            self.classes = {'不限':'不限'}
            self.classes.update({CLASS_LABELS.get(c,c)+' · '+c:c for c in classes})
            self.class_label = tk.StringVar(value='不限')
            ttk.Label(filters,text='职阶').pack(side='left')
            ttk.Combobox(filters,textvariable=self.class_label,values=list(self.classes),width=23,state='readonly').pack(side='left',padx=4)
            self.class_label.trace_add('write',lambda *a:self.class_name.set(self.classes[self.class_label.get()]))
        ttk.Label(filters,text='星级').pack(side='left')
        ttk.Combobox(filters,textvariable=self.rarity,values=['不限','0','1','2','3','4','5','未知'],width=7,state='readonly').pack(side='left',padx=4)
        if kind == 'servant':
            ttk.Label(filters,text='宝具色（任一资料版本）').pack(side='left')
            ttk.Combobox(filters,textvariable=self.np_color,values=['不限','Q','A','B','未知'],width=7,state='readonly').pack(side='left')
        self.count = tk.StringVar(); ttk.Label(filters,textvariable=self.count).pack(side='right')
        body = ttk.Panedwindow(frame,orient='horizontal'); body.pack(fill='both',expand=True)
        left = ttk.Frame(body); right = ttk.Frame(body); body.add(left,weight=5); body.add(right,weight=4)
        style = ttk.Style(frame); style.configure('Catalog.Treeview',rowheight=49)
        self.tree = ttk.Treeview(left,show='tree',selectmode='browse',style='Catalog.Treeview',height=8)
        self.tree.column('#0',width=400,minwidth=260); self.tree.pack(fill='both',expand=True)
        self.tree.bind('<<TreeviewSelect>>',self.select)
        nav=ttk.Frame(left);nav.pack(fill='x',pady=5)
        self.prev=ttk.Button(nav,text='上一页',command=lambda:self.navigate(-1));self.prev.pack(side='left')
        self.next=ttk.Button(nav,text='下一页',command=lambda:self.navigate(1));self.next.pack(side='right')
        self.page_label=ttk.Label(nav);self.page_label.pack()
        preview=ttk.Frame(right);preview.pack(fill='x')
        self.picture=ttk.Label(preview);self.picture.pack(side='left',padx=8)
        choices=ttk.Frame(preview);choices.pack(side='left',fill='x',expand=True)
        self.asc=tk.StringVar(value='1')
        if kind=='servant':
            ttk.Label(choices,text='展示灵基（实战灵基另存）').pack(anchor='w')
            self.asc_box=ttk.Combobox(choices,textvariable=self.asc,values=[],width=10,state='readonly');self.asc_box.pack(anchor='w')
        self.reason=tk.StringVar();ttk.Label(choices,textvariable=self.reason,wraplength=205).pack(anchor='w',pady=4)
        ttk.Button(choices,text='重试缺图',command=self.retry).pack(anchor='w')
        ttk.Button(choices,text='从Atlas刷新',command=lambda:self.retry(True)).pack(anchor='w')
        self.info=tk.Text(right,width=37,height=13,wrap='word',relief='flat',padx=8,pady=6)
        scroll=ttk.Scrollbar(right,command=self.info.yview);scroll.pack(side='right',fill='y')
        self.info.pack(fill='both',expand=True);self.info.config(yscrollcommand=scroll.set)
        self.extra=ttk.Frame(frame);self.extra.pack(fill='x',pady=6)
        if footer: footer(self.extra,self)
        self.use=ttk.Button(frame,text='使用此从者' if kind=='servant' else '保存概念礼装',command=self.apply)
        self.use.pack(side='right',pady=4)
        ttk.Label(frame,text='本地资料候选；账号拥有状态未核对。图片仅用于展示。').pack(side='left')
        for var in (self.query,self.class_name,self.rarity,self.np_color):var.trace_add('write',self.schedule)
        self.asc.trace_add('write',lambda *a:self.show_picture())
        self.timer=None
        self.win.bind('<Destroy>',self.close,add='+')
        self.search(initial=True);self.entry.focus_set();self.tick()

    def schedule(self,*args):
        if self.debounce:self.win.after_cancel(self.debounce)
        self.debounce=self.win.after(160,self.search)

    def clear(self):
        self.query.set('');self.rarity.set('不限');self.np_color.set('不限')
        if hasattr(self,'class_label'):self.class_label.set('不限')

    def search(self,initial=False):
        if self.debounce:self.win.after_cancel(self.debounce)
        self.debounce=None
        if self.kind=='servant':
            self.visible=filter_servants(self.records,self.query.get(),self.class_name.get(),self.rarity.get(),self.np_color.get())
        else:
            terms=self.query.get().casefold().split()
            self.visible=[r for r in self.records.values() if all(t in ('%s %s %s %s %s'%(r['id'],r['name'],r.get('original_name',''),r.get('collection_no',''),' '.join(r.get('aliases',[])))).casefold() for t in terms)
                          and (self.rarity.get()=='不限' or str(r.get('rarity','未知'))==self.rarity.get())]
        self.page=0
        if initial and self.selected_id is not None:
            self.page=next((i//self.PAGE_SIZE for i,r in enumerate(self.visible) if self.ident(r)==self.selected_id),0)
        self.render()

    def ident(self,r):return r['svt_id'] if self.kind=='servant' else r['id']

    def key(self,r,asc=None):
        if self.kind=='servant':
            return r.get('face_urls',{}).get(asc or next(iter(r['faces']),'')) or r['faces'].get(asc or next(iter(r['faces']),''))
        return r.get('face_url')

    def render(self):
        self.tree.delete(*self.tree.get_children());self.current=None
        page=self.visible[self.page*self.PAGE_SIZE:(self.page+1)*self.PAGE_SIZE]
        for r in page:
            sid=self.ident(r);meta=(CLASS_LABELS.get(r['class_name'],r['class_name'])+' / '+','.join(sorted(np_colors(r)))) if self.kind=='servant' else '概念礼装'
            label='%s  %s★  %s\n%s · %s'%(r['name'],r.get('rarity','?'),meta,sid,' / '.join(r.get('aliases',[])[:2]))
            self.tree.insert('', 'end',iid=str(sid),text=label,image=self.images.photo(self.key(r),(44,44)))
        self.count.set('%d 条结果'%len(self.visible));pages=max(1,(len(self.visible)+self.PAGE_SIZE-1)//self.PAGE_SIZE)
        self.page_label.config(text='%d / %d'%(self.page+1,pages))
        self.prev.config(state='normal' if self.page else 'disabled');self.next.config(state='normal' if self.page+1<pages else 'disabled')
        self.use.config(state='normal' if page else 'disabled')
        if page:
            sid=self.selected_id if any(self.ident(r)==self.selected_id for r in page) else self.ident(page[0])
            self.tree.selection_set(str(sid));self.select()
        else:
            self.picture.config(image=self.images.photo(None,(100,100)))
            self.reason.set('无结果；条件保持不变');self.set_info('没有匹配的资料。可修改筛选或清空筛选。')

    def select(self,event=None):
        picked=self.tree.selection()
        if not picked:return
        self.selected_id=int(picked[0]);self.current=self.records[self.selected_id]
        if self.kind=='servant':
            values=list(self.current['faces']);self.asc_box.config(values=values)
            if self.asc.get() not in values:self.asc.set(values[0] if values else '')
            self.use.config(state='normal' if values else 'disabled');text=describe_record(self.current)
        else:
            r=self.current;text='%s · %s★ · 等级上限%s\n账号拥有状态未核对。\n'%(r['name'],r['rarity'],r['max_level'])
            for effect in r['effects']:text+='\n效果资料 / 突破条件原值%s：\n%s\n'%(effect['limit_count'],effect['detail'])
            text+='\n等级只按源lvMax校验；未取得每阶段突破上限。满破未知时不选择效果。'
        self.set_info(text);self.show_picture()
        callback=getattr(self,'on_select',None)
        if callback:callback(self.current)

    def set_info(self,text):
        self.info.config(state='normal');self.info.delete('1.0','end');self.info.insert('end',text);self.info.config(state='disabled')

    def show_picture(self):
        if self.current:self.picture.config(image=self.images.photo(self.key(self.current,self.asc.get()),(100,100)))

    def tick(self):
        if not self.win.winfo_exists():return
        if self.current:self.reason.set(self.images.status(self.key(self.current,self.asc.get()),(100,100)))
        # Treeview on Windows can retain the old bitmap until its item is invalidated.
        for iid in self.tree.get_children():
            record=self.records[int(iid)]
            self.tree.item(iid,image=self.images.photo(self.key(record),(44,44)))
        self.timer=self.win.after(180,self.tick)

    def close(self,event):
        if event.widget==self.win:
            for ticket in (self.timer,self.debounce):
                if ticket:self.win.after_cancel(ticket)

    def retry(self,refresh=False):
        if self.current:
            key=self.key(self.current,self.asc.get())
            self.images.retry(key,(100,100),refresh);self.images.retry(key,(44,44),refresh)

    def navigate(self,delta):self.page+=delta;self.render()

    def apply(self):
        if self.current and self.on_apply:self.on_apply(self)
