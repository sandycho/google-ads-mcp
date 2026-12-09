# pyright: reportUnknownMemberType=false
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from google_ads_mcp.ads.client import build_client
from google_ads_mcp.auth.credentials import Credentials


def test_client_is_pinned_to_the_supported_api_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def load(config: dict[str, Any], version: str | None = None) -> Any:
        seen["version"] = version
        return MagicMock()

    monkeypatch.setattr("google_ads_mcp.ads.client.GoogleAdsClient.load_from_dict", load)

    build_client(
        Credentials(
            developer_token="t",
            oauth_client_id="i",
            oauth_client_secret="s",
            refresh_token="r",
            login_customer_id=None,
        )
    )

    assert seen["version"] == "v26"
