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
```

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
| `cannot connect` / `timeout` | Device unreachable, or nothing answered within 10 seconds |
| `HTTP <code>` | Device returned an error status |
| `unexpected response` | Device answered but not with the expected API, so it may be a different model or firmware |