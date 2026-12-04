import os
import time
import requests

JWT_API_URL = os.getenv(
    "JWT_API_URL",
    "https://jwt-api-lovat.vercel.app/token"
).strip()
FFINFO_API_URL = os.getenv(
    "FFINFO_API_URL",
    "https://ffinfo-puce.vercel.app/info"
).strip()
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "25"))
REQUEST_DELAY_SECONDS = float(os.getenv("REQUEST_DELAY_SECONDS", "1"))
MAX_ACCOUNTS = 50


def parse_account_line(line):
    """Accept UID|PASSWORD or the extended UID|PASSWORD||IND... format."""
    line = (line or "").strip()
    if not line or line.startswith("#"):
        return None
    parts = line.split("|")
    if len(parts) < 2:
        return None
    uid, password = parts[0].strip(), parts[1].strip()
    if not uid.isdigit() or not password:
        return None
    return {"uid": uid, "password": password}


def _get_json(url, params):
    response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Unexpected API response")
    return data


def _find_account_id(data):
    # Support the API's direct response and a common nested data wrapper.
    candidates = [data, data.get("data"), data.get("result")]
    for item in candidates:
        if isinstance(item, dict):
            value = item.get("account_id")
            if value is not None and str(value).isdigit():
                return str(value)
    return None


def _extract_info(data):
    basic = data.get("BasicInformation") or data.get("basicInformation") or {}
    if not isinstance(basic, dict):
        basic = {}
    return {
        "name": basic.get("Name") or basic.get("name") or "Unknown",
        "uid": basic.get("UID") or basic.get("uid") or "Unknown",
        "level": basic.get("Level") or basic.get("level") or "Unknown",
        "region": basic.get("Region") or basic.get("region") or "Unknown",
        "honor": basic.get("HonorScore") or basic.get("honorScore") or "Unknown",
        "ban": data.get("BanStatus") or data.get("banStatus") or "Unknown",
    }


def check_one(account):
    uid = account["uid"]
    try:
        jwt_data = _get_json(JWT_API_URL, {"uid": uid, "password": account["password"]})
        if str(jwt_data.get("status", "")).lower() not in ("success", "ok", "true"):
            return {"formatted": f"UID: {uid}\nStatus: JWT API rejected the login"}
        account_id = _find_account_id(jwt_data)
        if not account_id:
            return {"formatted": f"UID: {uid}\nStatus: account_id missing from JWT API response"}

        info_data = _get_json(FFINFO_API_URL, {"uid": account_id})
        if str(info_data.get("status", "")).lower() not in ("success", "ok", "true"):
            return {"formatted": f"UID: {uid}\nStatus: FFInfo API returned an unsuccessful response"}

        info = _extract_info(info_data)
        return {
            "formatted": (
                f"Name: {info['name']}\n"
                f"UID: {info['uid']}\n"
                f"Level: {info['level']}\n"
                f"Region: {info['region']}\n"
                f"Honour Score: {info['honor']}\n"
                f"Ban Status: {info['ban']}"
            )
        }
    except requests.Timeout:
        return {"formatted": f"UID: {uid}\nStatus: Request timed out"}
    except requests.RequestException:
        return {"formatted": f"UID: {uid}\nStatus: API connection error"}
    except (ValueError, KeyError):
        return {"formatted": f"UID: {uid}\nStatus: Unexpected API response"}
    except Exception:
        return {"formatted": f"UID: {uid}\nStatus: Check failed"}


def check_accounts(accounts):
    results = []
    for index, account in enumerate(accounts):
        results.append(check_one(account))
        if index < len(accounts) - 1 and REQUEST_DELAY_SECONDS > 0:
            time.sleep(REQUEST_DELAY_SECONDS)
    return results
