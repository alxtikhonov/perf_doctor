"""YAML config loading.

Responsibility
--------------
Read a project YAML file from disk, resolve ``${ENV_VAR}`` references
(used for secrets such as AI provider API keys so they never live in the
YAML file itself), and validate the result into an :class:`AppConfig`.

Input model
-----------
A filesystem path to a YAML file.

Output model
------------
:class:`~perf_doctor.config.models.AppConfig`.

Algorithm
---------
1. Read the file as text.
2. Substitute ``${VAR_NAME}`` tokens with ``os.environ[VAR_NAME]``, raising a
   clear error if a referenced variable is unset.
3. Parse YAML with ``yaml.safe_load``.
4. Validate against :class:`AppConfig`; Pydantic errors are re-raised as
   :class:`ConfigError` with the offending file path attached.

Limitations
-----------
No support for multi-file includes/inheritance; a project is exactly one
YAML file. This is deliberate -- keeping configuration flat and explicit
makes it easy to reason about (and to show an AI provider a compact,
complete description of the architecture context).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from perf_doctor.config.models import AppConfig

_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class ConfigError(Exception):
    """Raised when a config file cannot be read or fails validation."""


def _substitute_env_vars(text: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        var_name = match.group(1)
        if var_name not in os.environ:
            raise ConfigError(
                f"Config references ${{{var_name}}} but that environment variable is not set."
            )
        return os.environ[var_name]

    return _ENV_VAR_PATTERN.sub(_replace, text)


def load_config(path: str | Path) -> AppConfig:
    """Load and validate a perf-doctor project config file."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Config file not found: {p} (checked relative to {Path.cwd()})")

    raw_text = p.read_text(encoding="utf-8")
    resolved_text = _substitute_env_vars(raw_text)

    try:
        data = yaml.safe_load(resolved_text) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {p}: {exc}") from exc

    try:
        return AppConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"Invalid configuration in {p}:\n{exc}") from exc
