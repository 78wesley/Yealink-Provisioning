"""Set the auto-provisioning server URL on phones and trigger provisioning.

Examples:
    yealink-provisioning http://prov.example.com/cfg
    yealink-provisioning http://prov.example.com/cfg -d site_a.txt
    yealink-provisioning http://prov.example.com/cfg -d 10.0.0.5,10.0.0.6
    yealink-provisioning http://prov.example.com/cfg -u admin -p secret -w 20
    yealink-provisioning http://prov.example.com/cfg -n          # prompt for a new admin password
"""
import argparse
import getpass
import json
import re
import secrets
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
import urllib3

TIMEOUT = 10  # seconds per HTTP request

# Phones use self-signed certificates, so HTTPS is used without verification.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PASSWORD_ERRORS = {
    "error_incorrect_old_password": "old password is incorrect",
    "error_save_password_failed": "phone could not save the password",
    "error_permission_denied": "no permission to change the password",
}


class PhoneError(Exception):
    """The phone refused a request; the message is shown in the result line."""


def load_devices(source: str) -> list[str]:
    """Read devices from a file (one per line, # comments allowed) or a comma-separated string."""
    path = Path(source)
    lines = path.read_text().splitlines() if path.is_file() else source.split(",")
    devices = []
    for line in lines:
        line = line.split("#", 1)[0].strip()
        if line:
            devices.append(line)
    return devices


def provision(device: str, url: str, username: str, password: str,
              new_password: str | None = None) -> tuple[bool, str]:
    """Try HTTPS first (newer firmware disables HTTP after a reset), then fall back to HTTP."""
    ok, msg = _provision(f"https://{device}/api", url, username, password, new_password)
    if msg == "cannot connect":
        ok, msg = _provision(f"http://{device}/api", url, username, password, new_password)
    return ok, msg


def _provision(base: str, url: str, username: str, password: str,
               new_password: str | None) -> tuple[bool, str]:
    try:
        with requests.Session() as s:
            s.verify = False

            # Log in. If the password was already changed on an earlier run, the
            # new password works and the change is skipped.
            current = password
            if error := _login(s, base, username, password):
                if error == "wrong credentials" and new_password and new_password != password \
                        and not _login(s, base, username, new_password):
                    current = new_password
                else:
                    return False, error

            common = _session_info(s, base)
            force_change = bool((common.get("defPasswordInfo") or {}).get("bForceChangePwd"))

            changed = False
            if new_password and current != new_password:
                _change_password(s, base, username, current, new_password, common)
                # The phone ends the session after a password change.
                if error := _login(s, base, username, new_password):
                    return False, f"password changed, but login with it failed ({error})"
                _session_info(s, base)
                changed = True
            elif force_change:
                return False, "phone requires a new password (use --new-password)"

            payload = json.dumps({"formData": {"AutoProvisionServerURL": url}})
            _result(s.post(f"{base}/inner/writeconfig?p=SettingAutop", data=payload,
                           headers={"Content-Type": "text/plain"}, timeout=TIMEOUT), "set URL")
            _result(s.post(f"{base}/autop/now?p=SettingAutop", data="", timeout=TIMEOUT),
                    "start provisioning")

            return True, "password changed, provisioned" if changed else "provisioned"

    except PhoneError as e:
        return False, str(e)
    except requests.Timeout:
        return False, "timeout"
    except requests.ConnectionError:
        return False, "cannot connect"
    except requests.HTTPError as e:
        return False, f"HTTP {e.response.status_code}"
    except ValueError:
        return False, "unexpected response (not JSON)"


def _login(s: requests.Session, base: str, username: str, password: str) -> str | None:
    """Log in; return an error description, or None on success."""
    s.headers.pop("X-CSRFToken", None)
    r = s.post(f"{base}/auth/login?p=Login", data={"username": username, "pwd": password},
               timeout=TIMEOUT)
    r.raise_for_status()
    result = r.json()
    if result.get("ret") == "ok":
        return None
    error = result.get("error") or {}
    if error.get("webStatus") == "lock":
        return f"locked for {error.get('lockTime', '?')} minutes"
    if error.get("msg") == "error_username_or_password_is_wrong":
        return "wrong credentials"
    return f"login failed ({error.get('msg', 'unknown error')})"


def _session_info(s: requests.Session, base: str) -> dict:
    """Read the web UI's session info and attach its CSRF token to the session.

    Every change request from the web UI carries an X-CSRFToken header; without it
    newer firmware ignores the request.
    """
    data = _info(s, base, ["wui"])
    common = data.get("wui", {}).get("common", {})
    token = common.get("token") or s.cookies.get("csrftoken")
    if token:
        s.headers["X-CSRFToken"] = token
    return common


def _info(s: requests.Session, base: str, idlist: list[str]) -> dict:
    r = s.post(f"{base}/common/info?p=Status", json={"idlist": idlist}, timeout=TIMEOUT)
    data = _result(r, "read phone info")
    return _unflatten(data) if isinstance(data, dict) else {}


def _unflatten(flat: dict) -> dict:
    """Turn {"wui.common.token": x} into {"wui": {"common": {"token": x}}}, as the web UI does."""
    tree: dict = {}
    for key, value in flat.items():
        node = tree
        *parents, last = key.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[last] = value
    return tree


def _change_password(s: requests.Session, base: str, username: str, old: str, new: str,
                     common: dict) -> None:
    rsa_n, rsa_e = common.get("rsaN"), common.get("rsaE")
    if not (rsa_n and rsa_e):
        data = _info(s, base, ["wui.common.rsaN", "wui.common.rsaE"])
        keys = data.get("wui", {}).get("common", {})
        rsa_n, rsa_e = keys.get("rsaN") or data.get("rsaN"), keys.get("rsaE") or data.get("rsaE")
    if not (rsa_n and rsa_e):
        raise PhoneError("password change failed (phone sent no encryption key)")

    users = _result(s.get(f"{base}/auth/user?p=SecurityUser", timeout=TIMEOUT), "read users") or []
    user_id = next((u["id"] for u in users
                    if isinstance(u, dict) and username in (u.get("id"), u.get("name"))), None)
    if user_id is None:
        raise PhoneError(f"password change failed (user '{username}' not found on phone)")

    body = {
        "id": user_id,
        "newPwd": _rsa_encrypt(new, rsa_n, rsa_e),
        "oldPwd": _rsa_encrypt(old, rsa_n, rsa_e),
    }
    r = s.post(f"{base}/auth/user?p=SecurityUser", json=body, timeout=TIMEOUT)
    r.raise_for_status()
    result = r.json()
    if result.get("ret") == "ok":
        return
    error = result.get("error") or {}
    msg, code = error.get("msg", ""), str(error.get("code", ""))
    if msg == "error_invalid_password":
        if "default" in code:
            reason = "new password cannot be the default password"
        elif "historical" in code:
            reason = "new password was used before"
        else:
            reason = "new password is too weak"
    else:
        reason = PASSWORD_ERRORS.get(msg, msg or json.dumps(result)[:200])
    raise PhoneError(f"password change failed ({reason})")


def _rsa_encrypt(text: str, n_hex: str, e_hex: str) -> str:
    """RSA PKCS#1 v1.5 encryption in the format the web UI sends ("__WUI_ENC__:<hex>")."""
    n, e = int(n_hex, 16), int(e_hex, 16)
    k = (n.bit_length() + 7) // 8
    message = text.encode("utf-8")
    if len(message) > k - 11:
        raise PhoneError("password too long")
    padding = bytearray()
    while len(padding) < k - 3 - len(message):
        byte = secrets.token_bytes(1)
        if byte != b"\x00":
            padding += byte
    block = b"\x00\x02" + bytes(padding) + b"\x00" + message
    cipher = format(pow(int.from_bytes(block, "big"), e, n), "x")
    return "__WUI_ENC__:" + ("0" + cipher if len(cipher) % 2 else cipher)


def _result(r: requests.Response, what: str):
    """Return the response's data, or raise PhoneError if the phone rejected the request.

    The phone can answer HTTP 200 with {"ret": "failed", ...} in the body, so the
    status code alone is not enough.
    """
    r.raise_for_status()
    try:
        result = r.json()
    except ValueError:
        raise PhoneError(f"{what} failed (not JSON: {r.text[:200]!r})")
    if result.get("ret") in ("ok", "true", True):
        return result.get("data")
    error = result.get("error")
    detail = error["msg"] if isinstance(error, dict) and error.get("msg") else json.dumps(result)[:200]
    raise PhoneError(f"{what} failed ({detail})")


def password_problem(password: str, username: str) -> str | None:
    """Check the phone's complex-password rules; return what is wrong, or None."""
    if len(password) < 8:
        return "must be at least 8 characters"
    classes = [r"[a-z]", r"[A-Z]", r"\d", r"[^a-zA-Z\d]"]
    if sum(bool(re.search(c, password)) for c in classes) < 3:
        return "must contain 3 of: lowercase, uppercase, digits, special characters"
    if re.search(r"(.)\1{3}", password):
        return "may not repeat a character more than 3 times in a row"
    if password in (username, username[::-1]):
        return "may not be the same as the username"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Push auto-provisioning URL to phones.")
    parser.add_argument("url", nargs="?", help="provisioning server URL (prompted if omitted)")
    parser.add_argument("-d", "--devices", default="device_list.txt",
                        help="file with one IP per line, or comma-separated IPs (default: device_list.txt)")
    parser.add_argument("-u", "--username", default="admin")
    parser.add_argument("-p", "--password", default="admin")
    parser.add_argument("-n", "--new-password", nargs="?", const="",
                        help="set this new password for the user first; "
                             "give -n without a value to be prompted (keeps it out of shell history)")
    parser.add_argument("-w", "--workers", type=int, default=10, help="parallel devices (default: 10)")
    args = parser.parse_args()

    url = args.url or input("Provisioning URL: ").strip()
    if not url:
        parser.error("no URL given")

    new_password = args.new_password
    if new_password == "":
        new_password = getpass.getpass("New password: ")
        if new_password != getpass.getpass("Confirm new password: "):
            parser.error("passwords do not match")
    if new_password is not None:
        if problem := password_problem(new_password, args.username):
            parser.error(f"new password {problem}")

    devices = load_devices(args.devices)
    if not devices:
        parser.error(f"no devices found in '{args.devices}'")

    print(f"Provisioning {len(devices)} device(s) with {url}\n")

    failed = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = pool.map(
            lambda d: provision(d, url, args.username, args.password, new_password), devices)
        for device, (ok, msg) in zip(devices, results):
            print(f"{'OK  ' if ok else 'FAIL'} {device:<21} {msg}")
            failed += not ok

    print(f"\nDone: {len(devices) - failed} ok, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
