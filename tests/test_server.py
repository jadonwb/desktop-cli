import asyncio
import json

import pytest
from mcp import MCPError, types

from desktop_mcp import server


def test_schema_is_applied_before_dispatch(monkeypatch):
    async def unexpected(args):
        pytest.fail('invalid request reached dispatch')
    monkeypatch.setattr(server, 'dispatch', unexpected)
    result = asyncio.run(server.call_tool(None, types.CallToolRequestParams(
        name='desktop', arguments={'op': 'status', 'run_id': 'x', 'unexpected': True})))
    assert result.is_error
    assert json.loads(result.content[0].text)['reason'] == 'invalid_request'


def test_unknown_tool_is_protocol_error():
    with pytest.raises(MCPError):
        asyncio.run(server.call_tool(None, types.CallToolRequestParams(name='unknown', arguments={})))


def test_unexpected_errors_do_not_expose_internal_text(monkeypatch):
    async def fail(args):
        raise RuntimeError('private-synthetic-secret')
    monkeypatch.setattr(server, 'dispatch', fail)
    result = asyncio.run(server.call_tool(None, types.CallToolRequestParams(name='desktop', arguments={'op': 'observe'})))
    assert result.is_error
    assert 'private-synthetic-secret' not in result.content[0].text


def test_listed_tool_contains_primary_contract_without_instructions():
    schema = server.DESKTOP_SCHEMA['properties']
    assert 'run' in schema['op']['description']
    assert 'App:' in schema['mission']['description']
    assert 'Expect:' in server.TOOL_DESCRIPTION
    assert len(server.SERVER_INSTRUCTIONS.split()) < 250


@pytest.mark.parametrize('op', ['goal', 'plan'])
def test_removed_operations_are_rejected_at_mcp_boundary(monkeypatch, op):
    async def unexpected(args):
        pytest.fail('removed operation reached desktop dispatch')
    monkeypatch.setattr(server, 'dispatch', unexpected)
    result = asyncio.run(server.call_tool(None, types.CallToolRequestParams(name='desktop', arguments={'op': op})))
    assert result.is_error
    assert json.loads(result.content[0].text)['reason'] == 'invalid_request'


@pytest.mark.parametrize('op', ['goal', 'plan'])
def test_removed_operations_are_rejected_before_backend_reads(monkeypatch, op):
    from desktop_mcp import isolation, ops
    from desktop_mcp.errors import ToolError
    monkeypatch.setattr(isolation, 'check_boundary', lambda: pytest.fail('backend read for removed operation'))
    with pytest.raises(ToolError) as error:
        asyncio.run(ops.dispatch({'op': op}))
    assert error.value.reason == 'invalid_request'
