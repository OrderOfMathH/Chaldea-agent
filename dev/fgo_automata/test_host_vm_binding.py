"""Static identity-proof fixtures only; no device or host process queries."""
import json,tempfile,unittest
from copy import deepcopy
from pathlib import Path
from host_vm_binding import observe,identity,HostBindingError

class HostVMTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.name='MuMuPlayer-12.0-0';self.uuid='11111111-2222-3333-4444-555555555555'
        self.folder=self.root/'vms'/self.name;(self.folder/'configs').mkdir(parents=True)
        self.xml=self.folder/(self.name+'.nemu');self.config=self.folder/'configs/vm_config.json'
        self.xml.write_text('<VirtualBox xmlns="http://www.virtualbox.org/"><Machine name="%s" uuid="{%s}"><Hardware><Network><Adapter><NAT><Forwarding name="ADB_PORT" proto="1" hostip="0.0.0.0" hostport="16384" guestport="5555"/></NAT></Adapter></Network></Hardware></Machine></VirtualBox>'%(self.name,self.uuid),encoding='utf8')
        self.registry=self.root/'VirtualBox.xml'
        self.registry.write_text('<VirtualBox xmlns="http://www.virtualbox.org/"><Global><MachineRegistry><MachineEntry uuid="{%s}" src="%s"/></MachineRegistry></Global></VirtualBox>'%(self.uuid,str(self.xml)),encoding='utf8')
        self.config.write_text(json.dumps({'vm':{'nat':{'port_forward':{'adb':{'host_port':'16384'}}}}}),encoding='utf8')
        self.hypervisor=self.root/'Hypervisor/MuMuVMMHeadless.exe'
        self.info=dict(index='0',pid=10,created_timestamp=100,android_version='12.0',is_android_started=True,is_process_started=True,adb_host_ip='127.0.0.1',adb_port=16384)
        self.rows=[dict(ip='0.0.0.0',port=16384,pid=20)]
        self.procs={10:dict(pid=10,created=1,exe=str(self.root/'nx_device/12.0/shell/MuMuNxDevice.exe'),argv=['fixture-ui','--vm',self.name]),
            20:dict(pid=20,created=2,exe=str(self.hypervisor),argv=['fixture-vm','--comment',self.name,'--startvm',self.uuid])}
    def call(self):return observe(self.root,0,self.info,read_process=lambda p:deepcopy(self.procs[p]),read_listeners=lambda p:deepcopy(self.rows),hypervisor=self.hypervisor,registry_path=self.registry)
    def test_complete_chain_and_process_generation_part_of_identity(self):
        a=self.call();self.assertEqual(a['serial'],'127.0.0.1:16384');self.assertEqual(a['vm_uuid'],self.uuid)
        self.assertEqual(a['device_commands'],0);self.procs[20]['created']+=1
        self.assertNotEqual(identity(a),identity(self.call()))
    def test_wrong_UI_vm_or_executable_rejected(self):
        self.procs[10]['argv'][-1]='MuMuPlayer-12.0-1'
        with self.assertRaisesRegex(HostBindingError,'UI_instance'):self.call()
        self.procs[10]['argv'][-1]=self.name;self.procs[10]['exe']=str(self.root/'other/MuMuNxDevice.exe')
        with self.assertRaisesRegex(HostBindingError,'UI_instance'):self.call()
    def test_wrong_VM_uuid_or_listener_owner_rejected(self):
        self.procs[20]['argv'][-1]='22222222-2222-3333-4444-555555555555'
        with self.assertRaisesRegex(HostBindingError,'listener_process_or_UUID'):self.call()
        self.procs[20]['argv'][-1]=self.uuid;self.rows.append(dict(ip='127.0.0.1',port=16384,pid=30))
        with self.assertRaisesRegex(HostBindingError,'TCP_listener_ambiguous'):self.call()
    def test_mismatched_official_port_configs_rejected(self):
        self.config.write_text(json.dumps({'vm':{'nat':{'port_forward':{'adb':{'host_port':'16385'}}}}}),encoding='utf8')
        with self.assertRaisesRegex(HostBindingError,'json_port'):self.call()
        self.config.write_text(json.dumps({'vm':{'nat':{'port_forward':{'adb':{'host_port':'16384'}}}}}),encoding='utf8')
        self.xml.write_text(self.xml.read_text().replace('guestport="5555"','guestport="9999"'),encoding='utf8')
        with self.assertRaisesRegex(HostBindingError,'NAT_port'):self.call()
    def test_duplicate_command_option_or_unsafe_version_rejected(self):
        self.procs[10]['argv']+=['--vm',self.name]
        with self.assertRaisesRegex(HostBindingError,'option_ambiguous'):self.call()
        self.info['android_version']='../other'
        with self.assertRaisesRegex(HostBindingError,'version_unsupported'):self.call()
    def test_config_changed_while_observing_fails(self):
        def listener(port):
            self.config.write_text('{}',encoding='utf8');return deepcopy(self.rows)
        with self.assertRaisesRegex(HostBindingError,'changed_during_read'):
            observe(self.root,0,self.info,read_process=lambda p:self.procs[p],read_listeners=listener,hypervisor=self.hypervisor,registry_path=self.registry)

    def test_unregistered_or_ambiguous_UUID_path_rejected(self):
        original=self.registry.read_text(encoding='utf8')
        self.registry.write_text(original.replace(self.uuid,'22222222-2222-3333-4444-555555555555'),encoding='utf8')
        with self.assertRaisesRegex(HostBindingError,'registered_UUID'):self.call()
        self.registry.write_text(original.replace('</MachineRegistry>',original.split('<MachineRegistry>')[1].split('</MachineRegistry>')[0]+'</MachineRegistry>'),encoding='utf8')
        with self.assertRaisesRegex(HostBindingError,'registered_UUID'):self.call()

if __name__=='__main__':unittest.main()
