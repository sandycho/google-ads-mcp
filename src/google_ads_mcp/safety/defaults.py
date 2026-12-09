"""Safer values for fields the Google Ads API would otherwise default."""

from __future__ import annotations

from typing import Any, cast

from google_ads_mcp.types import Operation, RpcCall

_UNSET_STATUSES: tuple[object, ...] = (None, "", "UNSPECIFIED", 0)


def pause_new_campaigns(operations: list[Operation]) -> list[Operation]:
    return [
        op.model_copy(update={"resource": _paused(op.resource)})
        if op.service == "campaign" and op.op == "create"
        else op
        for op in operations
    ]


def pause_new_campaigns_in_rpc(rpc_call: RpcCall) -> RpcCall:
    entries = rpc_call.params.get("operations")
    if rpc_call.method != "mutate_campaigns" or not isinstance(entries, list):
        return rpc_call
    paused = [_paused_operation(e) for e in cast("list[Any]", entries)]
    return rpc_call.model_copy(update={"params": {**rpc_call.params, "operations": paused}})


def _paused_operation(entry: Any) -> Any:
    if not isinstance(entry, dict):
        return entry
    op = cast("dict[str, Any]", entry)
    create = op.get("create")
    if not isinstance(create, dict):
        return op
    return {**op, "create": _paused(cast("dict[str, Any]", create))}


def _paused(resource: dict[str, Any]) -> dict[str, Any]:
    if resource.get("status") in _UNSET_STATUSES:
        return {**resource, "status": "PAUSED"}
    return resource
