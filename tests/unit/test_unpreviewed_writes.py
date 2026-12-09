# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from google_ads_mcp.observability.activity import ActivityEvent
from google_ads_mcp.observability.audit import AuditEvent
from google_ads_mcp.safety.allowlist import CustomerAllowlist
from google_ads_mcp.server import build_server
from google_ads_mcp.settings import Settings

_CUSTOMER = "1234567890"


class _RecordingAudit:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def record(self, event: AuditEvent) -> None:
        self.events.append(event)


class _NullActivity:
    def record(self, event: ActivityEvent) -> None:
        pass


def _call(server: Any, name: str, args: dict[str, Any]) -> Any:
    return asyncio.run(server.call_tool(name, args))


def _tool_names(server: Any) -> set[str]:
    return {t.name for t in asyncio.run(server.list_tools())}


@pytest.mark.parametrize("tool", ["apply_recommendation", "batch_job", "offline_user_data_job"])
def test_unpreviewed_write_tools_are_absent_by_default(tool: str) -> None:
    server = build_server(settings=Settings(), client=MagicMock())

    assert tool not in _tool_names(server)


@pytest.mark.parametrize("tool", ["apply_recommendation", "batch_job", "offline_user_data_job"])
def test_unpreviewed_write_tools_are_registered_on_opt_in(tool: str) -> None:
    server = build_server(settings=Settings(allow_unpreviewed_writes=True), client=MagicMock())

    assert tool in _tool_names(server)


def test_opt_in_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_ADS_MCP_ALLOW_UNPREVIEWED_WRITES", "true")

    assert Settings().allow_unpreviewed_writes is True


@pytest.mark.parametrize(
    ("service", "method"),
    [
        ("recommendation_service", "apply_recommendation"),
        ("RecommendationService", "apply_recommendation"),
        ("recommendation_subscription_service", "mutate_recommendation_subscription"),
        ("batch_job_service", "mutate_batch_job"),
        ("batch_job_service", "add_batch_job_operations"),
        ("batch_job_service", "run_batch_job"),
        ("offline_user_data_job_service", "create_offline_user_data_job"),
        ("offline_user_data_job_service", "add_offline_user_data_job_operations"),
        ("offline_user_data_job_service", "run_offline_user_data_job"),
        ("user_data_service", "upload_user_data"),
    ],
)
def test_call_mutate_rpc_refuses_gated_methods(service: str, method: str) -> None:
    audit = _RecordingAudit()
    server = build_server(
        settings=Settings(),
        client=MagicMock(),
        audit=audit,
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )

    with pytest.raises(ToolError, match="GOOGLE_ADS_MCP_ALLOW_UNPREVIEWED_WRITES"):
        _call(
            server,
            "call_mutate_rpc",
            {"customer_id": _CUSTOMER, "service": service, "method": method, "params": {}},
        )

    assert [e.outcome for e in audit.events] == ["guardrail_rejection"]


def test_mutate_refuses_recommendation_auto_apply_subscription() -> None:
    audit = _RecordingAudit()
    server = build_server(
        settings=Settings(),
        client=MagicMock(),
        audit=audit,
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )
    operation = {
        "service": "recommendation_subscription",
        "op": "create",
        "resource": {"type_": "KEYWORD", "status": "ENABLED"},
    }

    with pytest.raises(ToolError, match="GOOGLE_ADS_MCP_ALLOW_UNPREVIEWED_WRITES"):
        _call(server, "mutate", {"customer_id": _CUSTOMER, "operations": [operation]})

    assert [e.outcome for e in audit.events] == ["guardrail_rejection"]


def test_call_mutate_rpc_previews_gated_method_on_opt_in() -> None:
    audit = _RecordingAudit()
    server = build_server(
        settings=Settings(allow_unpreviewed_writes=True),
        client=MagicMock(),
        audit=audit,
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )

    _call(
        server,
        "call_mutate_rpc",
        {
            "customer_id": _CUSTOMER,
            "service": "batch_job_service",
            "method": "run_batch_job",
            "params": {},
        },
    )

    assert [e.outcome for e in audit.events] == ["ok"]


_BATCH_JOB = f"customers/{_CUSTOMER}/batchJobs/1"
_USER_JOB = f"customers/{_CUSTOMER}/offlineUserDataJobs/1"


_JOB_WRITES: list[tuple[str, dict[str, Any], str]] = [
    ("batch_job", {"action": "create"}, "mutate_batch_job"),
    (
        "batch_job",
        {
            "action": "add_operations",
            "resource_name": _BATCH_JOB,
            "operations": [{"service": "campaign", "op": "create", "resource": {}}],
        },
        "add_batch_job_operations",
    ),
    ("batch_job", {"action": "run", "resource_name": _BATCH_JOB}, "run_batch_job"),
    (
        "offline_user_data_job",
        {"action": "create", "job": {"type_": "CUSTOMER_MATCH_USER_LIST"}},
        "create_offline_user_data_job",
    ),
    (
        "offline_user_data_job",
        {
            "action": "add_operations",
            "resource_name": _USER_JOB,
            "operations": [{"remove_all": True}],
        },
        "add_offline_user_data_job_operations",
    ),
    (
        "offline_user_data_job",
        {"action": "run", "resource_name": _USER_JOB},
        "run_offline_user_data_job",
    ),
]


@pytest.mark.parametrize(("tool", "args", "method"), _JOB_WRITES)
def test_job_writes_are_audited(
    monkeypatch: pytest.MonkeyPatch, tool: str, args: dict[str, Any], method: str
) -> None:
    def invoke(*args: Any, **kwargs: Any) -> None:
        return None

    def to_dict(message: Any) -> dict[str, Any]:
        return {}

    monkeypatch.setattr("google_ads_mcp.tools.layer1.rpc_impl.invoke", invoke)
    monkeypatch.setattr("google_ads_mcp.tools.layer1._proto.message_to_dict", to_dict)
    audit = _RecordingAudit()
    server = build_server(
        settings=Settings(allow_unpreviewed_writes=True),
        client=MagicMock(),
        audit=audit,
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )

    _call(server, tool, {"customer_id": _CUSTOMER, **args})

    [event] = audit.events
    assert (event.phase, event.outcome) == ("apply", "ok")
    assert event.rpc_call is not None
    assert event.rpc_call.method == method


def test_failed_job_write_is_audited(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("nope")

    monkeypatch.setattr("google_ads_mcp.tools.layer1.rpc_impl.invoke", boom)
    audit = _RecordingAudit()
    server = build_server(
        settings=Settings(allow_unpreviewed_writes=True),
        client=MagicMock(),
        audit=audit,
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )

    with pytest.raises(ToolError):
        _call(server, "batch_job", {"customer_id": _CUSTOMER, "action": "create"})

    assert [(e.phase, e.outcome) for e in audit.events] == [("apply", "api_error")]


@pytest.mark.parametrize(
    "resource",
    [{"name": "c"}, {"name": "c", "status": "UNSPECIFIED"}, {"name": "c", "status": None}],
)
def test_new_campaign_defaults_to_paused(tmp_path: Path, resource: dict[str, Any]) -> None:
    server = build_server(
        settings=Settings(audit_log_path=tmp_path / "audit.log"),
        client=MagicMock(),
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )

    result = _call(
        server,
        "mutate",
        {
            "customer_id": _CUSTOMER,
            "operations": [{"service": "campaign", "op": "create", "resource": resource}],
        },
    )

    assert "status: PAUSED" in str(result)


def test_explicit_campaign_status_is_kept() -> None:
    server = build_server(
        settings=Settings(),
        client=MagicMock(),
        audit=_RecordingAudit(),
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )
    operation = {"service": "campaign", "op": "create", "resource": {"status": "ENABLED"}}

    result = _call(server, "mutate", {"customer_id": _CUSTOMER, "operations": [operation]})

    assert "status: ENABLED" in str(result)


def test_new_campaign_via_campaign_service_defaults_to_paused() -> None:
    audit = _RecordingAudit()
    server = build_server(
        settings=Settings(),
        client=MagicMock(),
        audit=audit,
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )

    _call(
        server,
        "call_mutate_rpc",
        {
            "customer_id": _CUSTOMER,
            "service": "campaign_service",
            "method": "mutate_campaigns",
            "params": {"operations": [{"create": {"name": "c"}}]},
        },
    )

    [event] = audit.events
    assert event.rpc_call is not None
    assert event.rpc_call.params == {"operations": [{"create": {"name": "c", "status": "PAUSED"}}]}


@pytest.mark.parametrize(
    ("tool", "method"),
    [("call_mutate_rpc", "mutate_campaigns"), ("call_read_rpc", "list_invoices")],
)
def test_params_cannot_override_the_allowlisted_customer(tool: str, method: str) -> None:
    server = build_server(
        settings=Settings(),
        client=MagicMock(),
        audit=_RecordingAudit(),
        activity=_NullActivity(),
        allowlist=CustomerAllowlist(fetch=lambda: [_CUSTOMER]),
    )

    with pytest.raises(ToolError, match="customer_id"):
        _call(
            server,
            tool,
            {
                "customer_id": _CUSTOMER,
                "service": "campaign_service",
                "method": method,
                "params": {"customer_id": "9999999999"},
            },
        )


@pytest.mark.parametrize(
    ("tool", "argument"),
    [("set_campaign_budget", "daily_amount"), ("set_keyword_bid", "cpc_amount")],
)
def test_money_arguments_are_in_account_currency(tool: str, argument: str) -> None:
    server = build_server(settings=Settings(), client=MagicMock())

    [found] = [t for t in asyncio.run(server.list_tools()) if t.name == tool]

    assert argument in found.inputSchema["properties"]
    assert "account currency" in found.inputSchema["properties"][argument]["description"]
    assert "USD" not in f"{found.description}{found.inputSchema}"
