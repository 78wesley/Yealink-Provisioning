"""Set the auto-provisioning server URL on phones and trigger provisioning.

Examples:
    yealink-provisioning http://prov.example.com/cfg
    yealink-provisioning http://prov.example.com/cfg -d site_a.txt
    yealink-provisioning http://prov.example.com/cfg -d 10.0.0.5,10.0.0.6
    yealink-provisioning http://prov.example.com/cfg -u admin -p secret -w 20
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

TIMEOUT = 10  # seconds per HTTP request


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


def provision(device: str, url: str, username: str, password: str) -> tuple[bool, str]:
    base = f"http://{device}/api"
    try:
        with requests.Session() as s:
            r = s.post(
                f"{base}/auth/login?p=Login",
                data={"username": username, "pwd": password},
                timeout=TIMEOUT,
            )
            r.raise_for_status()
            result = r.json()

            if result.get("ret") != "ok":
                error = result.get("error", {})
                if error.get("webStatus") == "lock":
                    return False, f"locked for {error.get('lockTime', '?')} minutes"
                if error.get("msg") == "error_username_or_password_is_wrong":
                    return False, "wrong credentials"
                return False, f"login failed ({error.get('msg', 'unknown error')})"

            payload = json.dumps({"formData": {"AutoProvisionServerURL": url}})
            s.post(
                f"{base}/inner/writeconfig?p=SettingAutop",
                data=payload,
                headers={"Content-Type": "text/plain"},
                timeout=TIMEOUT,
            ).raise_for_status()

            s.post(f"{base}/autop/now?p=SettingAutop", data="", timeout=TIMEOUT).raise_for_status()

            return True, "provisioned"

    except requests.Timeout:
        return False, "timeout"
    except requests.ConnectionError:
        return False, "cannot connect"
    except requests.HTTPError as e:
        return False, f"HTTP {e.response.status_code}"
    except ValueError:
        return False, "unexpected response (not JSON)"


def main() -> int:
    parser = argparse.ArgumentParser(description="Push auto-provisioning URL to phones.")
    parser.add_argument("url", nargs="?", help="provisioning server URL (prompted if omitted)")
    parser.add_argument("-d", "--devices", default="device_list.txt",
                        help="file with one IP per line, or comma-separated IPs (default: device_list.txt)")
    parser.add_argument("-u", "--username", default="admin")
    parser.add_argument("-p", "--password", default="admin")
    parser.add_argument("-w", "--workers", type=int, default=10, help="parallel devices (default: 10)")
    args = parser.parse_args()

    url = args.url or input("Provisioning URL: ").strip()
    if not url:
        parser.error("no URL given")

    devices = load_devices(args.devices)
    if not devices:
        parser.error(f"no devices found in '{args.devices}'")

    print(f"Provisioning {len(devices)} device(s) with {url}\n")

    failed = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = pool.map(lambda d: provision(d, url, args.username, args.password), devices)
        for device, (ok, msg) in zip(devices, results):
            print(f"{'OK  ' if ok else 'FAIL'} {device:<21} {msg}")
            failed += not ok

    print(f"\nDone: {len(devices) - failed} ok, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
