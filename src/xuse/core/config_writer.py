"""Safe writer for config/accounts.json.

Every mutation: load fresh from disk (never trust an in-memory copy) ->
apply -> validate every account with the pydantic models -> timestamped
backup -> atomic temp-file replace. A failed write leaves the original
file untouched.
"""
import json
import logging
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from pydantic import ValidationError

from xuse.core.config_loader import normalize_account_dict
from xuse.models import AccountConfig, ActionConfig
from xuse.utils.proxy_manager import validate_proxy_url

logger = logging.getLogger(__name__)


class ConfigWriteError(Exception):
    """Validation or IO failure while mutating accounts.json. The original
    file is guaranteed untouched when this is raised."""


class AccountsConfigWriter:
    def __init__(self, accounts_file: Path, backups_dir: Optional[Path] = None,
                 max_backups: int = 10):
        self.accounts_file = Path(accounts_file)
        self.backups_dir = (Path(backups_dir) if backups_dir
                            else self.accounts_file.parent / "backups")
        self.max_backups = int(max_backups)

    def load(self) -> List[Dict[str, Any]]:
        if not self.accounts_file.is_file():
            return []
        try:
            data = json.loads(self.accounts_file.read_text(encoding="utf-8"))
        except Exception as e:
            raise ConfigWriteError(f"Could not read {self.accounts_file}: {e}") from e
        if not isinstance(data, list):
            raise ConfigWriteError(f"{self.accounts_file} does not contain a JSON array.")
        return data

    def mutate(self, mutate_fn: Callable[[List[Dict[str, Any]]], List[Dict[str, Any]]]
               ) -> List[Dict[str, Any]]:
        accounts = self.load()
        updated = mutate_fn(accounts)
        self._validate(updated)
        self._backup()
        self._atomic_write(updated)
        return updated

    def _validate(self, accounts: List[Dict[str, Any]]) -> None:
        errors: List[str] = []
        account_ids = set()
        for acc in accounts:
            label = acc.get("account_id", "<unknown>") if isinstance(acc, dict) else "<unknown>"
            if not isinstance(label, str):
                label = "<unknown>"
            normalized = normalize_account_dict(acc) if isinstance(acc, dict) else acc
            try:
                AccountConfig.model_validate(normalized)
            except ValidationError as exc:
                for problem in exc.errors(include_input=False, include_url=False):
                    field = ".".join(str(part) for part in problem["loc"]) or "account"
                    detail = problem["type"]
                    bound = {"string_too_long": "max_length",
                             "string_too_short": "min_length"}.get(detail)
                    limit = (problem.get("ctx") or {}).get(bound) if bound else None
                    if isinstance(limit, int) and not isinstance(limit, bool):
                        detail += f", {bound}={limit}"
                    errors.append(f"{label}: invalid {field} ({detail}).")
            except Exception:
                errors.append(f"{label}: invalid account configuration.")
            if not isinstance(acc, dict):
                continue
            account_id = acc.get("account_id")
            if isinstance(account_id, str):
                if account_id in account_ids:
                    errors.append(f"Duplicate account id '{account_id}'.")
                account_ids.add(account_id)
            action_config = normalized.get("action_config")
            if isinstance(action_config, dict):
                unknown = sorted(set(action_config) - set(ActionConfig.model_fields))
                if unknown:
                    errors.append(
                        f"{label}: unknown action_config key(s): {', '.join(unknown)}")
            proxy = normalized.get("proxy")
            if proxy and str(proxy).strip():
                self._validate_proxy(label, str(proxy).strip(), errors)
        if errors:
            raise ConfigWriteError("Validation failed: " + "; ".join(errors))

    @staticmethod
    def _validate_proxy(label: str, proxy: str, errors: List[str]) -> None:
        """Accounts may carry a direct proxy URL (same rules as the MCP proxy
        tools) or a pool:<name> reference, which only accounts may use."""
        if proxy.startswith("pool:"):
            if not proxy[len("pool:"):].strip():
                errors.append(f"{label}: proxy pool reference 'pool:' has no pool name.")
            return
        try:
            validate_proxy_url(proxy)
        except ValueError as e:
            errors.append(f"{label}: {e}")

    def _backup(self) -> None:
        if not self.accounts_file.is_file() or self.max_backups <= 0:
            return
        try:
            self.backups_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            shutil.copy2(self.accounts_file, self.backups_dir / f"accounts-{stamp}.json")
        except OSError as e:
            raise ConfigWriteError(
                f"Backup of {self.accounts_file} failed: {e}") from e
        backups = sorted(self.backups_dir.glob("accounts-*.json"))
        for old in backups[:-self.max_backups]:
            try:
                old.unlink()
            except OSError:
                logger.warning("Could not prune old backup %s", old)

    def _atomic_write(self, accounts: List[Dict[str, Any]]) -> None:
        target = self.accounts_file
        fd, tmp_name = None, None
        try:
            fd, tmp_name = tempfile.mkstemp(dir=str(target.parent),
                                            prefix=".accounts-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                fd = None
                json.dump(accounts, f, indent=2, ensure_ascii=False)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, target)
        except Exception as e:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if tmp_name is not None:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
            raise ConfigWriteError(f"Failed to write {target}: {e}") from e
