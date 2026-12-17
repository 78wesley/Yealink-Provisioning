# yealink-provisioning

Sets the auto-provisioning server URL on phones through their web API and starts provisioning straight away.

## Requirements

- [uv](https://docs.astral.sh/uv/)

You don't need to install anything else. uv installs the dependencies from `pyproject.toml` the first time you run it.

## Usage

All settings live in a TOML config file, one per site or customer:

```bash
cp configs/example.toml configs/site_a.toml   # then edit it
uv run yealink-provisioning configs/site_a.toml
```

## Config file

```toml
url = "https://prov.example.com/cfg"

devices = [
    "192.168.1.20",
    "192.168.1.21",
    "192.168.1.22:8080",
]

username = "admin"
password = "admin"

# Optional: set this password first (needed after a factory reset)
new_password = "Change-Me-123"

workers = 10
```

| Setting | Default | Description |
|---|---|---|
| `url` | prompted | Provisioning server URL |
| `devices` | required | Phone IPs. Add a port if a phone uses a non-standard one |
| `username` | `admin` | Web UI username |
| `password` | `admin` | Current web UI password |
| `new_password` | none | Set this password before provisioning, see [Setting a new password](#setting-a-new-password) |
| `workers` | `10` | Number of phones handled at the same time |

A misspelled setting name is reported as an error, so it doesn't get silently ignored.

Git ignores everything in `configs/` except `example.toml`, because these files contain passwords. Keep them out of shared drives and chats as well.

## Command-line options

Options override the config file for one run:

| Option | Overrides |
|---|---|
| `--url` | `url` |
| `-d`, `--devices` | `devices`, as comma-separated IPs |
| `-u`, `--username` | `username` |
| `-p`, `--password` | `password` |
| `-n`, `--new-password` | `new_password`. Give `-n` without a value to be prompted |
| `-w`, `--workers` | `workers` |
| `--reboot` | Reboot the phones instead of provisioning, see [Rebooting](#rebooting) |
| `-y`, `--yes` | Skip the confirmation question of `--reboot` |

```bash
# Only these two phones, with the site's other settings
uv run yealink-provisioning configs/site_a.toml -d 10.0.0.5,10.0.0.6

# Prompt for the new password instead of storing it in the file
uv run yealink-provisioning configs/site_a.toml -n
```

## Connection

The script connects over HTTPS first and falls back to HTTP if HTTPS is refused. Newer firmware turns HTTP off after a factory reset. Phones use self-signed certificates, so the script does not verify them.

## Setting a new password

After a factory reset, newer firmware won't accept any change until the default password has been replaced. Set `new_password` in the config (or use `-n`) to have the script do this:

1. Log in with `username` / `password` (default `admin` / `admin`).
2. Change the password to the new one.
3. Log in again with the new password and provision as usual.

If the phone already has the new password, for example after an earlier run, login with `password` fails. The script then logs in with the new password and skips the change, so it is safe to run again on the same list.

To keep the new password out of the config file, leave `new_password` out and run with `-n` without a value; you'll be prompted. Put `-n` after the config file name, otherwise the file name is read as the password.

The new password must follow the phone's rules: at least 8 characters, 3 of lowercase / uppercase / digits / special characters, no character more than 3 times in a row, and not the same as the username. The script checks this before contacting any phone.

## Rebooting

```bash
uv run yealink-provisioning configs/site_a.toml --reboot
```

Reboots every phone in the config instead of provisioning. The script asks for confirmation first; add `-y` to skip that, for example in a scheduled job. It logs in the same way as provisioning, so `new_password` also works here.

It works like the web UI's Reboot button: a phone that is in a call is skipped (`in a call, not rebooted`). Use `-d` to reboot only some phones.

## Output

```
Provisioning 3 device(s) with http://prov.example.com/cfg

OK   192.168.1.20          provisioned
FAIL 192.168.1.21          wrong credentials
FAIL 192.168.1.22:8080     timeout

Done: 1 ok, 2 failed
```

The script exits with code `0` if every device succeeded and `1` if any failed.

| Message | Meaning |
|---|---|
| `provisioned` | URL set and provisioning started |
| `wrong credentials` | Login rejected |
| `locked for X minutes` | Too many failed logins, so the web UI is locked |
| `password changed, provisioned` | New password set, URL set and provisioning started |
| `phone requires a new password (set new_password)` | Phone still has its default password and refuses changes until it is replaced |
| `password change failed (...)` | The phone rejected the new password. The reason is in brackets |
| `set URL failed (...)` | Login worked, but the phone rejected the new URL. The phone's reason is in brackets |
| `start provisioning failed (...)` | URL was set, but the phone refused to start provisioning |
| `rebooting` | Reboot started |
| `in a call, not rebooted` | Phone was in a call, so it was skipped |
| `cannot connect` / `timeout` | Device unreachable, or nothing answered within 10 seconds |
| `HTTP <code>` | Device returned an error status |
| `unexpected response` | Device answered but not with the expected API, so it may be a different model or firmware |