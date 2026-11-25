"""Freeze the actual device and lease of this entry owner before its first capture."""
from copy import deepcopy
from execution_entry_reconcile import DEVICE_KEYS
from execution_native import require
from execution_timing import CLOCK, valid_clock
from mumu_lifecycle import PACKAGE


def stage_owner(session, authorized_device):
    owner=session.lease.owner;binding=session.binding;clock=session.clock()
    sid=session.session_id;stamp=authorized_device['created_timestamp']
    require(authorized_device['instance']=='1' and type(stamp) is int and stamp>0 and
            type(binding['instance']) is int and binding['instance']==1 and
            len(binding['instance_identity'])==3 and binding['instance_identity'][0]=='1' and
            type(binding['instance_identity'][1]) is int and binding['instance_identity'][1]>0 and
            type(binding['instance_identity'][2]) is int and binding['instance_identity'][2]==stamp,
            'current_entry_stage_instance_or_creation_changed')
    require(all(isinstance(owner.get(k),str) and owner[k].strip() for k in ('owner_id','lease_id','device_session_id',*CLOCK)) and
            owner['device_session_id']==sid and type(owner.get('lease_generation')) is int and owner['lease_generation']>=0 and
            valid_clock(clock) and all(owner[k]==clock[k] for k in CLOCK) and
            isinstance(clock.get('source'),str) and clock['source'].strip(),'current_entry_stage_owner_or_clock_changed')
    pids=binding['app_pids']
    require(binding['foreground_package']==binding['package']==PACKAGE and
            all(isinstance(binding[k],str) and binding[k].strip() for k in ('serial','android_boot_id')) and
            isinstance(pids,list) and pids and all(isinstance(p,str) and p.isascii() and p.isdigit() and int(p)>0 for p in pids) and
            all(type(binding[k]) is int and binding[k]>=0 for k in ('logical_display_id','physical_display_id')),
            'current_entry_stage_live_process_or_display_required')
    return dict(owner=deepcopy(owner),device_session_id=sid,binding={k:deepcopy(binding[k]) for k in DEVICE_KEYS},
                clock={k:clock[k] for k in (*CLOCK,'source','unit')})
