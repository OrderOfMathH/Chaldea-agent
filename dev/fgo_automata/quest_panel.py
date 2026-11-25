"""Local quest and Buff reference browser for the existing editor."""
from copy import deepcopy
import json
import sqlite3
import tkinter as tk
from tkinter import ttk

from status_panel import scroll_frame


def shown(value):
    return '未提供' if value is None or value=='' else str(value)


def source_label(source):
    source = source or {}
    version = source.get('version')
    if isinstance(version, dict):
        parts = [str(version.get('utc') or version['timestamp'])] if version.get('utc') or version.get('timestamp') else []
        parts += ['%s=%s' % (key,version[key]) for key in ('dataVer','hash') if version.get(key) is not None]
        version = ' / '.join(parts)
    return '%s · %s' % ({'atlas':'Atlas', 'chaldea':'Chaldea'}.get(source.get('kind'), shown(source.get('kind'))), shown(version))


def quest_summary(quest):
    return '\n'.join([
        '%s（%s #%s）' % (quest.get('name_cn') or quest['name'], quest['region'], quest['quest_id']),
        '章节：' + shown(quest.get('war_name_cn') or quest.get('war_name')),
        '地点：' + shown(quest.get('spot_name_cn') or quest.get('spot_name')),
        '推荐等级：%s；消耗：%s（类型：%s）' % (shown(quest.get('recommend_level')), shown(quest.get('consume')), shown(quest.get('consume_type'))),
        '阶段：' + '、'.join(str(p) for p in quest['phases']),
        '已缓存阶段与敌方版本：' + ('；'.join('%s / %s' % (p['phase'],p['enemy_hash']) for p in quest.get('cached_phases',[])) or '无'),
        '资料来源：' + source_label(quest.get('source')),
        '', '请选择阶段和敌方版本；关卡名称本身不能确定敌人配置。',
        '当前开放、账号解锁、AP 和实际敌人尚未观测。'])


def phase_summary(detail):
    lines = ['静态敌方 / 场地资料；不是模拟结果或现场观测',
             '%s · %s #%s · 阶段%s · 版本%s' % (shown(detail.get('name')),detail['region'],detail['quest_id'],detail['phase'],detail['enemy_hash']),
             '资料来源：' + source_label(detail.get('source'))]
    for stage in detail['stages']:
        lines += ['', 'Wave %s · %d 条敌方记录' % (shown(stage['wave']), len(stage['enemies'])),
                  '场地 AI：' + ('仅有引用，未解析完整逻辑' if stage.get('field_ai') else '源记录为空或未提供')]
        for enemy in stage['enemies']:
            lines += ['%d. %s · %s · Lv.%s · HP %s' % (enemy['index']+1,shown(enemy['name']),shown(enemy['class_name']),shown(enemy['level']),shown(enemy['hp'])),
                      '   编号 %s；队列 %s / %s' % (shown(enemy.get('npc_id')),shown(enemy.get('deck')),shown(enemy.get('deck_id')))]
            definitions = enemy.get('skill_definitions',[])
            names = {d['id']:d['raw'].get('name') for d in definitions}
            roles = {'active':'主动', 'passive':'被动', 'append_passive':'追加被动', 'noble_phantasm':'宝具'}
            skills = ['%s：%s #%s' % (roles.get(d.get('role'),'技能'),d['raw'].get('name') or '未命名',d['id']) for d in definitions]
            lines.append('   技能 / 宝具定义：' + ('；'.join(skills) or '未提供已解析定义'))
            skill_refs = enemy.get('skills') or {}
            lines.append('   主动技能引用：' + (' / '.join('#%s'%skill_refs.get(k) for k in ('skillId1','skillId2','skillId3')) if skill_refs else '未提供'))
            np = enemy.get('noble_phantasm') or {}
            lines.append('   宝具：%s #%s' % (shown((np.get('noblePhantasm') or {}).get('name') or names.get(np.get('noblePhantasmId'))), shown(np.get('noblePhantasmId'))))
            passive = enemy.get('class_passive') or {}
            passives = [p for key in ('classPassive','addPassive') for p in passive.get(key,[])]
            lines.append('   被动：' + ('；'.join('%s #%s' % (p.get('name') or names.get(p.get('id')) or '未命名',p.get('id')) for p in passives) or '源记录为空或未提供'))
            traits = enemy.get('traits')
            lines.append('   特性：' + ('、'.join('%s #%s' % (t.get('name') or '未命名',t.get('id')) for t in traits) if traits else '源记录为空或未提供'))
            lines.append('   状态引用：' + ('、'.join('#%s'%v for v in enemy.get('buff_ids',[])) or '未列出'))
            lines.append('   敌方 AI：' + ('仅有引用，未解析完整逻辑' if enemy.get('ai') else '源记录为空或未提供'))
            script = enemy.get('enemy_script') or {}
            if script.get('shift') or script.get('call'):
                lines.append('   变更 / 召唤引用：%s / %s（不表示已发生 Break 或增援）' % (shown(script.get('shift')),shown(script.get('call'))))
            if enemy.get('missing_skill_references') or enemy.get('missing_function_references'):
                lines.append('   部分技能 / 效果定义未收录，请在原始资料中核对缺项。')
    lines += ['', '场地特性：' + json.dumps(detail.get('field_traits'), ensure_ascii=False), '', '状态是否生效、持续、层数及结果仍须实际观测。']
    return '\n'.join(lines)


class QuestPanel(ttk.Frame):
    def __init__(self, parent, editor):
        super(QuestPanel, self).__init__(parent)
        self.editor = editor
        self.records = []
        self.quest = None
        self.raw_data = None
        self.versions = {}
        body = scroll_frame(self)
        ttk.Label(body, text='关卡与状态资料', font=('Microsoft YaHei UI', 14, 'bold')).pack(anchor='w')
        ttk.Label(body, text='搜索本地 Atlas / Chaldea 资料。HP、Buff、特性及 AI 是资料定义，不能证明当前游戏已出现或生效。',
                  wraplength=780).pack(anchor='w', pady=5)
        search = ttk.Frame(body); search.pack(fill='x', pady=5)
        self.kind = tk.StringVar(value='关卡')
        ttk.Combobox(search, textvariable=self.kind, values=['关卡', '状态 / Buff'], state='readonly', width=11).pack(side='left')
        self.region = tk.StringVar(value='JP')
        ttk.Combobox(search, textvariable=self.region, values=['JP','NA','CN','TW','KR'], state='readonly', width=5).pack(side='left', padx=5)
        self.query = tk.StringVar()
        entry = ttk.Entry(search, textvariable=self.query, width=34); entry.pack(side='left', fill='x', expand=True)
        entry.bind('<Return>', lambda event:self.search())
        ttk.Button(search, text='搜索本地资料', command=self.search).pack(side='left', padx=5)
        self.results = tk.Listbox(body, height=6, exportselection=False)
        self.results.pack(fill='x'); self.results.bind('<<ListboxSelect>>', self.select)
        self.count = tk.StringVar(value='输入关卡名称、编号或状态名称进行搜索。')
        ttk.Label(body, textvariable=self.count, wraplength=780).pack(anchor='w', pady=4)
        version = ttk.Frame(body); version.pack(fill='x', pady=4)
        ttk.Label(version, text='关卡阶段').pack(side='left')
        self.phase = tk.StringVar()
        self.phase_box = ttk.Combobox(version, textvariable=self.phase, state='readonly', width=9)
        self.phase_box.pack(side='left', padx=5); self.phase_box.bind('<<ComboboxSelected>>', self.load_versions)
        ttk.Label(version, text='敌方版本').pack(side='left')
        self.enemy_hash = tk.StringVar()
        self.hash_box = ttk.Combobox(version, textvariable=self.enemy_hash, state='readonly', width=24)
        self.hash_box.pack(side='left', padx=5); self.hash_box.bind('<<ComboboxSelected>>', self.show_phase)
        ttk.Button(version, text='设为本剧本关卡资料', command=self.attach).pack(side='left')
        details_box = ttk.Frame(body); details_box.pack(fill='x', pady=5)
        self.details = tk.Text(details_box, height=14, width=70, wrap='word', state='disabled')
        details_scroll = ttk.Scrollbar(details_box, command=self.details.yview); details_scroll.pack(side='right',fill='y')
        self.details.config(yscrollcommand=details_scroll.set); self.details.pack(fill='x',expand=True)
        ttk.Button(body, text='查看原始资料', command=self.show_raw).pack(anchor='w')
        self.reference = tk.StringVar()
        ttk.Label(body, textvariable=self.reference, wraplength=780, foreground='#006b75').pack(anchor='w', pady=4)
        ttk.Button(body, text='编辑实际状态 / 退场条件', command=lambda:editor.select_tab('状态条件')).pack(anchor='w')

    def write(self, text):
        self.details.config(state='normal'); self.details.delete('1.0', 'end')
        self.details.insert('end', text); self.details.config(state='disabled')

    def reload(self):
        ref = self.editor.plan.get('quest_reference')
        self.reference.set('当前剧本关卡资料：%s · #%s · 阶段%s · 敌方版本%s（静态引用，未观测）' %
            (ref['region'], ref['quest_id'], ref['phase'], ref.get('enemy_hash') or '未指定') if ref else '当前剧本尚未指定关卡资料。')

    def search(self):
        self.quest = None; self.raw_data = None; self.records = []; self.results.delete(0, 'end')
        self.phase.set(''); self.enemy_hash.set(''); self.phase_box.config(values=[]); self.hash_box.config(values=[])
        self.result_kind = self.kind.get(); self.result_region = self.region.get()
        try:
            if self.result_kind == '关卡':
                from quest_catalog import QuestCatalog
                with QuestCatalog() as db: result = db.search(self.query.get().strip(), self.result_region)
            else:
                from buff_catalog import BuffCatalog
                with BuffCatalog() as db: result = db.search(self.query.get().strip(), self.result_region)
            self.records = result['records']
            for row in self.records:
                if self.result_kind == '关卡':
                    label = '#%s · %s · %s' % (row['quest_id'], row.get('name_cn') or row['name'], row.get('war_name_cn') or row.get('war_name') or '')
                else:
                    label = '#%s · %s · %s' % (row['buff_id'], row.get('name_cn') or row.get('display_name') or '', row.get('buff_type') or '')
                self.results.insert('end', label)
            self.count.set('共 %d 条，当前显示 %d 条。可缩小关键词；选择条目查看来源与明细。' % (result['total'], len(self.records)))
            self.write('尚未选择资料。' if self.records else '本地区服资料中没有匹配项；未更换区服或联网补猜。')
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.count.set('资料读取失败：' + str(exc)); self.write(str(exc))

    def open_source_quest(self, source):
        """View the exact share reference without changing or binding the plan."""
        self.quest = None; self.records = []; self.versions = {}; self.results.delete(0, 'end')
        self.kind.set('关卡'); self.result_kind = '关卡'
        self.raw_data = {'share_quest':deepcopy(source)}
        ref = source if isinstance(source,dict) else {}
        region, quest_id, phase, enemy_hash = (ref.get(k) for k in ('region','id','phase','enemyHash'))
        self.region.set(region.upper() if isinstance(region,str) else '')
        self.result_region = self.region.get()
        self.query.set('' if quest_id is None else str(quest_id))
        self.phase.set('未提供' if phase is None else str(phase))
        self.enemy_hash.set('未指定' if enemy_hash is None else str(enemy_hash))
        self.phase_box.config(values=[self.phase.get()]); self.hash_box.config(values=[self.enemy_hash.get()])
        reference = '分享关卡：%s · #%s · 阶段%s · 敌方版本%s' % (
            shown(region),shown(quest_id),shown(phase),shown(enemy_hash))
        self.count.set(reference)
        if self.result_region not in ('JP','NA','CN','TW','KR') or type(quest_id) is not int or quest_id<=0:
            self.write(reference+'\n分享的区服或关卡编号未提供 / 无效，请先核对；没有替换为默认区服或其他关卡。')
            return
        try:
            from quest_catalog import QuestCatalog
            with QuestCatalog() as db:
                self.quest = db.get(self.result_region, quest_id)
                if self.quest is None:
                    self.write(reference+'\n此分享关卡未缓存；源引用完整保留，未替换为其他关卡。'); return
                self.records = [self.quest]
                self.results.insert('end', '#%s · %s' % (quest_id,self.quest.get('name_cn') or self.quest['name']))
                self.results.selection_set(0)
                phases = [str(p) for p in self.quest['phases']]
                if self.phase.get() not in phases: phases.append(self.phase.get())
                self.phase_box.config(values=phases)
                self.raw_data = {'share_quest':deepcopy(source), 'catalog_quest':self.quest}
                if type(phase) is not int or phase<=0:
                    self.write(reference+'\n分享阶段未提供 / 无效，未自动选择阶段。\n\n'+quest_summary(self.quest)); return
                versions = db.phase_versions(self.result_region,quest_id,phase)
                self.versions = {v['enemy_hash']:v for v in versions['versions']}
                hashes = ['未指定'] + list(self.versions)
                if self.enemy_hash.get() not in hashes: hashes.append(self.enemy_hash.get())
                self.hash_box.config(values=hashes)
                if not isinstance(enemy_hash,str) or not enemy_hash:
                    self.write(reference+'\n分享未提供明确敌方版本；未自动选择本地已缓存版本。\n\n'+quest_summary(self.quest)); return
                detail = db.get_phase(self.result_region,quest_id,phase,enemy_hash)
            if detail is None:
                self.write(reference+'\n此分享阶段 / 敌方版本未缓存；精确源引用保留，未采用其他版本。'); return
            self.raw_data = {'share_quest':deepcopy(source), 'catalog_phase':detail}
            self.write(reference+'\n\n'+phase_summary(detail))
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.quest = None
            self.write(reference+'\n资料读取失败：'+str(exc))

    def select(self, event=None):
        selected = self.results.curselection()
        if not selected: return
        row = self.records[selected[0]]
        try:
            if self.result_kind != '关卡':
                self.quest = None
                self.raw_data = row
                self.write('\n'.join(['状态资料定义（非当前 Buff 实例）',
                    '%s（%s #%s）' % (row.get('name_cn') or row.get('display_name') or '未命名',row['region'],row['buff_id']),
                    '类型：' + shown(row.get('buff_type')), '说明：' + shown(row.get('detail_native')),
                    '', '多个状态可能共用图标；图标不能单独确定状态身份、对象、持续或层数。']))
                return
            from quest_catalog import QuestCatalog
            with QuestCatalog() as db: self.quest = db.get(self.result_region, row['quest_id'])
            if self.quest is None: raise ValueError('所选关卡资料已不存在，请重新搜索。')
            self.phase.set('请选择'); self.enemy_hash.set('')
            self.phase_box.config(values=['请选择'] + [str(p) for p in self.quest['phases']])
            self.hash_box.config(values=[])
            self.raw_data = self.quest
            self.write(quest_summary(self.quest))
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.write('关卡读取失败：' + str(exc))

    def load_versions(self, event=None):
        try:
            if self.quest is None or not self.phase.get().isdigit(): raise ValueError('请先选择关卡阶段。')
            from quest_catalog import QuestCatalog
            with QuestCatalog() as db:
                result = db.phase_versions(self.result_region, self.quest['quest_id'], int(self.phase.get()))
            self.versions = {str(v['enemy_hash']):v for v in result['versions']}
            self.hash_box.config(values=['未指定'] + list(self.versions))
            self.enemy_hash.set('未指定')
            self.raw_data = result
            self.write('已选择阶段 %s。请在敌方版本中选择精确版本查看敌人；“未指定”只绑定关卡阶段。\n%s' %
                       (self.phase.get(), '\n'.join('%s · %s' % (v['enemy_hash'],'详情已缓存' if v['cached'] else '详情未缓存') for v in result['versions'])))
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.write('敌方版本读取失败：' + str(exc))

    def show_phase(self, event=None):
        self.raw_data = self.versions.get(self.enemy_hash.get())
        if self.enemy_hash.get() == '未指定':
            self.write('未指定敌方版本；不会将任何一份敌人数据当作本剧本已确认敌方配置。'); return
        try:
            if self.quest is None or not self.phase.get().isdigit(): raise ValueError('请先选择关卡阶段。')
            from quest_catalog import QuestCatalog
            with QuestCatalog() as db:
                detail = db.get_phase(self.result_region, self.quest['quest_id'], int(self.phase.get()), self.enemy_hash.get())
            if detail is None:
                self.write('此敌方版本尚未缓存详细数据。已保留版本选择，不能据此补写敌人或状态。'); return
            self.raw_data = detail
            self.write(phase_summary(detail))
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.write('阶段详情读取失败：' + str(exc))

    def attach(self):
        try:
            if self.quest is None or not self.phase.get().isdigit(): raise ValueError('请先选择关卡及阶段。')
            from quest_catalog import attach_quest
            self.editor.commit()
            value = self.enemy_hash.get()
            self.editor.plan = attach_quest(self.editor.plan, self.result_region, self.quest['quest_id'],
                                           int(self.phase.get()), value if value not in ('', '未指定') else None)
            self.editor.show_turn()
            self.editor.status.set('关卡静态引用已写入当前剧本，尚未保存；原进本与执行范围保持。')
        except (ValueError, KeyError) as exc:
            self.editor.error(exc)

    def show_raw(self):
        if self.raw_data is None:
            self.editor.error(ValueError('请先选择需要查看的资料。')); return
        win, body = self.editor.dialog('原始资料 · 静态参考')
        text = tk.Text(body, width=100, height=28, wrap='none')
        vertical = ttk.Scrollbar(body, command=text.yview); vertical.pack(side='right',fill='y')
        horizontal = ttk.Scrollbar(body, orient='horizontal', command=text.xview); horizontal.pack(side='bottom',fill='x')
        text.config(yscrollcommand=vertical.set, xscrollcommand=horizontal.set); text.pack(fill='both',expand=True)
        text.insert('end', json.dumps(self.raw_data, ensure_ascii=False, indent=2)); text.config(state='disabled')
