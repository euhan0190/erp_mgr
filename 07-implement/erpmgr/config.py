"""실행 설정. 환경변수로 바꾼다."""
import os
from pathlib import Path


def _default_data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "erpmgr"


DATA_DIR = Path(os.environ.get("ERPMGR_DATA_DIR") or _default_data_dir())
PKG_DIR = Path(__file__).resolve().parent
STATIC_DIR = PKG_DIR / "static"
CATALOG_FILE = Path(os.environ.get("ERPMGR_CATALOG") or PKG_DIR / "catalog" / "catalog.json")
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ERPMGR_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h.strip()]
DEFAULT_ERP_URL = os.environ.get("ERPMGR_DEFAULT_URL", "https://erp.ptec.kr")
ERP_TIMEOUT = float(os.environ.get("ERPMGR_ERP_TIMEOUT", "60"))
MAX_RESULT_CHARS = int(os.environ.get("ERPMGR_MAX_RESULT", "120000"))
