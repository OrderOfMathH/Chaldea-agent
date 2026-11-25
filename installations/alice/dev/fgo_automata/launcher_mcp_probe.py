"""Bounded real SDK/STDIO checks. No model, fake input, device or task start."""
import asyncio
import json
import os
from pathlib import Path
import sys


async def check():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    base = Path(__file__).resolve().parents[1] / 'codex_bridge'
    reports = []
    for name, script, arguments, calls in (
        ('chaldea_bridge06', 'server.py', ['--session', str(base/'runs/default')], ['get_capabilities']),
        ('chaldea_tasks06', 'task_server.py', ['--root', str(base/'runs/tasks')], ['get_task_capabilities', 'list_tasks']),
    ):
        server = StdioServerParameters(command=sys.executable,
            args=[str(base/script)] + arguments,
            env=dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8'))
        async with stdio_client(server) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                names = sorted(t.name for t in (await client.list_tools()).tools)
                if 'execute_next_step' in names or 'start_task' in names:
                    raise RuntimeError('Unexpected execution tool exposed')
                for call in calls:
                    response = await client.call_tool(call, {})
                    if response.is_error:
                        raise RuntimeError(name + ': ' + call + ' failed')
                reports.append(dict(server=name, tools=names, calls=calls, protocol_verified=True))
    return dict(status='protocol_verified', servers=reports, model_called=False,
                bbc_contacted=False, device_dispatch=False, game_actions=0)


if __name__ == '__main__':
    try:
        print(json.dumps(asyncio.run(asyncio.wait_for(check(), 35)), ensure_ascii=False))
    except Exception as exc:
        print(json.dumps(dict(status='failed', error=str(exc), model_called=False,
                              device_dispatch=False), ensure_ascii=False))
        sys.exit(1)
