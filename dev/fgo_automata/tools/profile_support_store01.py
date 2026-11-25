"""Offline original entry path with an injected device. No live task writes."""
import cProfile,io,json,pstats,time
from pathlib import Path
from copy import deepcopy
from test_execution_entry_trial import EntryTrialTests
from owned_task_loop import consume_native

OUT=Path('dev/fgo_automata/evidence/support_hotpath01_20261031')
x=EntryTrialTests();x.setUp()
try:
    x.build();x.r.declare_entry(x.declaration());x.start_entry()
    x.r.authorize_trial(x.authorization('support_list'))
    f=x.nav('support_list','select_support')
    profile=cProfile.Profile();start=time.perf_counter_ns()
    result=profile.runcall(consume_native,x.r,f)
    elapsed=(time.perf_counter_ns()-start)/1e6
    buf=io.StringIO();pstats.Stats(profile,stream=buf).sort_stats('cumtime').print_stats(50)
    (OUT/'offline-entry-profile.txt').write_text(buf.getvalue(),encoding='utf8')
    (OUT/'offline-entry-profile.json').write_text(json.dumps(dict(
        source='injected_device_and_synthetic_fields',actual_device_commands=0,
        timing_domain='offline_perf_counter_ns',elapsed_ms=elapsed,result=result,
        injected_calls=x.fake.calls),ensure_ascii=False,indent=2),encoding='utf8')
    print(buf.getvalue())
finally:x.doCleanups()
