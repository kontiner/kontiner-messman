<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo/stacked/white/kontiner-messman-stacked-white.svg">
    <img src="docs/images/logo/stacked/color/kontiner-messman-stacked-color.svg" alt="Kontiner Messman logo" width="200">
  </picture>
</p>

# Kontiner Messman

Messman runs on a Linux host as `disk-guard.service`. A systemd timer checks
Kontiner logs every 15 minutes and clears host caches when disk usage reaches
85%. Kontiner volume scans are read-only.

## Install or upgrade from GitHub Releases

On a Linux systemd host with curl, GNU Make, tar, GNU coreutils and Python
3.10+ at /usr/bin/python3, run the following command to **enable automatic
cleanup**. The first run may happen immediately. Review the policies below
first, or append `-s -- --install-only` after `sudo sh` to install without
enabling the timer.

```sh
curl -fsSL --proto '=https' --proto-redir '=https' https://github.com/savana-id/kontiner-messman/releases/latest/download/install.sh | sudo sh
```

For a reproducible install, pin both the installer and the package.

```sh
curl -fsSL --proto '=https' --proto-redir '=https' https://github.com/savana-id/kontiner-messman/releases/download/v0.1.0/install.sh | sudo sh -s -- --version v0.1.0
```

The installer resolves latest to one tag and verifies the package against
that release's SHA256SUMS before extracting it and running Make. Rerun to
upgrade while keeping /etc/disk-guard.conf. After installation, use
`systemctl status disk-guard.timer` and `sudo journalctl -u disk-guard.service`.
For a custom mirror, set MESSMAN_RELEASES_URL to its HTTPS releases root.

## Setup from a checkout

Use a systemd host with GNU Make, GNU coreutils and Python 3.10 or newer at
`/usr/bin/python3`. Docker cleanup also needs a running local Docker daemon
and a CLI that supports `docker builder prune`.

From the repository root, preview the default behavior and inspect volumes.

```sh
sudo make preview
sudo make scan
```

**Setup enables automatic deletion.** The first check is scheduled five
minutes after boot, so it can run immediately on an already running host.
Review the log retention and cache policies below before enabling it.

```sh
sudo make setup
```

Setup runs the tests, installs the executable at `/usr/local/sbin/disk-guard`,
installs the service and timer in `/etc/systemd/system`, and creates
`/etc/disk-guard.conf` if missing. It reloads systemd, enables and starts
the timer, then checks its status. Run the same command to upgrade.
Existing configuration is preserved.

To customize settings before the first run, use `sudo make install`,
edit `/etc/disk-guard.conf`, then run `sudo make setup`.

## Operations

| Command | Effect |
| --- | --- |
| `make` | List available commands |
| `make test` | Run isolated tests |
| `make status` | Show the timer schedule and whether it is enabled |
| `sudo make logs` | Show the last 50 service journal entries |
| `sudo make disable` | Stop future scheduled runs, leaving installed files intact |
| `sudo systemctl start disk-guard.service` | Run a real check immediately using installed settings |

The service exits after each check. The timer schedules the next check
15 minutes after the service finishes. If cleanup fails, inspect
`sudo make logs`. The timer will try again on its next run.

## Configuration

Edit `/etc/disk-guard.conf`. The service reads it at the start of every run.

| Setting | Default | Meaning |
| --- | --- | --- |
| `WATCH_PATH` | `/` | Existing path on the filesystem to monitor |
| `START_PERCENT` | `85` | Start cache cleanup at or above this usage |
| `STOP_PERCENT` | `75` | Stop after a step reaches this usage or lower |
| `KONTINER_LOG_DAYS` | `7` | Retain log segments for this many days since their last write |
| `KONTINER_DATA_DIRS` | `/var/lib/kontiner:/var/lib/kontiner-system-worker` | Colon-separated worker roots for log cleanup and volume scans |
| `VACUUM_JOURNAL` | `no` | Set to `yes` to expire archived persistent journals older than 14 days under disk pressure |

Use thresholds satisfying `0 < STOP_PERCENT < START_PERCENT <= 100`.
Log retention must be at least one day.

`make preview` and `make scan` run the checkout with environment variables
and built-in defaults. They do not read the installed configuration.
To preview all eligible cache steps even on a mostly empty disk, or scan a
custom worker, pass overrides on the command line.

```sh
sudo make preview START_PERCENT=2 STOP_PERCENT=1
sudo make scan KONTINER_DATA_DIRS=/srv/kontiner
```

## What gets cleaned

### Kontiner logs on every check

Messman checks `instances/<id>/logs` under each configured worker root,
regardless of the watched filesystem's usage. It deletes numbered
`console.log.N` files last modified more than seven days ago by default.
It also expires `console.log` when only the logs directory remains after
instance removal. It skips symlinks and leaves active logs to Kontiner,
which defaults to five 1 MiB segments per instance.

Retention applies to whole files. Older lines can remain in recently
updated files, and busy logs can rotate out sooner. This policy leaves
Loki, Docker logs and application files inside volumes alone.

### Host caches under disk pressure

Messman measures rounded-up usage like `df -P`. At the start threshold it
logs a Kontiner volume inventory and makes one pass through these steps,
checking usage after each one.

1. Apply host `systemd-tmpfiles` age rules to `/tmp` and `/var/tmp`.
2. Clear downloaded APT packages with `apt-get clean`.
3. Vacuum archived persistent journals if enabled.
4. Prune Docker build cache with a seven-day filter.
5. Prune dangling Docker images created more than seven days ago.

Each step checks its storage directory against the watched filesystem.
Docker uses `/var/run/docker.sock` and `DockerRootDir`. Custom cache or
containerd storage can live on another filesystem. Messman never requests
removal of containers, tagged images or volumes. Pruning can slow future builds.
If the target remains out of reach, the service logs the remaining usage.

## Reading the Kontiner volume report

`sudo make scan` works at any disk usage level without running cleanup.
It reports estimated sizes from `du`. Shared Btrfs extents can make these
larger than the space that removal would free. Scheduled scans omit sizes.

**Possibly unused** means no local writer lock or instance bundle mount
references the volume. Missing or unreadable instance configurations make
unreferenced volumes unknown. Pending moves, pre-created volumes and
standby storage are excluded from candidates. The scan does not query the
master. Check cluster workloads, including scaled-down workloads, and backups
before considering removal.

## CI and releases

GitHub Actions runs unit tests, a staged installation with simulated
downloads, and systemd unit validation on pull requests and pushes to main.
A passing main build tags the current tip, starting at v0.1.0 and incrementing
the patch number on subsequent commits. A draft release becomes public after
the archive, install.sh and SHA256SUMS are uploaded. Rerun a failed release
from the Actions tab to reuse its tag and complete the draft. A published
release is left unchanged when rerunning the same commit.

Run `make test-install` locally to exercise the installer or
`make package VERSION=v0.1.0` to build release files in dist/.
