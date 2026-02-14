from __future__ import annotations

import hmac
import hashlib
import time
import urllib.parse
from typing import Any, Dict, Tuple


class InitDataError(Exception):
    pass


def _parse_qs(init_data: str) -> Dict[str, str]:
    # init_data is query string: key=value&key2=value2
    init_data = init_data.lstrip("?")
    parsed = urllib.parse.parse_qs(init_data, strict_parsing=True, keep_blank_values=True)
    # parse_qs returns values as lists
    return {k: v[0] for k, v in parsed.items()}


def validate_init_data(init_data: str, bot_token: str, max_age_seconds: int = 86400) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Validate Telegram Mini App initData.

    Returns (user_obj, raw_fields).

    Algorithm per Telegram docs: secret_key = HMAC_SHA256(bot_token, "WebAppData"),
    data_check_string is sorted key=value joined by \n excluding hash.
    """

    fields = _parse_qs(init_data)
    if "hash" not in fields:
        raise InitDataError("missing_hash")

    received_hash = fields.pop("hash")

    # Build data-check-string
    data_check_string = "\n".join(f"{k}={fields[k]}" for k in sorted(fields.keys()))

    secret_key = hmac.new(key=b"WebAppData", msg=bot_token.encode("utf-8"), digestmod=hashlib.sha256).digest()
    calculated_hash = hmac.new(key=secret_key, msg=data_check_string.encode("utf-8"), digestmod=hashlib.sha256).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise InitDataError("bad_hash")

    # freshness
    auth_date = int(fields.get("auth_date", "0"))
    if auth_date <= 0:
        raise InitDataError("missing_auth_date")
    if abs(int(time.time()) - auth_date) > max_age_seconds:
        raise InitDataError("stale_auth_date")

    # user is a JSON string
    if "user" not in fields:
        raise InitDataError("missing_user")

    user_obj = urllib.parse.unquote(fields["user"])
    # It's JSON; parse safely
    import json

    try:
        user = json.loads(user_obj)
    except Exception as e:
        raise InitDataError("bad_user_json") from e

    return user, {**fields, "hash": received_hash}
