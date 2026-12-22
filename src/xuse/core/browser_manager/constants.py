import os
from pathlib import Path

from xuse.core.config_loader import PROJECT_ROOT as CONFIG_PROJECT_ROOT

PROJECT_ROOT: Path = CONFIG_PROJECT_ROOT
DEFAULT_WDM_CACHE_PATH: Path = PROJECT_ROOT / ".wdm_cache"

WDM_SSL_VERIFY_ENV = "WDM_SSL_VERIFY"

def set_wdm_ssl_verify(enabled: bool) -> None:
    os.environ[WDM_SSL_VERIFY_ENV] = '1' if enabled else '0'
