"""File-only bridge from the existing editor to the verified BBC Python host."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import time
import uuid

from bbc_support_runtime import SCHEMA, EXE_SHA256
from support_policy import freeze_support, digest, match_support_requirements


def ready(root):
    try:
        host = json.loads((Path(root)/'support_bbc_jobs/host.json').read_text(encoding='utf-8'))
        return (host['schema_version'] == SCHEMA and host['bbc_exe_sha256'] == EXE_SHA256
                and 0 <= time.time()-host['time'] < 5)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def make_request(root, image, report, plan):
    snapshot = freeze_support(plan)
    data = Path(image).read_bytes()
    if (hashlib.sha256(data).hexdigest() != report.get('frame_sha256') or
            snapshot['sha256'] != report.get('policy_sha256')):
        raise ValueError('截图或助战要求已经变化，请先按当前要求重新检查截图')
    if (report.get('profile') != 'jp-support-2560-anchors-v1' or report.get('region') != 'JP'
            or not report.get('support_rows')):
        raise ValueError('BBC 文件接口暂只支持日服完整条目')
    def threshold(key, fallback):
        rule = snapshot['conditions'].get(key, {})
        return max(fallback, rule['value']) if rule.get('mode') in ('eq', 'min') else fallback
    job = Path(root)/'support_bbc_jobs'/uuid.uuid4().hex
    job.mkdir(parents=True)
    (job/'frame.png').write_bytes(data)
    (job/'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    request = dict(schema_version=SCHEMA, job_id=job.name, profile=report['profile'],
        frame_sha256=report['frame_sha256'], policy_sha256=snapshot['sha256'],
        check_thresholds=dict(np_level=threshold('np_level', 2),
            servant_level=threshold('servant_level', 2), skills=[threshold('skill%d'%i, 1) for i in range(1, 4)]),
        rows=[{k: deepcopy(row.get(k)) for k in ('row_id', 'box', 'layout', 'skill_panel')}
              for row in report['support_rows']])
    tmp = job/'request.tmp'
    tmp.write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(job/'request.json')
    return job, request


def event(check, name):
    if check.get('error'): return {}
    found = [v.get('locals', {}) for v in check.get('events', []) if v.get('function') == name]
    return found[-1] if found else {}


def score_ok(value):
    return type(value) in (int, float) and math.isfinite(value) and .80 <= value <= 1.0


def observed(checks):
    """Read original structured locals; Boolean bypasses are never observations."""
    values = {}
    np = event(checks.get('np_level', {}), 'checkGrandNPlevel')
    try:
        result = np['res']; best = np['best_res']
        if (type(result[0]) is int and 0 <= result[0] <= 4 and result[0] == best[0]
                and score_ok(result[1][0]) and score_ok(np['best_confidence'])):
            values['np_level'] = result[0]+1
    except (KeyError, IndexError, TypeError): pass
    skills = event(checks.get('skills', {}), 'checkSkillLevel')
    for i, (level, confidence) in enumerate(zip(skills.get('skillLevel', []), skills.get('levelConfidence', [])), 1):
        if i <= 3 and type(level) is int and 1 <= level <= 10 and score_ok(confidence):
            values['skill%d'%i] = level
    # Triple-digit layout was checked against screenshot labels. Two-digit,
    # friend/follow distinction and grand CE stars remain diagnostic-only.
    level = event(checks.get('servant_level', {}), 'checkAssistLevel')
    high, low = level.get('high'), level.get('low')
    conf = level.get('confidence', [])
    if (type(high) is int and type(low) is int and 100 <= high <= low <= 120
            and len(conf) == 7 and all(score_ok(conf[i]) for i in (0, 1, 2, 4, 5, 6))):
        values['servant_level'] = high
    return values


def review(response, request, plan):
    if response.get('error'): raise ValueError(response['error'])
    snapshot = freeze_support(plan)
    for key in ('schema_version', 'job_id', 'frame_sha256', 'policy_sha256'):
        if response.get(key) != request.get(key): raise ValueError('BBC 返回与本次请求不一致：'+key)
    if snapshot['sha256'] != response['policy_sha256']: raise ValueError('助战要求已经变化')
    if (response.get('bbc_exe_sha256') != EXE_SHA256 or response.get('device_dispatch') is not False
            or response.get('execution_ready') is not False or response.get('blocked')):
        raise ValueError('BBC 返回来源或只读状态异常')
    expected = [r['row_id'] for r in request['rows']]
    if [r.get('row_id') for r in response.get('rows', [])] != expected:
        raise ValueError('BBC 条目与截图绑定不一致')
    rows = []
    for raw, source in zip(response['rows'], request['rows']):
        if raw.get('box') != source['box']: raise ValueError('BBC 条目范围发生变化')
        values = observed(raw['checks'])
        row = dict(row_id=raw['row_id'], selectable=None, values=values,
                   field_evidence_ids={key: digest([response['frame_sha256'], raw['row_id'], key, raw['checks']]) for key in values},
                   id_namespaces={}, checks=raw['checks'])
        row['evaluation'] = match_support_requirements(snapshot, row)
        rows.append(row)
    return dict(schema_version='bbc-support-review-1', source='bbc_original_file_replay',
        frame_sha256=response['frame_sha256'], policy_sha256=response['policy_sha256'], rows=rows,
        device_dispatch=False, execution_ready=False,
        limitation='好友/关注、礼装满破与身份仍待验证；BBC 原布尔返回单独保留，不代表满足全部条件。')


def format_review(result):
    from party_loadout import FIELDS, EXTRA_FIELDS
    names = {k: label for k, label, _ in FIELDS+EXTRA_FIELDS}
    lines = ['BBC 原模块已执行本地截图核对；未操作游戏。', result['limitation']]
    for i, row in enumerate(result['rows'], 1):
        ev = row['evaluation']
        lines.append('\n第%d条 · %s'%(i, {'match':'符合已指定要求（候选）', 'mismatch':'不符合', 'unknown':'待确认'}[ev['status']]))
        lines.append('识别数值：'+('；'.join('%s=%s'%(names.get(k,k),v) for k,v in row['values'].items()) or '无可靠数值'))
        lines.append('不符合：'+('、'.join(names.get(k,k) for k in ev.get('mismatched_fields',[])) or '无'))
        lines.append('待确认：'+('、'.join(names.get(k,k) for k in ev.get('unknown_fields',[])) or '无'))
        lines.extend(ev.get('reasons', []))
        for key, check in row['checks'].items():
            label = names.get(key, '主技能' if key == 'skills' else key)
            if check.get('error'): lines.append('  %s：检查失败，%s'%(label,check['error']))
            else: lines.append('  %s：BBC原返回=%s（仅原条件检查结果）'%(label,check.get('raw_return')))
    return '\n'.join(lines)
