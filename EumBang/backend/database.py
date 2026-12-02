"""Firebase access for the standalone 이음방 room backend.

Credentials remain in the ignored repository-level authentication directory.
Prefer the EumBang-specific configuration; retain the original config as a fallback.
"""

import json
import os
from pathlib import Path

import pyrebase


def _auth_file():
    configured = os.environ.get("FIREBASE_AUTH_FILE")
    if configured:
        return Path(configured).expanduser().resolve()
    folder = Path(__file__).resolve().parents[2] / "authentication"
    eumbang_config = folder / "eumbang_firebase_auth.json"
    return eumbang_config if eumbang_config.is_file() else folder / "firebase_auth.json"


def _firebase_config(auth_file=None):
    """Load a config and attach server credentials without editing credential JSON.

    FIREBASE_SERVICE_ACCOUNT_FILE explicitly selects a private key. Otherwise,
    eumbang_firebase_auth.json can use the sibling eumbang_service_account.json.
    The legacy marketplace configuration is never modified.
    """
    auth_file = Path(auth_file) if auth_file is not None else _auth_file()
    with auth_file.open(encoding="utf-8") as file:
        config = json.load(file)
    if not isinstance(config, dict):
        raise ValueError('Firebase configuration must be a JSON object.')
    required = ('apiKey', 'authDomain', 'databaseURL', 'storageBucket')
    if any(not config.get(key) for key in required):
        raise ValueError('Firebase configuration is missing required connection fields.')
    account = os.environ.get('FIREBASE_SERVICE_ACCOUNT_FILE') or config.get('serviceAccount')
    if not account and auth_file.name == 'eumbang_firebase_auth.json':
        sibling = auth_file.with_name('eumbang_service_account.json')
        if sibling.is_file():
            account = str(sibling)
    if isinstance(account, str):
        path = Path(account).expanduser()
        if not path.is_absolute():
            path = auth_file.parent / path
        if not path.is_file():
            raise FileNotFoundError('Firebase service account file is missing.')
        config['serviceAccount'] = str(path.resolve())
    elif isinstance(account, dict):
        config['serviceAccount'] = account
    elif account:
        raise ValueError('Firebase service account must be a file path or JSON object.')
    return config


class RoomDBhandler:
    """Create a Firebase database client for room operations."""

    def __init__(self):
        self.db = pyrebase.initialize_app(_firebase_config()).database()
