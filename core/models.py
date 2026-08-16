from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional
from uuid import uuid4


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return "%s_%s" % (prefix, uuid4().hex[:10])


@dataclass
class Event:
    id: str
    timestamp: str
    campaign_id: str
    scene_id: str
    actor: str
    content: str
    accepted: bool = True
    version_group: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        campaign_id: str,
        scene_id: str,
        actor: str,
        content: str,
        accepted: bool = True,
        version_group: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> "Event":
        return cls(
            id=new_id("evt"),
            timestamp=now_iso(),
            campaign_id=campaign_id,
            scene_id=scene_id,
            actor=actor,
            content=content,
            accepted=accepted,
            version_group=version_group or new_id("retry"),
            metadata=metadata or {},
        )

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)
