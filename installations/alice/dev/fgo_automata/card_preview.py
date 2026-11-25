"""Read-only plan/observation preview, usable from CLI and BBC extension UI."""
import argparse
import json
from pathlib import Path
from card_rules import match_groups


def preview(plan_path, observation_path, turn_index=0):
    plan = json.loads(Path(plan_path).read_text(encoding='utf-8-sig'))
    observation = json.loads(Path(observation_path).read_text(encoding='utf-8-sig'))
    if type(turn_index) is not int or turn_index < 0:
        raise ValueError('Invalid turn index')
    turn = plan['turns'][turn_index]
    if (observation.get('wave'), observation.get('turn')) != (turn['wave'], turn['turn']):
        raise ValueError('Observation does not match requested wave/turn')
    if observation.get('source') not in ('manual_annotation', 'verified_adapter'):
        raise ValueError('Observation provenance required')
    if plan.get('schema_version') == 'automata-plan-1':
        from turn_plan import preview_turn
        result = preview_turn(plan, observation, turn_index)
    else:
        result = match_groups(observation['cards'], turn['groups'])
    return dict(mode='preview_only', executable=False,
                observation_source=observation['source'], plan_id=plan['plan_id'],
                wave=turn['wave'], turn=turn['turn'], match=result,
                recommended_branch={'available': 'regular_actions_need_configuration',
                                    'missing': 'retreat_required_not_dispatched',
                                    'unknown': 'pause_for_review',
                                    'unconfigured': 'configure_card_groups'}[result['status']])


def install(menu, root):
    import tkinter as tk
    from tkinter import filedialog
    root = Path(root)
    if getattr(menu, '_automata_cards_window', None) is not None:
        menu._automata_cards_window.lift()
        return
    win = tk.Toplevel(menu.bb)
    menu._automata_cards_window = win
    win.title('FGO Automata - 02 配卡校验')
    win.geometry('760x500')
    tk.Label(win, text='离线校验：导入玩家配置及带来源的五卡观测，不发送游戏动作').pack(pady=8)
    def edit_plan():
        from plan_editor import install as install_editor
        install_editor(menu, root)
    tk.Button(win, text='打开多回合剧本编辑器（技能 / 宝具 / 配卡 / SL）', command=edit_plan).pack()
    plan = tk.StringVar(value=str(root.parent.parent / 'docs/design/turn-plan.draft.json'))
    obs = tk.StringVar(value=str(root / 'evidence/cards_20261017/observation.json'))
    for label, variable in [('配置 JSON', plan), ('观测 JSON', obs)]:
        row = tk.Frame(win); row.pack(fill='x', padx=10)
        tk.Label(row, text=label, width=12).pack(side='left')
        tk.Entry(row, textvariable=variable).pack(side='left', fill='x', expand=True)
        def choose(var=variable):
            path = filedialog.askopenfilename(parent=win, filetypes=[('JSON', '*.json')])
            if path: var.set(path)
        tk.Button(row, text='选择', command=choose).pack(side='right')
    index = tk.StringVar(value='1')
    tk.Label(win, text='配置中第几个回合（从 1 开始）').pack()
    tk.Entry(win, textvariable=index, width=8).pack()
    output = tk.Text(win, height=19, wrap='word'); output.pack(fill='both', expand=True, padx=10)
    def run():
        try:
            value = preview(plan.get(), obs.get(), int(index.get())-1)
            text = json.dumps(value, ensure_ascii=False, indent=2)
        except Exception as exc:
            text = '校验失败，未发送动作：' + str(exc)
        output.delete('1.0', 'end'); output.insert('end', text)
    tk.Button(win, text='校验并预览分支', command=run).pack(pady=8)
    def close():
        menu._automata_cards_window = None
        win.destroy()
    win.protocol('WM_DELETE_WINDOW', close)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan'); parser.add_argument('observation')
    parser.add_argument('--turn-index', type=int, default=0)
    parser.add_argument('--output')
    args = parser.parse_args()
    result = json.dumps(preview(args.plan, args.observation, args.turn_index), ensure_ascii=False, indent=2)
    if args.output: Path(args.output).write_text(result, encoding='utf-8')
    print(result)
