"""Check raw files against their JSON Schema contract before anything reads them."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator


class ContractError(Exception):
    """Raised when a raw file does not match its contract."""


def load_schema(path: Path) -> dict:
    """Read a schema file and make sure it is itself a valid schema."""
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def find_violations(root: Path, schema: dict, per_file: int = 3) -> list[dict]:
    """Every contract problem under root/date=*/, at most `per_file` for each file.

    Each problem is {"file": str, "where": "responses/0/results/3/value", "message": str}.
    """
    if per_file < 1:
        raise ValueError("per_file must be positive")

    validator = Draft202012Validator(schema)
    violations = []
    for path in sorted(root.glob("date=*/*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            violations.append(
                {
                    "file": str(path),
                    "where": "",
                    "message": f"not valid JSON: {error}",
                }
            )
            continue

        errors = sorted(
            validator.iter_errors(data),
            key=lambda error: tuple(
                (0, part) if isinstance(part, int) else (1, str(part))
                for part in error.absolute_path
            ),
        )
        for error in errors[:per_file]:
            where = "/".join(str(part) for part in error.absolute_path)
            violations.append(
                {"file": str(path), "where": where, "message": error.message}
            )
    return violations


def check_contract(root: Path, schema_path: Path) -> int:
    """Return the number of files checked, or raise ContractError naming every problem."""
    schema = load_schema(schema_path)
    violations = find_violations(root, schema)
    files = sorted(root.glob("date=*/*.json"))
    if not files:
        raise FileNotFoundError(f"No JSON files found under {root}/date=*/*.json")

    if not violations:
        return len(files)

    message_lines = [f"{len(violations)} contract problems:"]
    for violation in violations[:20]:
        message_lines.append(
            f"{violation['file']}  [{violation['where'] or 'file'}]  {violation['message'][:140]}"
        )
    if len(violations) > 20:
        message_lines.append(f"... and {len(violations) - 20} more")
    raise ContractError("\n".join(message_lines))
