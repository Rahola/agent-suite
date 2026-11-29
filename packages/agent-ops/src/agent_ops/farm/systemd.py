"""The systemd timer that re-checks the farm's agents and refreshes the portal."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


def _systemd(farm: dict[str, Any], out: Path) -> dict[str, str]:
    unit = f"agent-farm-{farm['name']}-check"
    service = f"""[Unit]
Description=agent-factory: check the {farm["name"]} farm's agents and refresh its portal
After=docker.service network-online.target

[Service]
Type=oneshot
WorkingDirectory={out}
EnvironmentFile={out}/.env
ExecStart={sys.executable} -m agent_factory.cli farm check {out}
NoNewPrivileges=true
PrivateTmp=true
"""
    timer = f"""[Unit]
Description=Check the {farm["name"]} farm every hour

[Timer]
OnBootSec=5min
OnCalendar=hourly
RandomizedDelaySec=5min
Persistent=true

[Install]
WantedBy=timers.target
"""
    return {f"systemd/{unit}.service": service, f"systemd/{unit}.timer": timer}
