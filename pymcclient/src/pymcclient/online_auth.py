"""Online-mode session join abstraction."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Protocol
from urllib import request


class SessionJoiner(Protocol):
    def join_server(self, *, access_token: str, selected_profile: str, server_hash: str) -> None:
        """Tell Mojang session servers this profile is joining `server_hash`."""


@dataclass(frozen=True, slots=True)
class MojangSessionJoiner:
    endpoint: str = "https://sessionserver.mojang.com/session/minecraft/join"
    timeout: float = 10.0

    def join_server(self, *, access_token: str, selected_profile: str, server_hash: str) -> None:
        body = json.dumps(
            {
                "accessToken": access_token,
                "selectedProfile": selected_profile,
                "serverId": server_hash,
            }
        ).encode("utf-8")
        req = request.Request(
            self.endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with request.urlopen(req, timeout=self.timeout) as response:
            if response.status not in (200, 204):
                raise RuntimeError(f"Session join failed with HTTP {response.status}")


@dataclass(frozen=True, slots=True)
class OnlineProfile:
    username: str
    uuid: str
    access_token: str

    def join_server(self, server_hash: str, joiner: SessionJoiner | None = None) -> None:
        (joiner or MojangSessionJoiner()).join_server(
            access_token=self.access_token,
            selected_profile=self.uuid.replace("-", ""),
            server_hash=server_hash,
        )
