"""MCP task control over TaskService; no path/start/model/dispatch tool."""
import argparse
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from task_service import TaskService,DEFAULT_ROOT


def create_server(service):
    server=MCPServer('chaldea_tasks06',version='0.1.0',instructions='Persistent task status and stop only. Blocked requests are not executions. No game input or model launch.')
    read=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False)
    write=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=True,openWorldHint=False)
    @server.tool(annotations=read)
    def get_task_capabilities()->dict:return service.capabilities()
    @server.tool(annotations=read)
    def list_tasks(limit:int=50)->dict:return service.list_tasks(limit)
    @server.tool(annotations=read)
    def get_task_status(task_id:str)->dict:return service.task_status(task_id)
    @server.tool(annotations=read)
    def get_task_events(task_id:str,after:int=0,limit:int=50)->dict:return service.events(task_id,after,limit)
    @server.tool(annotations=write)
    def pause_at_boundary(task_id:str)->dict:return service.pause_at_boundary(task_id)
    @server.tool(annotations=write)
    def stop_task(task_id:str)->dict:return service.stop_task(task_id)
    @server.tool(annotations=write)
    def reconcile_task(task_id:str)->dict:return service.reconcile(task_id)
    return server


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',default=str(DEFAULT_ROOT));p.add_argument('--session-host',action='store_true');a=p.parse_args()
    if a.session_host:
        from task_session import SessionTaskView
        service=SessionTaskView(a.root)
    else:service=TaskService(a.root)
    create_server(service).run(transport='stdio')
