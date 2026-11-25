"""Six-slot comparison candidates only. No screenshots, inputs or acceptance."""
def compare_requested_swap_1_2(before,after):
    result=dict(status='unknown',swap_1_2=None,other_four_unchanged=None,
        support_preserved=None,accepted=False,reason='complete_six_observed_slots_required')
    def unpack(report):
        rows=report.get('slots',[])
        if len(rows)!=6 or sorted(r.get('slot',0) for r in rows)!=list(range(1,7)):return None
        byslot={r['slot']:r for r in rows};ids=[byslot[s].get('atlas_id') for s in range(1,7)]
        if any(type(v)is not int for v in ids) or len(set(ids))!=6:return None
        return ids,[s for s,r in byslot.items() if r.get('support') is True]
    old=unpack(before);new=unpack(after)
    if old is None or new is None:return result
    a,support_before=old;b,support_after=new
    if a[:2]!=[505500,605200]:
        result.update(status='unsupported',reason='this_scoped_repair_requires_observed_Alice1_snake2');return result
    result.update(status='candidate',swap_1_2=b[:2]==[605200,505500],
        other_four_unchanged=a[2:]==b[2:],support_preserved=support_before==support_after==[4],
        reason='six_observed_slots_compared_no_plan_values_used')
    result['requested_layout_candidate']=bool(result['swap_1_2'] and result['other_four_unchanged'] and result['support_preserved'])
    return result
