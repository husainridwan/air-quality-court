"""Read the YAML settings files in config/."""

from pathlib import Path

import yaml


def load_yaml(path: Path) -> dict:
    """Returns the file's contents as a dict.

    Raises FileNotFoundError if the file is missing,
    and TypeError if the top level is not a mapping (key: value pairs).
    """
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not isinstance(data, dict):
        raise TypeError(
            f"Top level of YAML file must be a mapping (key: value pairs), got {type(data).__name__}"
        )

    return data
