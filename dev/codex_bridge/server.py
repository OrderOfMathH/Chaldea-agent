"""Real MCP STDIO via official SDK; standard output is protocol-only."""
import argparse
import json
from pathlib import Path
import time
from mcp.server import MCPServer
from core import Bridge


def create_server(bridge, fake_actions=False, audit_file=None):
    from mcp.types import ToolAnnotations
    class AuditedServer(MCPServer):
        async def list_tools(self):
            listed=await super().list_tools()
            if audit_file:
                with Path(audit_file).open('a',encoding='utf-8') as stream:
                    stream.write(json.dumps(dict(event='tools/list',stamp=time.time(),
                        tools=[t.name for t in listed]),ensure_ascii=False)+'\n')
            return listed
    server=AuditedServer('chaldea_bridge06',version='0.2.0',
        instructions='Read-only Automata bridge. Execution observations are synthetic or unknown. '
                     'Monitor candidates are independent; freshness is not visual verification. '
                     'Never treat plan predictions as live evidence. No game device adapter exists here.')
    read=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False)
    write=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=True,openWorldHint=False)

    @server.tool(annotations=read)
    def get_capabilities() -> dict:
        """List code/local/live evidence scopes; no game actions."""
        return bridge.get_capabilities()

    @server.tool(annotations=read)
    def validate_plan() -> dict:
        """Verify fixed original T1, separating confirmed input from missing runtime capability."""
        return bridge.validate_plan()

    @server.tool(annotations=read)
    def load_plan_snapshot() -> dict:
        """Read frozen automata-handoff-1 and prediction-only step contract."""
        return bridge.load_plan_snapshot()

    @server.tool(annotations=read)
    def get_state() -> dict:
        """Read persistent state, versions, freshness and explicit synthetic/unknown origin."""
        return bridge.get_state()

    @server.tool(annotations=read)
    def observe() -> dict:
        """Read the latest accepted observation; does not capture or manufacture a new frame."""
        return bridge.get_state()

    @server.tool(annotations=read)
    def read_monitor() -> dict:
        """Review existing publication binding, boot clock and per-field evidence; no capture or truth promotion."""
        return bridge.read_monitor()

    @server.tool(annotations=read)
    def read_candidates() -> dict:
        """Read configured 03 historical packet and original frame hash. Does not grant freshness or execution."""
        return bridge.read_candidates()

    @server.tool(annotations=read)
    def preview_next_step() -> dict:
        """Preview only current allowed semantic action or blockers; never dispatch."""
        return bridge.preview_next_step()

    @server.tool(annotations=read)
    def get_operation(operation_id: str) -> dict:
        """Read intent/dispatch/native-return/effect-confirmation and reconciliation status."""
        return bridge.get_operation(operation_id)

    @server.tool(annotations=read)
    def get_events(after: int=0,limit: int=50) -> dict:
        """Read ordered durable events with a pagination cursor (max 100)."""
        return bridge.get_events(after,limit)

    @server.tool(annotations=read)
    def get_evidence(evidence_id: str) -> dict:
        """Read an evidence ID from get_capabilities.evidence_ids; no arbitrary paths."""
        return bridge.get_evidence(evidence_id)

    @server.tool(annotations=write)
    def stop_session() -> dict:
        """Latch independent STOP. Prevent further dispatch; cannot retract an in-flight call or close FGO."""
        return bridge.stop_session()

    if fake_actions:
        @server.tool(annotations=write)
        def execute_next_step(decision: dict) -> dict:
            """OFFLINE ONLY. Queue one exact preview decision; separate fake worker consumes it once."""
            return bridge.submit_decision(decision)
    return server


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session',required=True); p.add_argument('--fake-actions',action='store_true')
    p.add_argument('--monitor-directory')
    p.add_argument('--candidate-file')
    p.add_argument('--audit-file',help='Optional local tools/list audit for connectivity acceptance')
    args=p.parse_args()
    create_server(Bridge(args.session,monitor_directory=args.monitor_directory,candidate_file=args.candidate_file),args.fake_actions,args.audit_file).run(transport='stdio')


if __name__=='__main__': main()
