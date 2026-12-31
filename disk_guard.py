#!/usr/bin/python3
"""Run host cleanup steps under disk pressure."""
import argparse
import json
from pathlib import Path
import os
import re
import stat
import time
import shutil
import subprocess
import sys


def usage(path):
    fs = os.statvfs(path)
    used = fs.f_blocks - fs.f_bfree
    total = used + fs.f_bavail
    if total <= 0:
        raise ValueError(f"No measurable capacity on {path}")
    percent = (100 * used + total - 1) // total
    print(f"{path}: {percent}% used, {fs.f_bavail * fs.f_frsize / 2**30:.2f} GiB available",
          flush=True)
    return percent


def run(command):
    return subprocess.run(command, check=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, text=True).stdout.strip()


def steps(journal):
    for path in ("/tmp", "/var/tmp"):
        yield path, ["systemd-tmpfiles", "--clean", "--prefix=" + path]
    yield "/var/cache/apt/archives", ["apt-get", "clean"]
    if journal:
        yield "/var/log/journal", ["journalctl", "--directory=/var/log/journal",
                                   "--vacuum-time=14d"]
    socket = "/var/run/docker.sock"
    if os.path.exists(socket) and shutil.which("docker"):
        docker = ["docker", "--host=unix://" + socket]
        root = run(docker + ["info", "--format", "{{.DockerRootDir}}"])
        if not os.path.isabs(root) or not os.path.isdir(root):
            raise ValueError(f"Cannot locate Docker storage: {root!r}")
        for kind in ("builder", "image"):
            yield root, docker + [kind, "prune", "--force", "--filter", "until=168h"]


def read_record(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or unsafe record {path}")
    record = json.loads(path.read_bytes())
    if not isinstance(record, dict):
        raise ValueError(f"Invalid record {path}")
    return record


def scan_worker(root, measure=False):
    volumes = root / "volumes"
    sources = set()
    complete = True
    try:
        for instance in (root / "instances").iterdir():
            if not instance.is_dir():
                continue
            try:
                config = read_record(instance / "bundle/config.json")
                for mount in config["mounts"]:
                    source = mount.get("source")
                    if source and os.path.isabs(source):
                        sources.add(Path(source).resolve())
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
                print(f"Kontiner {instance}: incomplete mount information")
                complete = False
    except OSError:
        complete = False

    print(f"Kontiner {root} (report only)")
    for entry in sorted(volumes.iterdir()):
        if entry.name.startswith(".") or not entry.is_dir():
            continue
        data = entry / "data"
        size = ""
        try:
            if entry.is_symlink() or data.is_symlink() or not data.is_dir():
                raise ValueError("invalid storage")
            meta = read_record(entry / "volume.json")
            if meta.get("name") != entry.name:
                raise ValueError("invalid name")
            if meta.get("pendingMove"):
                state = "pending move"
            elif "writer.lock" in os.listdir(entry):
                state = "writer reserved"
            elif data.resolve() in sources:
                state = "instance mount"
            elif meta.get("unprepared"):
                state = "pre-created"
            elif not complete:
                state = "unknown (incomplete instance scan)"
            else:
                state = "possibly unused (no local reference)"
            if measure:
                try:
                    size = " " + run(["du", "-shx", "--", str(data)]).split()[0]
                except (OSError, subprocess.CalledProcessError, IndexError):
                    size = " size unknown"
        except (ValueError, OSError, RuntimeError):
            state = "unknown (invalid volume metadata or storage)"
        print(f"  {entry.name!r}: {state}{size}")
    if (volumes / ".standby").is_dir():
        print("  Standby storage present (excluded)")


def worker_roots():
    defaults = "/var/lib/kontiner:/var/lib/kontiner-system-worker"
    return [Path(p) for p in os.environ.get("KONTINER_DATA_DIRS", defaults).split(":") if p]


def expire_instance_logs(instance, cutoff, apply):
    logs = instance / "logs"
    if logs.is_symlink() or not logs.is_dir():
        return
    # Kontiner Forget leaves only logs after removing instance.json and rootfs.
    forgotten = set(os.listdir(instance)) == {"logs"}
    for file in logs.iterdir():
        if not (re.fullmatch(r"console\.log\.[1-9][0-9]*", file.name)
                or (forgotten and file.name == "console.log")):
            continue
        try:
            info = file.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_mtime >= cutoff:
                continue
            if not apply:
                print("Would remove expired log:", file)
                continue
            # Rotation can replace a numbered segment during the scan.
            if file.lstat() != info:
                continue
            file.unlink()
            print("Removed expired log:", file)
        except FileNotFoundError:
            continue


def expire_logs(apply):
    days = int(os.environ.get("KONTINER_LOG_DAYS", "7"))
    if days < 1:
        raise ValueError("KONTINER_LOG_DAYS must be positive")
    cutoff = time.time() - days * 86400
    failed = False
    for root in worker_roots():
        instances = root / "instances"
        if instances.is_symlink():
            continue
        try:
            entries = list(instances.iterdir())
        except FileNotFoundError:
            continue
        except OSError as error:
            print(error, file=sys.stderr)
            failed = True
            continue
        for instance in entries:
            if (not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,158}[a-z0-9])?", instance.name)
                    or instance.is_symlink() or not instance.is_dir()):
                continue
            try:
                expire_instance_logs(instance, cutoff, apply)
            except FileNotFoundError:
                continue
            except OSError as error:
                print(error, file=sys.stderr)
                failed = True
    return failed


def scan_kontiner(measure=False):
    found = False
    for root in worker_roots():
        try:
            (root / "volumes").stat()
            found = True
            scan_worker(root, measure)
        except FileNotFoundError:
            continue
        except OSError as error:
            print(f"Kontiner scan incomplete: {error}", file=sys.stderr)
    if measure and not found:
        print("No Kontiner worker volumes directory found")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--scan-kontiner", action="store_true",
                      help="report worker volume references and disk sizes only")
    args = parser.parse_args()
    if args.scan_kontiner:
        scan_kontiner(measure=True)
        return 0
    path = os.environ.get("WATCH_PATH", "/")
    high = int(os.environ.get("START_PERCENT", "85"))
    low = int(os.environ.get("STOP_PERCENT", "75"))
    journal = os.environ.get("VACUUM_JOURNAL", "no")
    if not 0 < low < high <= 100 or journal not in ("yes", "no"):
        raise ValueError("Require 0 < STOP_PERCENT < START_PERCENT <= 100 and VACUUM_JOURNAL=yes/no")
    device = os.stat(path).st_dev
    failed = expire_logs(args.apply)
    if usage(path) < high:
        print(f"Below {high}% trigger, skipping cache cleanup")
        return int(failed)

    scan_kontiner()
    for location, command in steps(journal == "yes"):
        if not os.path.isdir(location) or os.stat(location).st_dev != device:
            continue
        if not shutil.which(command[0]):
            print(f"Skipping unavailable {command[0]}")
            continue
        if not args.apply:
            print("Would run:", *command)
            continue
        print("Running:", *command, flush=True)
        try:
            output = run(command)
            if output:
                print(output)
        except (OSError, subprocess.CalledProcessError) as error:
            print(error, file=sys.stderr)
            failed = True
        if usage(path) <= low:
            print("Reached cleanup target")
            return int(failed)
    if not args.apply:
        print("Dry run complete")
        return 0
    print(f"Cleanup exhausted, still above {low}% target")
    return int(failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
