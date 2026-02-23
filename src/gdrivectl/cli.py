#!/usr/bin/env python3
import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


APP_NAME = "gdrivectl"
CONFIG_DIR = Path.home() / ".config" / APP_NAME
CONFIG_FILE = CONFIG_DIR / "mounts.json"
SYSTEMD_USER_DIR = Path.home() / ".config" / "systemd" / "user"


class CliError(Exception):
    pass


@dataclass
class MountEntry:
    name: str
    remote: str
    mount_point: str
    allow_other: bool = False
    vfs_cache_mode: str = "writes"
    extra_args: Optional[List[str]] = None
    read_only: bool = False

    @classmethod
    def from_dict(cls, name: str, data: Dict[str, Any]) -> "MountEntry":
        return cls(
            name=name,
            remote=data["remote"],
            mount_point=data["mount_point"],
            allow_other=bool(data.get("allow_other", False)),
            vfs_cache_mode=str(data.get("vfs_cache_mode", "writes")),
            extra_args=list(data.get("extra_args", [])),
            read_only=bool(data.get("read_only", False)),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "remote": self.remote,
            "mount_point": self.mount_point,
            "allow_other": self.allow_other,
            "vfs_cache_mode": self.vfs_cache_mode,
            "extra_args": self.extra_args or [],
            "read_only": self.read_only,
        }

    @property
    def mount_path(self) -> Path:
        return Path(self.mount_point).expanduser().resolve()


def ensure_dirs() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> Dict[str, Any]:
    ensure_dirs()
    if not CONFIG_FILE.exists():
        return {"version": 1, "mounts": {}}
    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise CliError(f"Invalid config file: {CONFIG_FILE} ({exc})") from exc
    if "mounts" not in data or not isinstance(data["mounts"], dict):
        raise CliError(f"Config file malformed: missing 'mounts' object in {CONFIG_FILE}")
    return data


def save_config(config: Dict[str, Any]) -> None:
    ensure_dirs()
    tmp_file = CONFIG_FILE.with_suffix(".json.tmp")
    with tmp_file.open("w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, sort_keys=True)
        f.write("\n")
    tmp_file.replace(CONFIG_FILE)


def get_entry(name: str) -> MountEntry:
    cfg = load_config()
    data = cfg["mounts"].get(name)
    if not data:
        raise CliError(f"Unknown mount '{name}'. Use '{APP_NAME} list'.")
    return MountEntry.from_dict(name, data)


def set_entry(entry: MountEntry) -> None:
    cfg = load_config()
    cfg["mounts"][entry.name] = entry.to_dict()
    save_config(cfg)


def remove_entry(name: str) -> None:
    cfg = load_config()
    if name not in cfg["mounts"]:
        raise CliError(f"Unknown mount '{name}'.")
    del cfg["mounts"][name]
    save_config(cfg)


def run(cmd: List[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    kwargs = {"text": True}
    if capture:
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE
    proc = subprocess.run(cmd, **kwargs)
    if check and proc.returncode != 0:
        stderr = (proc.stderr or "").strip() if capture else ""
        suffix = f": {stderr}" if stderr else ""
        raise CliError(f"Command failed ({proc.returncode}): {' '.join(cmd)}{suffix}")
    return proc


def require_binary(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise CliError(f"Missing dependency: '{name}' is not installed or not in PATH.")
    return path


def is_mounted(path: Path) -> bool:
    path_str = str(path)
    try:
        with open("/proc/mounts", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2 and parts[1] == path_str:
                    return True
    except FileNotFoundError:
        pass
    return path.is_mount()


def systemd_unit_name(name: str) -> str:
    return f"{APP_NAME}-{name}.service"


def systemd_unit_path(name: str) -> Path:
    return SYSTEMD_USER_DIR / systemd_unit_name(name)


def build_rclone_mount_cmd(entry: MountEntry, foreground: bool) -> List[str]:
    require_binary("rclone")
    cmd = [
        "rclone",
        "mount",
        entry.remote,
        str(entry.mount_path),
        "--vfs-cache-mode",
        entry.vfs_cache_mode,
    ]
    if entry.allow_other:
        cmd.append("--allow-other")
    if entry.read_only:
        cmd.append("--read-only")
    if entry.extra_args:
        cmd.extend(entry.extra_args)
    if not foreground:
        cmd.append("--daemon")
    return cmd


def rclone_remote_exists(remote_name: str) -> bool:
    require_binary("rclone")
    proc = run(["rclone", "listremotes"], check=False, capture=True)
    if proc.returncode != 0:
        raise CliError("Unable to list rclone remotes. Run 'gdrivectl doctor' and verify rclone is configured.")
    remotes = {line.rstrip(":") for line in (proc.stdout or "").splitlines() if line.strip()}
    return remote_name in remotes


def rclone_create_google_drive_remote(remote_name: str, scope: str, force_link: bool) -> None:
    require_binary("rclone")
    if ":" in remote_name:
        raise CliError("rclone remote name must not contain ':'.")
    cmd = ["rclone", "config", "create", remote_name, "drive", f"scope={scope}"]
    if force_link:
        # Force headless OAuth so rclone prints a login URL in the terminal.
        cmd.append("config_is_local=false")
    print("Rclone va afficher un lien OAuth Google Drive dans ce terminal.")
    print("Ouvre le lien, connecte-toi, autorise l'acces, puis suis les instructions rclone.")
    run(cmd, check=True, capture=False)


def rclone_reconnect_remote(remote_name: str) -> None:
    require_binary("rclone")
    print("Finalisation OAuth Google Drive (rclone config reconnect)...")
    print("Si un lien est affiche, ouvre-le, connecte-toi, puis colle le code/token demande par rclone.")
    run(["rclone", "config", "reconnect", f"{remote_name}:"], check=True, capture=False)


def add_mount_entry(
    *,
    name: str,
    remote: str,
    mount_point: str,
    allow_other: bool,
    read_only: bool,
    vfs_cache_mode: str,
    extra_args: Optional[List[str]],
    replace: bool = False,
) -> MountEntry:
    cfg = load_config()
    if name in cfg["mounts"] and not replace:
        raise CliError(f"Mount '{name}' already exists.")
    if ":" not in remote:
        raise CliError("Remote must look like an rclone remote, e.g. 'gdrive_work:' or 'gdrive_work:Folder'.")
    entry = MountEntry(
        name=name,
        remote=remote,
        mount_point=str(Path(mount_point).expanduser()),
        allow_other=allow_other,
        vfs_cache_mode=vfs_cache_mode,
        extra_args=extra_args or [],
        read_only=read_only,
    )
    set_entry(entry)
    return entry


def cmd_add(args: argparse.Namespace) -> None:
    entry = add_mount_entry(
        name=args.name,
        remote=args.remote,
        mount_point=args.mount_point,
        allow_other=args.allow_other,
        read_only=args.read_only,
        vfs_cache_mode=args.vfs_cache_mode,
        extra_args=args.extra_arg,
    )
    print(f"Added mount '{entry.name}' -> {entry.remote} on {entry.mount_path}")


def cmd_list(args: argparse.Namespace) -> None:
    cfg = load_config()
    mounts = cfg["mounts"]
    if not mounts:
        print("No mounts configured.")
        return
    for name in sorted(mounts):
        entry = MountEntry.from_dict(name, mounts[name])
        mounted = "mounted" if is_mounted(entry.mount_path) else "not-mounted"
        print(f"{name}\t{entry.remote}\t{entry.mount_path}\t{mounted}")


def cmd_mount(args: argparse.Namespace) -> None:
    entry = get_entry(args.name)
    entry.mount_path.mkdir(parents=True, exist_ok=True)
    if is_mounted(entry.mount_path):
        print(f"Already mounted: {entry.mount_path}")
        return
    cmd = build_rclone_mount_cmd(entry, foreground=args.foreground)
    print("Running:", " ".join(cmd))
    run(cmd, check=True, capture=not args.foreground)
    if not args.foreground:
        print(f"Mounted '{entry.name}' on {entry.mount_path}")


def cmd_umount(args: argparse.Namespace) -> None:
    entry = get_entry(args.name)
    path = entry.mount_path
    if not path.exists():
        raise CliError(f"Mount point does not exist: {path}")
    if not is_mounted(path):
        print(f"Not mounted: {path}")
        return
    candidates = [
        ["fusermount3", "-u", str(path)],
        ["fusermount", "-u", str(path)],
        ["umount", str(path)],
    ]
    last_error = None
    for cmd in candidates:
        if shutil.which(cmd[0]) is None:
            continue
        proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if proc.returncode == 0:
            print(f"Unmounted '{entry.name}' from {path}")
            return
        last_error = proc.stderr.strip() or proc.stdout.strip()
    raise CliError(f"Failed to unmount {path}. {last_error or 'No unmount utility available.'}")


def _systemctl_user(*args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    require_binary("systemctl")
    return run(["systemctl", "--user", *args], check=check, capture=capture)


def cmd_status(args: argparse.Namespace) -> None:
    names: List[str]
    if args.name:
        names = [args.name]
    else:
        cfg = load_config()
        names = sorted(cfg["mounts"].keys())
    if not names:
        print("No mounts configured.")
        return
    for name in names:
        entry = get_entry(name)
        mounted = is_mounted(entry.mount_path)
        unit = systemd_unit_name(name)
        service_state = "n/a"
        service_enabled = "n/a"
        if shutil.which("systemctl"):
            active = _systemctl_user("is-active", unit, check=False, capture=True)
            enabled = _systemctl_user("is-enabled", unit, check=False, capture=True)
            service_state = (active.stdout or "").strip() or f"exit:{active.returncode}"
            service_enabled = (enabled.stdout or "").strip() or "disabled"
        print(
            f"{name}: mounted={'yes' if mounted else 'no'} "
            f"remote={entry.remote} path={entry.mount_path} "
            f"service_active={service_state} service_enabled={service_enabled}"
        )


def render_systemd_unit(entry: MountEntry) -> str:
    python_bin = Path(sys.executable).resolve()
    exec_start = f"{python_bin} -m gdrivectl mount {entry.name} --foreground"
    exec_stop = f"{python_bin} -m gdrivectl umount {entry.name}"
    return f"""[Unit]
Description=Google Drive mount ({entry.name}) via rclone
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart={exec_start}
ExecStop={exec_stop}
Restart=on-failure
RestartSec=5
KillMode=none

[Install]
WantedBy=default.target
"""


def cmd_service_install(args: argparse.Namespace) -> None:
    entry = get_entry(args.name)
    SYSTEMD_USER_DIR.mkdir(parents=True, exist_ok=True)
    unit_path = systemd_unit_path(entry.name)
    unit_path.write_text(render_systemd_unit(entry), encoding="utf-8")
    _systemctl_user("daemon-reload")
    print(f"Installed user service: {unit_path}")
    if args.enable:
        _systemctl_user("enable", systemd_unit_name(entry.name))
        print(f"Enabled {systemd_unit_name(entry.name)}")
    if args.start:
        _systemctl_user("start", systemd_unit_name(entry.name))
        print(f"Started {systemd_unit_name(entry.name)}")


def cmd_service_uninstall(args: argparse.Namespace) -> None:
    unit = systemd_unit_name(args.name)
    unit_path = systemd_unit_path(args.name)
    if shutil.which("systemctl"):
        if args.stop:
            _systemctl_user("stop", unit, check=False)
        _systemctl_user("disable", unit, check=False)
    if unit_path.exists():
        unit_path.unlink()
        print(f"Removed {unit_path}")
    else:
        print(f"Service file not found: {unit_path}")
    if shutil.which("systemctl"):
        _systemctl_user("daemon-reload", check=False)


def cmd_service_action(args: argparse.Namespace) -> None:
    unit = systemd_unit_name(args.name)
    _systemctl_user(args.action, unit)
    print(f"{args.action} -> {unit}")


def cmd_remove(args: argparse.Namespace) -> None:
    entry = get_entry(args.name)
    if is_mounted(entry.mount_path):
        if not args.force:
            raise CliError(
                f"Mount '{args.name}' is mounted. Unmount first or use '--force' to attempt unmount automatically."
            )
        umount_args = argparse.Namespace(name=args.name)
        cmd_umount(umount_args)
    remove_entry(args.name)
    print(f"Removed config for '{args.name}'")


def cmd_doctor(args: argparse.Namespace) -> None:
    checks = ["rclone", "systemctl", "fusermount3", "fusermount", "umount"]
    for c in checks:
        p = shutil.which(c)
        print(f"{c}: {p or 'missing'}")
    print(f"Config file: {CONFIG_FILE} ({'exists' if CONFIG_FILE.exists() else 'missing'})")
    try:
        proc = run(["rclone", "listremotes"], check=False, capture=True)
        out = (proc.stdout or "").strip()
        if proc.returncode == 0:
            print("rclone remotes:")
            print(out if out else "(none)")
        else:
            print("rclone remotes: unavailable (run 'rclone config')")
    except CliError:
        pass


def cmd_show(args: argparse.Namespace) -> None:
    entry = get_entry(args.name)
    print(json.dumps(entry.to_dict(), indent=2, sort_keys=True))


def cmd_setup(args: argparse.Namespace) -> None:
    require_binary("rclone")
    logical_name = args.name
    remote_name = args.remote_name or f"gdrive_{logical_name}"
    if ":" in remote_name:
        raise CliError("Use --remote-name without ':'. Example: --remote-name gdrive_perso")

    remote_path = args.remote_path.strip("/") if args.remote_path else ""
    remote = f"{remote_name}:{remote_path}" if remote_path else f"{remote_name}:"
    mount_point = args.mount_point or str(Path("~/Drives") / logical_name)

    if rclone_remote_exists(remote_name):
        if args.reuse_remote:
            print(f"Remote rclone '{remote_name}' already exists, reusing it.")
        else:
            raise CliError(
                f"rclone remote '{remote_name}' already exists. Use --reuse-remote or choose --remote-name."
            )
    else:
        scope = "drive.readonly" if args.read_only else args.scope
        rclone_create_google_drive_remote(remote_name, scope=scope, force_link=not args.local_browser)
        rclone_reconnect_remote(remote_name)
        print(f"Remote rclone '{remote_name}' created.")

    entry = add_mount_entry(
        name=logical_name,
        remote=remote,
        mount_point=mount_point,
        allow_other=args.allow_other,
        read_only=args.read_only,
        vfs_cache_mode=args.vfs_cache_mode,
        extra_args=args.extra_arg,
        replace=args.replace_mount,
    )
    print(f"Mount config ready: {entry.name} -> {entry.remote} on {entry.mount_path}")

    if args.install_service:
        cmd_service_install(argparse.Namespace(name=logical_name, enable=True, start=False))
        print(f"Auto-mount service installed and enabled for '{logical_name}'.")

    service_will_mount_now = args.install_service and args.start_service

    if args.mount_now and not service_will_mount_now:
        try:
            cmd_mount(argparse.Namespace(name=logical_name, foreground=False))
        except CliError as exc:
            # Some rclone versions create the remote but leave OAuth token empty until reconnect.
            if "empty token found" not in str(exc):
                raise
            print("Token OAuth manquant detecte. Tentative de reconnexion automatique...")
            rclone_reconnect_remote(remote_name)
            cmd_mount(argparse.Namespace(name=logical_name, foreground=False))

    if service_will_mount_now:
        cmd_service_action(argparse.Namespace(name=logical_name, action="start"))

    print("")
    print("Setup termine.")
    print(f"Acces au drive: {entry.mount_path}")
    if args.install_service:
        print(f"Service systemd user: {systemd_unit_name(logical_name)}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog=APP_NAME,
        description="Manage multiple Google Drive mounts on Linux using rclone + systemd user services.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    setup = sub.add_parser("setup", help="One-command setup: OAuth rclone + mount config + mount")
    setup.add_argument("name", help="Logical mount name, e.g. perso")
    setup.add_argument("--mount-point", help="Mount directory (default: ~/Drives/<name>)")
    setup.add_argument("--remote-name", help="rclone remote name (default: gdrive_<name>)")
    setup.add_argument("--remote-path", help="Optional subfolder inside the remote root")
    setup.add_argument("--allow-other", action="store_true", help="Pass --allow-other to rclone mount")
    setup.add_argument("--read-only", action="store_true", help="Configure mount and OAuth scope in read-only mode")
    setup.add_argument("--scope", default="drive", help="OAuth scope for rclone remote (default: drive)")
    setup.add_argument("--vfs-cache-mode", default="writes", help="rclone --vfs-cache-mode (default: writes)")
    setup.add_argument("--extra-arg", action="append", help="Extra arg for rclone mount (repeatable)")
    setup.add_argument(
        "--reuse-remote",
        action="store_true",
        help="Reuse an existing rclone remote if it already exists",
    )
    setup.add_argument(
        "--replace-mount",
        action="store_true",
        help="Replace gdrivectl mount config if the logical name already exists",
    )
    setup.add_argument(
        "--local-browser",
        action="store_true",
        help="Let rclone try local browser auth (default shows a login link in terminal)",
    )
    setup.add_argument(
        "--no-mount-now",
        dest="mount_now",
        action="store_false",
        help="Do not mount immediately after setup",
    )
    setup.add_argument(
        "--install-service",
        action="store_true",
        help="Install and enable a systemd --user auto-mount service",
    )
    setup.add_argument(
        "--no-service-start",
        dest="start_service",
        action="store_false",
        help="With --install-service, do not start the service immediately",
    )
    setup.set_defaults(func=cmd_setup, mount_now=True, start_service=True)

    add = sub.add_parser("add", help="Add a mount configuration")
    add.add_argument("name", help="Logical name, e.g. work")
    add.add_argument("--remote", required=True, help="rclone remote, e.g. gdrive_work: or gdrive_work:Folder")
    add.add_argument("--mount-point", required=True, help="Directory where the drive will be mounted")
    add.add_argument("--allow-other", action="store_true", help="Pass --allow-other to rclone mount")
    add.add_argument("--read-only", action="store_true", help="Mount read-only")
    add.add_argument("--vfs-cache-mode", default="writes", help="rclone --vfs-cache-mode (default: writes)")
    add.add_argument(
        "--extra-arg",
        action="append",
        help="Extra argument passed to rclone mount (repeatable), e.g. --extra-arg=--drive-shared-with-me",
    )
    add.set_defaults(func=cmd_add)

    ls = sub.add_parser("list", help="List configured mounts")
    ls.set_defaults(func=cmd_list)

    show = sub.add_parser("show", help="Show one mount config as JSON")
    show.add_argument("name")
    show.set_defaults(func=cmd_show)

    mnt = sub.add_parser("mount", help="Mount a configured drive")
    mnt.add_argument("name")
    mnt.add_argument("--foreground", action="store_true", help="Run rclone in foreground (for systemd)")
    mnt.set_defaults(func=cmd_mount)

    umnt = sub.add_parser("umount", help="Unmount a configured drive")
    umnt.add_argument("name")
    umnt.set_defaults(func=cmd_umount)

    status = sub.add_parser("status", help="Show mount and service status")
    status.add_argument("name", nargs="?")
    status.set_defaults(func=cmd_status)

    rm = sub.add_parser("remove", help="Remove a mount configuration")
    rm.add_argument("name")
    rm.add_argument("--force", action="store_true", help="Unmount first if mounted")
    rm.set_defaults(func=cmd_remove)

    doctor = sub.add_parser("doctor", help="Check local dependencies and setup")
    doctor.set_defaults(func=cmd_doctor)

    svc = sub.add_parser("service", help="Manage systemd --user auto-mount service")
    svc_sub = svc.add_subparsers(dest="service_cmd", required=True)

    svc_install = svc_sub.add_parser("install", help="Install systemd user unit for a mount")
    svc_install.add_argument("name")
    svc_install.add_argument("--enable", action="store_true", help="Enable service after install")
    svc_install.add_argument("--start", action="store_true", help="Start service after install")
    svc_install.set_defaults(func=cmd_service_install)

    svc_uninstall = svc_sub.add_parser("uninstall", help="Remove systemd user unit")
    svc_uninstall.add_argument("name")
    svc_uninstall.add_argument("--stop", action="store_true", help="Stop service before removal")
    svc_uninstall.set_defaults(func=cmd_service_uninstall)

    for action in ["start", "stop", "restart", "enable", "disable"]:
        act = svc_sub.add_parser(action, help=f"{action} a systemd user service")
        act.add_argument("name")
        act.set_defaults(func=cmd_service_action, action=action)

    svc_status = svc_sub.add_parser("status", help="systemd status for one service")
    svc_status.add_argument("name")
    svc_status.set_defaults(func=cmd_service_action, action="status")

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
        return 0
    except CliError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
