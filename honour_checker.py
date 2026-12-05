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
    line = str(line).strip()

    if not line:
        return None

    parts = line.split("|")

    # Direct Player UID format: 1234567890
    if len(parts) == 1:
        uid = parts[0].strip()

        if not uid.isdigit():
            return None

        return {
            "type": "player",
            "uid": uid
        }

    # Guest account format: UID|PASSWORD
    uid = parts[0].strip()
    password = parts[1].strip()

    if not uid.isdigit() or not password:
        return None

    return {
        "type": "guest",
        "uid": uid,
        "password": password
    }


def _get_json(url, params):
    response = requests.get(
        url,
        params=params,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    data = response.json()

    if not isinstance(data, dict):
        raise ValueError("Unexpected API response")

    return data


def _find_account_id(data):
    candidates = [
        data,
        data.get("data"),
        data.get("result")
    ]

    for item in candidates:
        if isinstance(item, dict):
            value = item.get("account_id")

            if value is not None and str(value).isdigit():
                return str(value)

    return None


def _extract_info(data):
    basic = (
        data.get("BasicInformation")
        or data.get("basicInformation")
        or {}
    )

    if not isinstance(basic, dict):
        basic = {}

    return {
        "name": basic.get("Name") or basic.get("name") or "Unknown",
        "uid": basic.get("UID") or basic.get("uid") or "Unknown",
        "level": basic.get("Level") or basic.get("level") or "Unknown",
        "region": basic.get("Region") or basic.get("region") or "Unknown",
        "honor": (
            basic.get("HonorScore")
            or basic.get("honorScore")
            or "Unknown"
        ),
        "ban": (
            data.get("BanStatus")
            or data.get("banStatus")
            or "Unknown"
        ),
    }


def _format_player_result(info):
    return (
        f"Name: {info['name']}\n"
        f"UID: {info['uid']}\n"
        f"Level: {info['level']}\n"
        f"Region: {info['region']}\n"
        f"Honour Score: {info['honor']}\n"
        f"Ban Status: {info['ban']}"
    )


def _api_success(data):
    return str(data.get("status", "")).lower() in (
        "success",
        "ok",
        "true"
    )


def check_one(account):
    """Guest UID + Password check using JWT API."""
    uid = account["uid"]

    try:
        jwt_data = _get_json(
            JWT_API_URL,
            {
                "uid": uid,
                "password": account["password"]
            }
        )

        if not _api_success(jwt_data):
            return {
                "formatted": (
                    f"UID: {uid}\n"
                    "Status: JWT API rejected the login"
                )
            }

        account_id = _find_account_id(jwt_data)

        if not account_id:
            return {
                "formatted": (
                    f"UID: {uid}\n"
                    "Status: account_id missing from JWT API response"
                )
            }

        info_data = _get_json(
            FFINFO_API_URL,
            {"uid": account_id}
        )

        if not _api_success(info_data):
            return {
                "formatted": (
                    f"UID: {uid}\n"
                    "Status: FFInfo API returned an unsuccessful response"
                )
            }

        info = _extract_info(info_data)

        return {
            "formatted": _format_player_result(info)
        }

    except requests.Timeout:
        return {
            "formatted": f"UID: {uid}\nStatus: Request timed out"
        }

    except requests.RequestException:
        return {
            "formatted": f"UID: {uid}\nStatus: API connection error"
        }

    except (ValueError, KeyError):
        return {
            "formatted": f"UID: {uid}\nStatus: Unexpected API response"
        }

    except Exception:
        return {
            "formatted": f"UID: {uid}\nStatus: Check failed"
        }


def check_player_uid(player_uid):
    """Direct Player UID check without password or JWT."""
    player_uid = str(player_uid).strip()

    if not player_uid.isdigit():
        return {
            "formatted": "❌ Invalid Player UID. Use numbers only."
        }

    try:
        info_data = _get_json(
            FFINFO_API_URL,
            {"uid": player_uid}
        )

        if not _api_success(info_data):
            return {
                "formatted": (
                    f"UID: {player_uid}\n"
                    "Status: FFInfo API returned an unsuccessful response"
                )
            }

        info = _extract_info(info_data)

        return {
            "formatted": _format_player_result(info)
        }

    except requests.Timeout:
        return {
            "formatted": (
                f"UID: {player_uid}\n"
                "Status: Request timed out"
            )
        }

    except requests.RequestException:
        return {
            "formatted": (
                f"UID: {player_uid}\n"
                "Status: API connection error"
            )
        }

    except (ValueError, KeyError):
        return {
            "formatted": (
                f"UID: {player_uid}\n"
                "Status: Unexpected API response"
            )
        }

    except Exception:
        return {
            "formatted": f"UID: {player_uid}\nStatus: Check failed"
        }


def check_accounts(accounts):
    results = []

    for account in accounts:
        try:
            if account.get("type") == "player":
                result = check_player_uid(account["uid"])
            else:
                result = check_one(account)

            results.append(result)

        except Exception as e:
            results.append({
                "formatted": (
                    f"UID: {account.get('uid', 'Unknown')}\n"
                    f"Status: Error - {str(e)}"
                )
            })

        time.sleep(REQUEST_DELAY_SECONDS)

    return results
