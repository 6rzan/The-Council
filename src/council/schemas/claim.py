"""Claim schemas (data-model.md §Claim)."""
from __future__ import annotations

from enum import Enum
from urllib.parse import urlparse

from pydantic import BaseModel, Field, model_validator


def is_wikipedia_url(url: str) -> bool:
    """True only for http(s) URLs whose host is wikipedia.org or a subdomain."""
    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and (
        host == "wikipedia.org" or host.endswith(".wikipedia.org")
    )


class ClaimStatus(str, Enum):
    supported = "supported"
    unsupported = "unsupported"
    uncertain = "uncertain"


class Claim(BaseModel):
    """A factual assertion surfaced during debate and its check result.

    Rule (FR-004/FR-005): a Claim with status != supported MUST NOT appear as
    established fact in the Verdict Brief; claim_guard strips such claims.
    """

    text: str = Field(..., min_length=1)
    status: ClaimStatus
    source_title: str | None = None
    source_url: str | None = None
    evidence: str | None = None

    @model_validator(mode="after")
    def _source_required_when_not_uncertain(self) -> Claim:
        if self.status != ClaimStatus.uncertain:
            if not self.source_title or not self.source_url:
                raise ValueError(
                    "source_title and source_url are required when status != uncertain"
                )
            # Wikipedia is the configured public source (research R3).
            if not is_wikipedia_url(self.source_url):
                raise ValueError("source_url must be a Wikipedia URL")
        elif self.source_url and not is_wikipedia_url(self.source_url):
            self.source_url = None  # model output is untrusted; never link elsewhere
        return self
