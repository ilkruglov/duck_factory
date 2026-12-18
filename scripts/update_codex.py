"""Check Duck Factory hooks, or refresh existing approvals for one reviewed commit."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "plugins/duck-factory-codex"
PLUGIN = "duck-factory@duck-factory"
PREFIX = PLUGIN + ":hooks/hooks.json:"
HASH = r"sha256:[0-9a-f]{64}"
VERSION = r"\d+\.\d+\.\d+"
Rpc = Callable[[str, dict], dict]


class Refused(Exception):
    """Only messages safe to print, never raw config or server responses."""


def require(condition: object, message: str) -> None:
    if not condition:
        raise Refused(message)


def cache(home: Path) -> Path:
    return home / "plugins/cache/duck-factory/duck-factory"


def files(root: Path) -> dict[Path, bytes]:
    require(root.is_dir() and root.resolve() == root, "Missing or linked package path")
    result = {}
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            require(not path.is_symlink(), "Link in package")
            if path.is_dir():
                pending.append(path)
            else:
                require(path.is_file() and path.stat().st_nlink == 1, "Unexpected file type or hard link")
                result[path.relative_to(root)] = path.read_bytes()
    return result


def snapshot(commit: str, dest: Path) -> str:
    """Read plain Git blobs, ignoring working tree, filters, export rules and git replace."""
    require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit), "Provide the full reviewed commit ID")

    def git(*args: str) -> bytes:
        try:
            return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Refused("Git snapshot failed. Check the local commit and repository") from exc

    require(git("rev-parse", "--verify", commit + "^{commit}").strip() == commit.encode(), "Expected a full commit ID")
    tree = git("ls-tree", "-rz", commit, "--", PACKAGE).rstrip(b"\0")
    require(tree, "No Codex package in this commit")
    for record in tree.split(b"\0"):
        fields, name = record.split(b"\t", 1)
        mode, kind, oid = fields.split()
        path = Path(os.fsdecode(name))
        require(
            kind == b"blob"
            and mode in (b"100644", b"100755")
            and path.is_relative_to(PACKAGE)
            and ".." not in path.parts,
            "Unexpected Git entry",
        )
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(git("cat-file", "blob", oid.decode("ascii")))
        if mode == b"100755":
            target.chmod(0o755)
    manifest = json.loads((dest / PACKAGE / ".codex-plugin/plugin.json").read_bytes())
    version = manifest["version"]
    require(manifest["name"] == "duck-factory" and re.fullmatch(VERSION, version), "Unexpected name or version")
    # Keep the source local even when the user's normal marketplace points at GitHub.
    market = dest / ".agents/plugins/marketplace.json"
    market.parent.mkdir(parents=True)
    market.write_text(
        json.dumps(
            {
                "name": "duck-factory",
                "plugins": [{"name": "duck-factory", "source": {"source": "local", "path": "./" + PACKAGE}}],
            }
        ),
        encoding="utf-8",
    )
    return version


def install(home: Path, source: Path, version: str) -> None:
    result = subprocess.run(
        [
            "codex",
            "plugin",
            "add",
            PLUGIN,
            "--json",
            "-c",
            'marketplaces.duck-factory.source_type="local"',
            "-c",
            "marketplaces.duck-factory.source=" + json.dumps(str(source)),
        ],
        env=dict(os.environ, CODEX_HOME=str(home)),
        cwd=home,
        check=True,
        capture_output=True,
        timeout=90,
    )
    info = json.loads(result.stdout)
    require(
        info["pluginId"] == PLUGIN
        and info["version"] == version
        and Path(info["installedPath"]) == cache(home) / version,
        "Unexpected installation result",
    )


Receive = Callable[[float], dict]


def connect_rpc(send: Callable[[str], None], receive: Receive) -> Rpc:
    counter = 0

    def rpc(method: str, params: dict) -> dict:
        nonlocal counter
        counter += 1
        send(json.dumps({"method": method, "id": counter, "params": params}))
        deadline = time.monotonic() + 30
        while True:
            try:
                msg = receive(deadline)
            except (EOFError, TimeoutError, json.JSONDecodeError) as exc:
                raise Refused(f"Codex did not return a valid reply during {method}") from exc
            if msg.get("id") == counter and "method" not in msg:
                require("result" in msg, f"Codex rejected {method}")
                return msg["result"]

    rpc(
        "initialize",
        {"clientInfo": {"name": "duck_factory_update", "version": "1"}, "capabilities": {"experimentalApi": True}},
    )
    send(json.dumps({"method": "initialized", "params": {}}))
    return rpc


@contextmanager
def server(home: Path) -> Iterator[Rpc]:
    """Use a fresh server. A running thread may report a declaration without its package hash."""
    with subprocess.Popen(
        ["codex", "app-server"],
        cwd=home,
        env=dict(os.environ, CODEX_HOME=str(home)),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    ) as proc:
        timer = threading.Timer(90, proc.kill)
        timer.start()
        try:
            yield connect_rpc(
                lambda data: print(data, file=proc.stdin, flush=True),
                lambda deadline: json.loads(proc.stdout.readline()),
            )
        finally:
            timer.cancel()
            proc.kill()


def validate_hooks(rows: list[dict], root: Path, *, reference: bool = False) -> dict[str, dict]:
    require(rows, "No Duck Factory hooks found")
    hooks = {}
    for h in rows:
        key = h["key"]
        require(
            key.startswith(PREFIX)
            and key not in hooks
            and h["pluginId"] == PLUGIN
            and h["source"] == "plugin"
            and Path(h["sourcePath"]) == root / "hooks/hooks.json"
            and h["handlerType"] == "command"
            and h["async"] is False
            and h["enabled"] is True
            and h["isManaged"] is False
            and str(root / "scripts") + os.sep in h["command"]
            and re.fullmatch(HASH + "/" + HASH, h["currentHash"])
            and h["trustStatus"] in (("untrusted",) if reference else ("trusted", "modified")),
            "Unexpected, disabled or unapproved hook",
        )
        hooks[key] = h
    return hooks


def reject_legacy(config: dict) -> None:
    # Codex 0.178 migrates combined hashes on ANY batchWrite. Even hooks/list
    # can pin the current bundle for an enabled legacy plugin on first use.
    for key, state in config.get("hooks", {}).get("state", {}).items():
        declaration = state.get("trusted_hash")
        if declaration is None:
            continue
        require("/" not in declaration, "Combined hook hashes require manual review before updating")
        plugin = key.partition(":")[0]
        if "@" in plugin and config.get("plugins", {}).get(plugin, {}).get("enabled") is not False:
            require(
                re.fullmatch(HASH, state.get("trusted_content_hash", "")),
                "Legacy plugin approvals require manual review",
            )


def read_hooks(home: Path, *, reference: bool = False) -> tuple[Path, dict]:
    if not reference:
        reject_legacy(tomllib.loads((home / "config.toml").read_text(encoding="utf-8")))
    with server(home) as rpc:
        result = rpc("hooks/list", {"cwds": [str(home)]})
    return hook_list(home, result, reference=reference)


def hook_list(home: Path, result: dict, *, reference: bool = False) -> tuple[Path, dict]:
    (row,) = result["data"]
    require(not row["errors"] and Path(row["cwd"]) == home, "Codex could not load hooks")
    rows = [h for h in row["hooks"] if h.get("pluginId") == PLUGIN or h["key"].startswith(PREFIX)]
    require(rows, "No Duck Factory hooks found")
    root = Path(rows[0]["sourcePath"]).parent.parent
    require(
        root.parent == cache(home) and re.fullmatch(VERSION, root.name) and root.resolve() == root,
        "Unexpected plugin path",
    )
    return root, validate_hooks(rows, root, reference=reference)


def is_trusted(hooks: dict) -> bool:
    return bool(hooks) and all(h["trustStatus"] == "trusted" for h in hooks.values())


def edits_for(hooks: dict, state: dict) -> list[dict]:
    require(hooks and hooks.keys() == state.keys(), "Hook set differs from prior approvals")
    edits = []
    for key, h in hooks.items():
        previous = state[key]
        command, content = h["currentHash"].split("/")
        old = previous.get("trusted_content_hash")
        require(
            previous.get("enabled", True) is True
            and previous.get("trusted_hash") == command
            and isinstance(old, str)
            and re.fullmatch(HASH, old),
            "Changed command or missing prior approval",
        )
        if content != old:
            edits.append(
                {
                    "keyPath": f"hooks.state.{json.dumps(key)}.trusted_content_hash",
                    "value": content,
                    "mergeStrategy": "replace",
                }
            )
    return edits


def write_trust(rpc: Rpc, edits: list[dict], version: str) -> None:
    result = rpc("config/batchWrite", {"edits": edits, "expectedVersion": version, "reloadUserConfig": True})
    require(result["status"] == "ok", "Codex did not confirm the config update")


def approvals(config: dict) -> dict:
    require(config["plugins"][PLUGIN]["enabled"] is True, "Plugin must already be enabled")
    return {k: v for k, v in config["hooks"]["state"].items() if k.startswith(PLUGIN + ":")}


def check_package(root: Path, expected: dict, live: dict, reference: dict, ref_root: Path) -> None:
    require(files(root) == expected, "Installed package differs from the reviewed commit")
    require(live.keys() == reference.keys(), "Installed hook set differs from the reviewed commit")
    for key, h in live.items():
        ref = reference[key]
        require(
            h["currentHash"] == ref["currentHash"] and h["command"] == ref["command"].replace(str(ref_root), str(root)),
            "Installed hook differs from the reviewed commit",
        )


def deploy(home: Path, old: Path, root: Path, ref_root: Path, expected: dict, raw: bytes, reinstall: bool) -> None:
    # plugin add forces enabled=true. Only run it in the isolated profile.
    before = files(old)
    parent = home / "backups"
    parent.mkdir(mode=0o700, exist_ok=True)
    require(parent.resolve() == parent, "Linked backup directory")
    dest = Path(tempfile.mkdtemp(prefix="duck-factory-", dir=parent))
    print(f"Backup: {dest}", flush=True)
    config = dest / "config.toml"
    config.touch(mode=0o600)
    config.write_bytes(raw)
    previous = dest / old.name
    shutil.copytree(old, previous, symlinks=True)
    require(files(previous) == before, "Backup verification failed")
    if not reinstall:
        return

    with tempfile.TemporaryDirectory(dir=dest) as swap:
        staged = Path(swap) / "staged"
        displaced = Path(swap) / "original"
        shutil.copytree(ref_root, staged, symlinks=True)
        require(files(staged) == expected, "Staged package differs from the commit")
        require(files(old) == before and list(cache(home).iterdir()) == [old], "Installation changed during backup")
        require((home / "config.toml").read_bytes() == raw, "Config changed before replacement")
        old.rename(displaced)
        try:
            require(
                files(displaced) == before and not list(cache(home).iterdir()),
                "Installation changed during replacement",
            )
            staged.rename(root)
        except BaseException:
            # A full disk can prevent a second copy. Leave the verified backup intact.
            if not list(cache(home).iterdir()):
                displaced.rename(old)
            raise


def user_version(rpc: Rpc, home: Path, expected: dict) -> str:
    config = home / "config.toml"
    reject_legacy(expected)
    layers = rpc("config/read", {"includeLayers": True})["layers"]
    (user,) = [layer for layer in layers if layer["name"]["type"] == "user"]
    reject_legacy(user["config"])
    require(
        Path(user["name"]["file"]) == config
        and user["version"]
        and approvals(user["config"]) == approvals(expected)
        and not config.is_symlink()
        and tomllib.loads(config.read_text(encoding="utf-8")) == expected,
        "Unexpected profile or changed settings",
    )
    return user["version"]


def reload_config(rpc: Rpc, home: Path, expected: dict) -> None:
    # Reload the threads owned by this process without granting any new approvals.
    version = user_version(rpc, home, expected)
    result = rpc("config/batchWrite", {"edits": [], "expectedVersion": version, "reloadUserConfig": True})
    require(result["status"] == "ok" and Path(result["filePath"]) == home / "config.toml", "Daemon reload failed")


def wait_for_hooks(receive: Receive, thread: str, root: Path, orders: dict[str, int]) -> None:
    print("Waiting for a shell tool in the current Codex thread (45s)", flush=True)
    deadline = time.monotonic() + 45
    progress: dict[tuple[str, str], str] = {}
    while True:
        try:
            msg = receive(deadline)
        except TimeoutError as exc:
            raise Refused("Live hook execution unconfirmed. Retry asynchronously and run a shell tool") from exc
        method = msg.get("method")
        if method not in ("hook/completed", "item/started", "item/completed"):
            continue
        params = msg["params"]
        if params["threadId"] != thread or not params.get("turnId"):
            continue
        if method != "hook/completed":
            item = params["item"]
            if item["type"] == "commandExecution":
                key = (params["turnId"], item["id"])
                if method == "item/started" and progress.get(key) == "pre":
                    progress[key] = "started"
                elif method == "item/completed" and progress.get(key) == "started" and item["status"] == "completed":
                    progress[key] = "completed"
            continue
        run = params["run"]
        event = run["eventName"]
        if (
            event not in orders
            or run["source"] != "plugin"
            or Path(run["sourcePath"]) != root / "hooks/hooks.json"
            or run["displayOrder"] != orders[event]
        ):
            continue
        require(run["status"] == "completed", f"Live Duck Factory {event} did not complete")
        # Codex appends the tool-use ID to the hook ID after the source path.
        call = run.get("id", "").partition(":" + run["sourcePath"] + ":")[2]
        require(call, "Live hook has no recognizable tool-use ID")
        key = (params["turnId"], call)
        if event == "preToolUse":
            progress[key] = "pre"
        elif progress.pop(key, None) == "completed":
            print("Live Duck Factory PreToolUse and PostToolUse completed")
            return


def daemon_socket(home: Path) -> Path | None:
    path = home / "app-server-control/app-server-control.sock"
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    require(path.is_socket() and path.stat().st_uid == os.getuid(), "Codex control socket unavailable or wrong owner")
    return path


def websocket_client() -> Callable:
    try:
        from websockets.sync.client import unix_connect
    except ImportError as exc:
        raise Refused("Running daemon requires websockets. Use the uv command in the README") from exc
    return unix_connect


def refresh_daemon(home: Path, root: Path, hooks: dict, expected: dict, *, was_running: bool = False) -> None:
    path = daemon_socket(home)
    if path is None:
        require(not was_running and not os.environ.get("CODEX_THREAD_ID"), "Live Codex daemon unavailable")
        print("No local Codex daemon socket. Live hooks not checked.")
        return
    connect = websocket_client()
    from websockets.exceptions import WebSocketException

    try:
        with connect(str(path), proxy=None, open_timeout=5, close_timeout=2, max_size=16 * 1024 * 1024) as ws:

            def receive(deadline: float) -> dict:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError()
                return json.loads(ws.recv(timeout=left))

            rpc = connect_rpc(ws.send, receive)
            verify_daemon(rpc, receive, home, root, hooks, expected)
    except (WebSocketException, OSError) as exc:
        raise Refused("Codex daemon connection failed. Live hooks not verified") from exc


def verify_daemon(rpc: Rpc, receive: Receive, home: Path, root: Path, hooks: dict, expected: dict) -> None:
    reload_config(rpc, home, expected)
    installed, active = hook_list(home, rpc("hooks/list", {"cwds": [str(home)]}))
    require(
        installed == root
        and is_trusted(active)
        and {key: h["currentHash"] for key, h in active.items()} == {key: h["currentHash"] for key, h in hooks.items()},
        "Daemon still sees different hooks",
    )
    print("Local Codex daemon reloaded", flush=True)
    thread = os.environ.get("CODEX_THREAD_ID")
    if not thread:
        print("Outside a Codex thread. Live hooks not checked.")
        return
    require(thread in rpc("thread/loaded/list", {})["data"], "Current thread not loaded by this daemon")
    session = rpc("thread/resume", {"threadId": thread, "excludeTurns": True})
    require(session["thread"]["id"] == thread, "Wrong live thread")
    (row,) = rpc("hooks/list", {"threadId": thread})["data"]
    orders = {}
    for h in row["hooks"]:
        event = h["eventName"]
        if (
            h.get("pluginId") == PLUGIN
            and event in ("preToolUse", "postToolUse")
            and "Bash" in (h.get("matcher") or "")
        ):
            require(
                h["key"] in hooks
                and h["enabled"]
                and event not in orders
                and h["command"] == hooks[h["key"]]["command"],
                "Unexpected live hook",
            )
            orders[event] = h["displayOrder"]
    require(not row["errors"] and len(orders) == 2, "Missing live shell hooks")
    wait_for_hooks(receive, thread, root, orders)


def update(home: Path, commit: str, work: Path, old: Path, hooks: dict, raw: bytes) -> None:
    config = home / "config.toml"
    original = tomllib.loads(raw.decode())
    state = approvals(original)
    edits_for(hooks, state)
    was_running = daemon_socket(home) is not None
    if was_running:
        websocket_client()
    else:
        require(not os.environ.get("CODEX_THREAD_ID"), "Live Codex daemon unavailable")
    source = work / "source"
    print("Reading reviewed Git snapshot", flush=True)
    version = snapshot(commit, source)
    expected = files(source / PACKAGE)
    isolated = work / "reference"
    isolated.mkdir()
    print("Checking isolated Codex installation", flush=True)
    try:
        install(isolated, source, version)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        raise Refused("Isolated Codex installation failed") from exc
    ref_root, reference = read_hooks(isolated, reference=True)
    require(ref_root == cache(isolated) / version and files(ref_root) == expected, "Unexpected reference installation")
    edits = edits_for(reference, state)
    root = cache(home) / version
    reinstall = old != root or files(old) != expected
    require(config.read_bytes() == raw, "Config changed during reference installation")
    if reinstall or edits:
        if not reinstall:
            check_package(root, expected, hooks, reference, ref_root)
        require(list(cache(home).iterdir()) == [old], "Expected one installed version")
        print(f"Preparing backup and reviewed package {version}", flush=True)
        deploy(home, old, root, ref_root, expected, raw, reinstall)
        require(config.read_bytes() == raw, "Config changed during installation")
    if reinstall:
        print("Checking installed package", flush=True)
        installed, hooks = read_hooks(home)
        require(installed == root, "Wrong installed version")
    check_package(root, expected, hooks, reference, ref_root)
    if edits:
        print(f"Updating {len(edits)} existing approvals", flush=True)
        with server(home) as rpc:
            version_token = user_version(rpc, home, original)
            check_package(root, expected, hooks, reference, ref_root)
            write_trust(rpc, edits, version_token)
        for key, h in reference.items():
            original["hooks"]["state"][key]["trusted_content_hash"] = h["currentHash"].split("/")[1]
    print("Verifying final hook status", flush=True)
    installed, final = read_hooks(home)
    require(installed == root and is_trusted(final), "Hooks still need approval")
    check_package(root, expected, final, reference, ref_root)
    require(tomllib.loads(config.read_text(encoding="utf-8")) == original, "Other settings changed")
    refresh_daemon(home, root, final, original, was_running=was_running)
    require(tomllib.loads(config.read_text(encoding="utf-8")) == original, "Settings changed during daemon refresh")
    check_package(root, expected, final, reference, ref_root)
    status = "verified" if edits or reinstall else "already current"
    print(f"On disk: {version}: {len(final)} trusted hooks, {status}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--approve-commit", metavar="FULL_ID", help="Install this reviewed Git commit and renew existing hook approvals"
    )
    args = parser.parse_args()
    stage = "Checking current Codex installation"
    try:
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
        config = home / "config.toml"
        require(config.is_file() and not config.is_symlink(), "Expected a regular Codex user config")
        raw = config.read_bytes()
        reject_legacy(tomllib.loads(raw.decode()))
        current, hooks = read_hooks(home)
        print(
            f"On disk: Duck Factory {current.name}: {len(hooks)} hooks, {sum(h['trustStatus'] == 'trusted' for h in hooks.values())} trusted",
            flush=True,
        )
        if args.approve_commit is None:
            require(
                is_trusted(hooks) and not edits_for(hooks, approvals(tomllib.loads(raw.decode()))),
                "Hook approval required",
            )
            print("Live hooks not checked in diagnostic mode.")
        else:
            stage = "Updating Duck Factory"
            temp = ROOT / ".tmp"
            temp.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=temp, prefix="codex-update-") as work:
                update(home, args.approve_commit, Path(work), current, hooks, raw)
        return 0
    except (Refused, OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError) as exc:
        message = (
            str(exc) if isinstance(exc, Refused) else f"Unexpected response or command failure ({type(exc).__name__})"
        )
        print(f"{stage}: {message}. Check the installation and review Duck Factory in /hooks.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
