# yealink-provisioning

Sets the auto-provisioning server URL on phones through their web API and starts provisioning straight away.

## Requirements

- [uv](https://docs.astral.sh/uv/)

You don't need to install anything else. uv installs the dependencies from `pyproject.toml` the first time you run it.

## Usage

```bash
uv run yealink-provisioning <url> [options]
```

| Option | Default | Description |
|---|---|---|
| `url` | prompted | Provisioning server URL |
| `-d`, `--devices` | `device_list.txt` | File with one IP per line, or comma-separated IPs |
| `-u`, `--username` | `admin` | Web UI username |
| `-p`, `--password` | `admin` | Web UI password |
| `-n`, `--new-password` | none | Set a new password for the user before provisioning. Give `-n` without a value to be prompted |
| `-w`, `--workers` | `10` | Number of devices handled in parallel |

### Examples

```bash
# Use device_list.txt
uv run yealink-provisioning http://prov.example.com/cfg

# Use another list
uv run yealink-provisioning http://prov.example.com/cfg -d site_a.txt

# Use IPs directly
uv run yealink-provisioning http://prov.example.com/cfg -d 10.0.0.5,10.0.0.6

# Use custom credentials
uv run yealink-provisioning http://prov.example.com/cfg -u admin -p secret

# Factory-reset phones: log in with the default password and set a new one (prompted)
uv run yealink-provisioning http://prov.example.com/cfg -n
```

## Connection

The script connects over HTTPS first and falls back to HTTP if HTTPS is refused. Newer firmware turns HTTP off after a factory reset. Phones use self-signed certificates, so the script does not verify them.

## Setting a new password

After a factory reset, newer firmware won't accept any change until the default password has been replaced. Use `-n` / `--new-password` to have the script do this:

1. Log in with `-u` / `-p` (default `admin` / `admin`).
2. Change the password to the new one.
3. Log in again with the new password and provision as usual.

If the phone already has the new password, for example after an earlier run, login with `-p` fails. The script then logs in with the new password and skips the change, so it is safe to run again on the same list.

Run `-n` without a value to be prompted. This keeps the password out of your shell history. Put `-n` after the URL, otherwise the URL is read as the password.

The new password must follow the phone's rules: at least 8 characters, 3 of lowercase / uppercase / digits / special characters, no character more than 3 times in a row, and not the same as the username. The script checks this before contacting any phone.

## Device list

Plain text with one device per line. The script skips empty lines and anything after `#`. You can add a port if a phone uses a non-standard one.

```
# Office
192.168.1.20
192.168.1.21   # reception
192.168.1.22:8080
```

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
| `phone requires a new password (use --new-password)` | Phone still has its default password and refuses changes until it is replaced |
| `password change failed (...)` | The phone rejected the new password. The reason is in brackets |
| `set URL failed (...)` | Login worked, but the phone rejected the new URL. The phone's reason is in brackets |
| `start provisioning failed (...)` | URL was set, but the phone refused to start provisioning |
| `cannot connect` / `timeout` | Device unreachable, or nothing answered within 10 seconds |
| `HTTP <code>` | Device returned an error status |
| `unexpected response` | Device answered but not with the expected API, so it may be a different model or firmware |