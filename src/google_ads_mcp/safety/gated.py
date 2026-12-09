"""Writes that preview/apply cannot show faithfully; refused unless opted in."""

from __future__ import annotations

from google_ads_mcp.errors import GuardrailViolation
from google_ads_mcp.types import Operation

# Matched on method name: service strings have several spellings that resolve
# to the same SDK service. GoogleAdsService.Mutate needs no entry because the
# generic dispatcher cannot build its request type.
_GATED_METHODS = frozenset(
    {
        "add_batch_job_operations",
        "add_offline_user_data_job_operations",
        "apply_recommendation",
        "create_offline_user_data_job",
        "mutate_batch_job",
        "mutate_recommendation_subscription",
        "run_batch_job",
        "run_offline_user_data_job",
        "upload_user_data",
    }
)
_GATED_OPERATION_SERVICES = frozenset({"recommendation_subscription"})


def check_method_allowed(method: str, *, allow_unpreviewed_writes: bool) -> None:
    if method in _GATED_METHODS and not allow_unpreviewed_writes:
        raise _refusal(method)


def check_operations_allowed(
    operations: list[Operation], *, allow_unpreviewed_writes: bool
) -> None:
    for op in operations:
        if op.service in _GATED_OPERATION_SERVICES and not allow_unpreviewed_writes:
            raise _refusal(op.service)


def _refusal(name: str) -> GuardrailViolation:
    return GuardrailViolation(
        f"'{name}' is disabled by default. The operator can enable it by setting "
        "GOOGLE_ADS_MCP_ALLOW_UNPREVIEWED_WRITES=true. For ordinary writes use "
        "the `mutate` tool."
    )
