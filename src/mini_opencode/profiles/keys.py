"""Profile registry key validation shared by harness/provider registries."""

from __future__ import annotations


def validate_profile_key(key: str) -> None:
    """Validate a registry key of shape ``provider`` or ``provider:model``.

    Raises:
        ValueError: If the key is empty, has more than one colon, or has an
            empty provider/model half.
    """
    if not key or key.isspace():
        raise ValueError("Profile key must be a non-empty string")
    if key.count(":") > 1:
        raise ValueError(f"Profile key {key!r} must contain at most one ':'")
    provider, sep, model = key.partition(":")
    if sep and (not provider or not model):
        raise ValueError(f"Profile key {key!r} has an empty provider/model half")
