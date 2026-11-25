"""Host-only instance -> VM UUID -> listening TCP process proof.

Not an ADB client and not a device owner. Manager data selects a connection;
DeviceSession brackets each direct-ADB batch with two fresh identical host
proofs, also compared with its established binding. No host-proof cache.
"""
import hashlib,json,os,re
from pathlib import Path
import xml.etree.ElementTree as ET

class HostBindingError(ValueError):pass

def require(ok,reason):
    if not ok:raise HostBindingError(reason)

def bounded(path):
    with path.open('rb') as f:raw=f.read(2*1024*1024+1)
    require(len(raw)<=2*1024*1024,'host_vm_config_too_large')
    return raw

def process(pid):
    import psutil
    p=psutil.Process(pid)
    with p.oneshot():row=dict(pid=p.pid,created=p.create_time(),exe=str(Path(p.exe()).resolve()),argv=p.cmdline())
    require(psutil.Process(pid).create_time()==row['created'],'host_vm_PID_reused')
    return row

def listeners(port):
    import psutil
    return sorted([dict(ip=r.laddr.ip,port=r.laddr.port,pid=r.pid) for r in psutil.net_connections(kind='tcp4')
        if r.status==psutil.CONN_LISTEN and r.laddr.port==port],key=lambda r:(r['ip'],r['pid'] or 0))

def option(argv,name):
    require(argv.count(name)==1,'host_vm_command_option_ambiguous:'+name)
    i=argv.index(name);require(i+1<len(argv),'host_vm_command_option_missing:'+name)
    return argv[i+1]

def observe(install,instance,info,*,read_process=process,read_listeners=listeners,hypervisor=None,registry_path=None):
    root=Path(install).resolve();version=info.get('android_version')
    require(type(instance)is int and str(info.get('index'))==str(instance) and info.get('is_android_started') is True and
        info.get('is_process_started') is True and info.get('adb_host_ip')=='127.0.0.1' and type(info.get('adb_port'))is int,
        'host_vm_manager_identity_invalid')
    require(isinstance(version,str) and re.fullmatch(r'[0-9]+\.[0-9]+',version),'host_vm_android_version_unsupported')
    name='MuMuPlayer-'+version+'-'+str(instance);port=info['adb_port']
    ui=read_process(info['pid'])
    expected_ui=(root/'nx_device'/version/'shell/MuMuNxDevice.exe').resolve()
    require(Path(ui['exe']).resolve()==expected_ui and option(ui['argv'],'--vm')==name,'host_vm_UI_instance_mismatch')
    folder=(root/'vms'/name).resolve();require(folder.is_relative_to(root/'vms'),'host_vm_path_outside_install')
    xml_path=folder/(name+'.nemu');json_path=folder/'configs/vm_config.json'
    xml=bounded(xml_path);config=bounded(json_path)
    require(b'<!DOCTYPE' not in xml and b'<!ENTITY' not in xml,'host_vm_XML_entities_unsupported')
    doc=ET.fromstring(xml);machines=doc.findall('{*}Machine');require(len(machines)==1,'host_vm_machine_ambiguous')
    machine=machines[0];uuid=machine.get('uuid','').strip('{}').lower()
    require(machine.get('name')==name and re.fullmatch(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}',uuid),
        'host_vm_machine_name_or_UUID_invalid')
    registry_path=Path(registry_path or Path.home()/'.MUMUVMM/VirtualBox.xml').resolve()
    registry=bounded(registry_path)
    require(b'<!DOCTYPE' not in registry and b'<!ENTITY' not in registry,'host_vm_registry_entities_unsupported')
    registrations=ET.fromstring(registry).findall('.//{*}MachineRegistry/{*}MachineEntry')
    selected=[r for r in registrations if r.get('uuid','').strip('{}').lower()==uuid or
        (r.get('src') and Path(r.get('src')).resolve()==xml_path.resolve())]
    require(len(selected)==1 and selected[0].get('uuid','').strip('{}').lower()==uuid and
        Path(selected[0].get('src','')).is_absolute() and Path(selected[0].get('src')).resolve()==xml_path.resolve(),
        'host_vm_registered_UUID_path_mismatch')
    forwards=[x for x in machine.findall('.//{*}NAT/{*}Forwarding') if x.get('name')=='ADB_PORT']
    require(len(forwards)==1 and forwards[0].get('proto')=='1' and forwards[0].get('guestport')=='5555' and
        forwards[0].get('hostport')==str(port) and forwards[0].get('hostip') in ('0.0.0.0','127.0.0.1'),
        'host_vm_NAT_port_mismatch')
    raw=json.loads(config)
    require(raw.get('vm',{}).get('nat',{}).get('port_forward',{}).get('adb',{}).get('host_port')==str(port),
        'host_vm_json_port_mismatch')
    rows=read_listeners(port)
    require(rows and all(r['ip'] in ('0.0.0.0','127.0.0.1') and r['port']==port and type(r['pid'])is int for r in rows) and
        len({r['pid'] for r in rows})==1,'host_vm_TCP_listener_ambiguous')
    vm=read_process(rows[0]['pid'])
    expected_vm=Path(hypervisor or Path(os.environ['ProgramFiles'])/'MuMuVMMVbox/Hypervisor/MuMuVMMHeadless.exe').resolve()
    require(Path(vm['exe']).resolve()==expected_vm and option(vm['argv'],'--comment')==name and
        option(vm['argv'],'--startvm').strip('{}').lower()==uuid,'host_vm_listener_process_or_UUID_mismatch')
    require(bounded(xml_path)==xml and bounded(json_path)==config and bounded(registry_path)==registry,'host_vm_config_changed_during_read')
    result=dict(schema='automata-host-vm-binding-1',instance=instance,serial='127.0.0.1:'+str(port),
        manager_identity=[str(info['index']),info['pid'],info.get('created_timestamp')],vm_name=name,vm_uuid=uuid,
        ui_process=ui,listener_process=vm,listeners=rows,
        config_files=[dict(path=str(p),sha256=hashlib.sha256(b).hexdigest()) for p,b in ((xml_path,xml),(json_path,config),(registry_path,registry))],
        proof_kind='fresh_host_process_and_config_chain_not_guest_boot',device_commands=0)
    return result

def identity(proof):
    return hashlib.sha256(json.dumps(proof,sort_keys=True,separators=(',',':')).encode('utf8')).hexdigest()
