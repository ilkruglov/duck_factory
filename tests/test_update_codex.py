"""A reviewed package may refresh existing approvals, never grant new ones."""

import importlib.util
import json
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("update_codex", ROOT / "scripts/update_codex.py")
assert spec and spec.loader
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)

KEY = "duck-factory@duck-factory:hooks/hooks.json:stop:0:0"
COMMAND, OLD, NEW = ("sha256:" + ch * 64 for ch in "123")


def hook(root: Path, content: str = NEW) -> dict:
    return dict(
        key=KEY,
        currentHash=f"{COMMAND}/{content}",
        trustStatus="modified",
        enabled=True,
        source="plugin",
        sourcePath=str(root / "hooks/hooks.json"),
        pluginId=update.PLUGIN,
        handlerType="command",
        command=f'python3 -I "{root}/scripts/run.py"',
        isManaged=False,
        **{"async": False},
    )


def prior() -> dict:
    return {KEY: {"trusted_hash": COMMAND, "trusted_content_hash": OLD}}


def test_stale_package_is_not_trusted(tmp_path: Path) -> None:
    hooks = {KEY: hook(tmp_path)}
    assert not update.is_trusted(hooks)
    assert not update.is_trusted({})
    assert update.edits_for(hooks, prior()) == [
        {"keyPath": f'hooks.state."{KEY}".trusted_content_hash', "value": NEW, "mergeStrategy": "replace"}
    ]
    hooks[KEY]["trustStatus"] = "trusted"
    assert update.is_trusted(hooks)
    assert update.edits_for(hooks, {KEY: {"trusted_hash": COMMAND, "trusted_content_hash": NEW}}) == []


@pytest.mark.parametrize(
    "change", [{"trusted_hash": OLD}, {"trusted_content_hash": None}, {"enabled": False}, {"trusted_hash": None}]
)
def test_changed_or_unapproved_command(change: dict, tmp_path: Path) -> None:
    state = prior()
    state[KEY].update(change)
    with pytest.raises(update.Refused):
        update.edits_for({KEY: hook(tmp_path)}, state)


@pytest.mark.parametrize("extra", [True, False])
def test_hook_set_must_match(extra: bool, tmp_path: Path) -> None:
    state = prior()
    if extra:
        state[KEY + "1"] = state[KEY]
    else:
        state.clear()
    with pytest.raises(update.Refused):
        update.edits_for({KEY: hook(tmp_path)}, state)


@pytest.mark.parametrize(
    "change",
    [
        {"enabled": False},
        {"isManaged": True},
        {"source": "project"},
        {"handlerType": "prompt"},
        {"currentHash": COMMAND},
        {"sourcePath": "/tmp/other/hooks/hooks.json"},
        {"async": True},
        {"trustStatus": "untrusted"},
        {"trustStatus": "unknown"},
        {"command": "other"},
    ],
)
def test_invalid_runtime_hook(change: dict, tmp_path: Path) -> None:
    with pytest.raises(update.Refused):
        update.validate_hooks([hook(tmp_path) | change], tmp_path)


def test_duplicates_and_empty_not_accepted(tmp_path: Path) -> None:
    for hooks in ([], [hook(tmp_path)] * 2):
        with pytest.raises(update.Refused):
            update.validate_hooks(hooks, tmp_path)


def test_reject_links_and_detect_extra_files(tmp_path: Path) -> None:
    path = tmp_path / "script"
    path.write_bytes(b"good")
    original = update.files(tmp_path)
    path.write_bytes(b"bad")
    assert update.files(tmp_path) != original
    path.write_bytes(b"good")
    (tmp_path / "extra").write_bytes(b"extra")
    assert update.files(tmp_path) != original
    (tmp_path / "link").symlink_to(path)
    with pytest.raises(update.Refused):
        update.files(tmp_path)


@pytest.mark.parametrize("value", ["HEAD", "main", "1234567", "--help", "a" * 40 + "^", "g" * 40])
def test_require_full_commit(value: str, tmp_path: Path) -> None:
    with pytest.raises(update.Refused):
        update.snapshot(value, tmp_path)
    assert not list(tmp_path.iterdir())


def test_batch_write_uses_expected_version_and_stops_on_conflict(tmp_path: Path) -> None:
    calls = []

    def rpc(method: str, params: dict) -> dict:
        calls.append((method, params))
        raise update.Refused("version conflict")

    edits = update.edits_for({KEY: hook(tmp_path)}, prior())
    with pytest.raises(update.Refused, match="version conflict"):
        update.write_trust(rpc, edits, "observed")
    assert len(calls) == 1
    assert calls[0][0] == "config/batchWrite"
    assert calls[0][1]["expectedVersion"] == "observed"
    assert calls[0][1]["edits"] == edits


@pytest.mark.parametrize("outcome", ["ok", "error", "wrong version"])
def test_one_shot_marketplace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str) -> None:
    config = tmp_path / "config.toml"
    config.write_text('[marketplaces.duck-factory]\nsource_type="git"\nsource="https://example.org/test"\n')
    initial = tomllib.loads(config.read_text())
    source = tmp_path / "clean tree"

    def run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        assert args[:4] == ["codex", "plugin", "add", update.PLUGIN]
        assert "marketplaces.duck-factory.source=" + json.dumps(str(source)) in args
        assert kwargs["env"]["CODEX_HOME"] == str(tmp_path)
        if outcome == "error":
            raise subprocess.CalledProcessError(1, args)
        version = "0.1.2" if outcome == "ok" else "0.2.0"
        return subprocess.CompletedProcess(
            args,
            0,
            json.dumps(
                {"pluginId": update.PLUGIN, "version": version, "installedPath": str(update.cache(tmp_path) / version)}
            ),
        )

    monkeypatch.setattr(subprocess, "run", run)
    if outcome == "ok":
        update.install(tmp_path, source, "0.1.2")
    else:
        with pytest.raises((update.Refused, subprocess.CalledProcessError)):
            update.install(tmp_path, source, "0.1.2")
    assert tomllib.loads(config.read_text()) == initial


@pytest.mark.parametrize(
    "scenario",
    [
        "replace",
        "tamper",
        "changed hook",
        "parallel edit",
        "failure",
        "conflict",
        "wrong hash",
        "stale",
        "disable",
        "revoke",
        "current",
        "hard link",
        "modified on reread",
        "socket disappeared",
    ],
)
def test_update_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str) -> None:
    """Exercise the real backup and comparison boundary with a fake CLI and RPC."""
    from collections.abc import Iterator
    from contextlib import contextmanager

    home = tmp_path / "home"
    old = update.cache(home) / "0.1.0"
    old.mkdir(parents=True)
    (old / "payload").write_bytes(b"old")
    target = old.with_name("0.2.0")
    work = tmp_path / "work"
    config = home / "config.toml"
    raw = (
        f'[marketplaces.duck-factory]\nsource_type="git"\nsource="https://example.org"\n'
        f'[plugins."{update.PLUGIN}"]\nenabled=true\n[hooks.state."{KEY}"]\n'
        f'trusted_hash="{COMMAND}"\ntrusted_content_hash="{OLD}"\n'
    ).encode()
    if scenario in ("current", "revoke", "hard link", "modified on reread", "socket disappeared"):
        target = old
        (old / "payload").write_bytes(b"new")
        if scenario == "hard link":
            (tmp_path / "external").hardlink_to(old / "payload")
        else:
            raw = raw.replace(OLD.encode(), NEW.encode())
    config.write_bytes(raw)
    written = []
    installed = []
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    refreshes = []
    if scenario == "socket disappeared":
        sockets = iter([tmp_path / "socket", None])
        monkeypatch.setattr(update, "daemon_socket", lambda home: next(sockets))
        monkeypatch.setattr(update, "websocket_client", lambda: None)
    else:
        monkeypatch.setattr(
            update,
            "refresh_daemon",
            lambda home, root, hooks, config, *, was_running: refreshes.append((home, root, config)),
        )

    def snapshot(commit: str, source: Path) -> str:
        package = source / update.PACKAGE
        package.mkdir(parents=True)
        (package / "payload").write_bytes(b"new")
        return target.name

    def install(profile: Path, source: Path, version: str) -> None:
        if scenario == "revoke":
            config.write_bytes(raw.replace(b"enabled=true", b"enabled=false"))
        if profile == home:
            # CLI enables the plugin unconditionally, undoing a concurrent disable.
            if scenario == "disable":
                config.write_bytes(raw.replace(b"enabled=true", b"enabled=false"))
                config.write_bytes(raw)
            installed.append(version)
            if scenario == "failure":
                raise subprocess.CalledProcessError(1, "codex")
            if scenario == "parallel edit":
                config.write_bytes(raw + b"enabled=false\n")
        path = update.cache(profile) / version
        path.mkdir(parents=True)
        (path / "payload").write_bytes(b"tampered" if profile == home and scenario == "tamper" else b"new")

    rename = Path.rename

    def move(path: Path, dest: Path) -> Path:
        if dest != target or path.name == old.name:
            return rename(path, dest)
        installed.append(dest.name)
        if scenario == "failure":
            raise OSError("failed to move into place")
        if scenario == "parallel edit":
            config.write_bytes(raw + b"enabled=false\n")
        if scenario == "disable":
            config.write_bytes(raw.replace(b"enabled=true", b"enabled=false"))
        result = rename(path, dest)
        if scenario == "tamper":
            (dest / "payload").write_bytes(b"tampered")
        return result

    monkeypatch.setattr(Path, "rename", move)

    def read(profile: Path, *, reference: bool = False) -> tuple[Path, dict]:
        root = update.cache(profile) / target.name
        h = hook(root)
        if reference and scenario == "changed hook":
            h["currentHash"] = OLD + "/" + NEW
        if not reference and scenario == "wrong hash":
            h["currentHash"] = COMMAND + "/" + COMMAND
        if (written and scenario != "stale") or (scenario in ("current", "socket disappeared") and not reference):
            h["trustStatus"] = "trusted"
        return root, {KEY: h}

    @contextmanager
    def server(profile: Path) -> Iterator[object]:
        def rpc(method: str, params: dict) -> dict:
            if method == "config/read":
                return {
                    "layers": [
                        {
                            "name": {"type": "user", "file": str(config)},
                            "version": "observed",
                            "config": tomllib.loads(raw.decode()),
                        }
                    ]
                }
            assert method == "config/batchWrite"
            assert params["expectedVersion"] == "observed"
            assert params["edits"] == [
                {"keyPath": f'hooks.state."{KEY}".trusted_content_hash', "value": NEW, "mergeStrategy": "replace"}
            ]
            if scenario == "conflict":
                raise update.Refused("config changed")
            written.append(params["edits"])
            config.write_bytes(raw.replace(OLD.encode(), NEW.encode()))
            return {"status": "ok"}

        yield rpc

    monkeypatch.setattr(update, "snapshot", snapshot)
    monkeypatch.setattr(update, "install", install)
    monkeypatch.setattr(update, "read_hooks", read)
    monkeypatch.setattr(update, "server", server)
    args = (home, "a" * 40, work, old, {KEY: hook(old, OLD)}, raw)
    if scenario == "hard link":
        args[-2][KEY]["currentHash"] = COMMAND + "/" + NEW
    if scenario in ("current", "revoke", "modified on reread", "socket disappeared"):
        args[-2][KEY].update(trustStatus="trusted", currentHash=COMMAND + "/" + NEW)
    if scenario == "socket disappeared":
        with pytest.raises(update.Refused, match="daemon unavailable"):
            update.update(*args)
    elif scenario in ("replace", "current"):
        update.update(*args)
    else:
        with pytest.raises((update.Refused, subprocess.CalledProcessError, OSError)):
            update.update(*args)
    assert bool(written) == (scenario in ("replace", "stale"))
    assert bool(installed) == (
        scenario not in ("changed hook", "revoke", "current", "hard link", "modified on reread", "socket disappeared")
    )
    if scenario == "current":
        assert not (home / "backups").exists()
    if scenario == "failure":
        assert (old / "payload").read_bytes() == b"old"
    if installed:
        (backup,) = (home / "backups").iterdir()
        assert (backup / "config.toml").read_bytes() == raw
        assert (backup / old.name / "payload").read_bytes() == b"old"
        assert backup.stat().st_mode & 0o077 == 0
    expected = raw.replace(OLD.encode(), NEW.encode()) if written else raw
    if scenario in ("disable", "revoke"):
        expected = raw.replace(b"enabled=true", b"enabled=false")
    if scenario == "parallel edit":
        expected += b"enabled=false\n"
    assert config.read_bytes() == expected
    assert refreshes == (
        [(home, target, tomllib.loads(expected.decode()))] if scenario in ("replace", "current") else []
    )


@pytest.mark.parametrize("stage", ["Git", "Isolated Codex installation"])
def test_failed_command_reports_stage(
    stage: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    config = tmp_path / "config.toml"
    config.write_text(
        f'[plugins."{update.PLUGIN}"]\nenabled=true\n[hooks.state."{KEY}"]\ntrusted_hash="{COMMAND}"\ntrusted_content_hash="{OLD}"\n'
    )
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.setattr(update, "ROOT", tmp_path)
    monkeypatch.setattr(update, "read_hooks", lambda home: (tmp_path, {KEY: hook(tmp_path, OLD)}))
    monkeypatch.setattr(update.sys, "argv", ["test", "--approve-commit", "a" * 40])

    def fail(*args: object, **kwargs: object) -> None:
        raise subprocess.CalledProcessError(1, "git")

    if stage == "Git":
        monkeypatch.setattr(subprocess, "check_output", fail)
    else:

        def snapshot(commit: str, dest: Path) -> str:
            (dest / update.PACKAGE).mkdir(parents=True)
            return "0.1.0"

        monkeypatch.setattr(update, "snapshot", snapshot)
        monkeypatch.setattr(update, "install", fail)
    assert update.main() == 1
    assert stage in capsys.readouterr().err


@pytest.mark.parametrize("index", [0, 1])
def test_readmes_explain_approval_and_backup(index: int) -> None:
    for name, terms in [
        ("README.md", ["all Duck Factory hooks must already be enabled and approved", "only before making changes"]),
        (
            "README.ru.md",
            [
                "\u0432\u0441\u0435 \u0445\u0443\u043a\u0438 Duck Factory \u0443\u0436\u0435 \u0432\u043a\u043b\u044e\u0447\u0435\u043d\u044b \u0438 \u0440\u0430\u0437\u0440\u0435\u0448\u0435\u043d\u044b",
                "\u0442\u043e\u043b\u044c\u043a\u043e \u043f\u0435\u0440\u0435\u0434 \u0438\u0437\u043c\u0435\u043d\u0435\u043d\u0438\u044f\u043c\u0438",
            ],
        ),
    ]:
        text = " ".join((ROOT / name).read_text(encoding="utf-8").split())
        for term in [terms[index], "--approve-commit FULL_ID", "/hooks"]:
            assert term in text


def test_no_space_during_rollback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import errno
    import shutil

    old = update.cache(tmp_path) / "0.1.0"
    old.mkdir(parents=True)
    (old / "payload").write_bytes(b"original")
    ref = tmp_path / "reference"
    ref.mkdir()
    (ref / "payload").write_bytes(b"new")
    config = tmp_path / "config.toml"
    config.write_bytes(b"")
    rename = Path.rename
    copytree = shutil.copytree
    full = False
    target = old.with_name("0.2.0")

    def move(path: Path, dest: Path) -> Path:
        nonlocal full
        if dest == target:
            full = True
            raise OSError(errno.ENOSPC, "move failed")
        return rename(path, dest)

    def copy(*args: object, **kwargs: object) -> Path:
        if full:
            raise OSError(errno.ENOSPC, "copy failed")
        return copytree(*args, **kwargs)

    monkeypatch.setattr(Path, "rename", move)
    monkeypatch.setattr(shutil, "copytree", copy)
    with pytest.raises(OSError, match="move failed"):
        update.deploy(tmp_path, old, target, ref, update.files(ref), b"", True)
    assert full and (old / "payload").read_bytes() == b"original"
    assert not target.exists()
    assert config.read_bytes() == b""


def command_items(kind: str = "commandExecution", completed_id: str = "exec-123") -> list[dict]:
    return [
        {
            "method": "item/" + phase,
            "params": {"threadId": "current", "turnId": "t", "item": {"type": kind, "id": key, "status": status}},
        }
        for phase, key, status in [("started", "exec-123", "inProgress"), ("completed", completed_id, "completed")]
    ]


def event(
    root: Path, name: str, status: str = "completed", thread: str = "current", turn: str = "t", call: str = "exec-123"
) -> dict:
    return {
        "method": "hook/completed",
        "params": {
            "threadId": thread,
            "turnId": turn,
            "run": {
                "id": f"{name}:4:{root}/hooks/hooks.json:{call}",
                "sourcePath": str(root / "hooks/hooks.json"),
                "source": "plugin",
                "status": status,
                "eventName": name,
                "displayOrder": 4 if name == "preToolUse" else 6,
            },
        },
    }


@pytest.mark.parametrize(
    "scenario",
    [
        "pass",
        "failed",
        "blocked",
        "other thread",
        "other turn",
        "other plugin",
        "other hook",
        "other call",
        "no command",
        "file change",
        "other completion",
        "failed command",
        "missing id",
        "no event",
    ],
)
def test_live_events_are_required(tmp_path: Path, scenario: str) -> None:
    pre = event(tmp_path, "preToolUse")
    post = event(tmp_path, "postToolUse")
    if scenario in ("failed", "blocked"):
        post = event(tmp_path, "postToolUse", scenario)
    if scenario == "other thread":
        post = event(tmp_path, "postToolUse", thread="unrelated")
    if scenario == "other turn":
        post = event(tmp_path, "postToolUse", turn="unrelated")
    if scenario == "other plugin":
        post = event(tmp_path / "other", "postToolUse")
    if scenario == "other hook":
        post["params"]["run"]["displayOrder"] = 5
    items = command_items()
    if scenario == "other call":
        post = event(tmp_path, "postToolUse", call="exec-456")
    if scenario == "missing id":
        del pre["params"]["run"]["id"]
    if scenario == "no command":
        items = []
    if scenario == "file change":
        items = command_items("fileChange")
    if scenario == "failed command":
        items[1]["params"]["item"]["status"] = "failed"
    if scenario == "other completion":
        items = command_items(completed_id="exec-456")
    messages = iter([event(tmp_path, "postToolUse"), pre, *items, post] if scenario != "no event" else [])

    def receive(deadline: float) -> dict:
        msg = next(messages, None)
        if msg is None:
            raise TimeoutError()
        return msg

    args = (receive, "current", tmp_path, {"preToolUse": 4, "postToolUse": 6})
    if scenario == "pass":
        update.wait_for_hooks(*args)
    else:
        with pytest.raises(update.Refused, match="Live"):
            update.wait_for_hooks(*args)


def test_reload_bound_to_matching_server_and_config(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    raw = f'[plugins."{update.PLUGIN}"]\nenabled=true\n[hooks.state."{KEY}"]\ntrusted_hash="{COMMAND}"\ntrusted_content_hash="{NEW}"\n'
    config.write_text(raw)
    expected = tomllib.loads(raw)
    calls = []
    user = {"name": {"type": "user", "file": str(config)}, "config": expected, "version": "version"}

    def rpc(method: str, params: dict) -> dict:
        if method == "config/read":
            return {"layers": [user]}
        calls.append((method, params))
        return {"status": "ok", "filePath": str(config)}

    update.reload_config(rpc, tmp_path, expected)
    assert calls == [("config/batchWrite", {"edits": [], "expectedVersion": "version", "reloadUserConfig": True})]
    user["name"]["file"] = str(tmp_path / "other")
    with pytest.raises(update.Refused):
        update.reload_config(rpc, tmp_path, expected)
    user["name"]["file"] = str(config)
    config.write_text(raw.replace("true", "false"))
    with pytest.raises(update.Refused):
        update.reload_config(rpc, tmp_path, expected)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "scenario", ["success", "outside", "wrong version", "not loaded", "reload failed", "live failed"]
)
def test_running_daemon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str, capsys: pytest.CaptureFixture
) -> None:
    root = update.cache(tmp_path) / "0.6.11"
    hooks = {}
    for name, order in (("preToolUse", 4), ("postToolUse", 6)):
        key = update.PREFIX + ("pre_tool_use" if order == 4 else "post_tool_use") + ":0:0"
        hooks[key] = hook(root) | {
            "key": key,
            "eventName": name,
            "matcher": "^(Bash|Edit)$",
            "displayOrder": order,
            "trustStatus": "trusted",
        }
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'[plugins."{update.PLUGIN}"]\nenabled=true\n[hooks.state]\n')
    config = tomllib.loads(cfg.read_text())
    if scenario == "outside":
        monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    else:
        monkeypatch.setenv("CODEX_THREAD_ID", "current")
    calls = []

    def rpc(method: str, params: dict) -> dict:
        calls.append(method)
        if method == "config/read":
            return {"layers": [{"name": {"type": "user", "file": str(cfg)}, "config": config, "version": "observed"}]}
        if method == "config/batchWrite":
            assert params == {"edits": [], "expectedVersion": "observed", "reloadUserConfig": True}
            return {"filePath": str(cfg), "status": "problem" if scenario == "reload failed" else "ok"}
        if method == "thread/loaded/list":
            return {"data": [] if scenario == "not loaded" else ["current"]}
        if method == "thread/resume":
            assert params == {"threadId": "current", "excludeTurns": True}
            return {"thread": {"id": "current"}}
        assert method == "hooks/list"
        rows = [h.copy() for h in hooks.values()]
        if "threadId" in params:
            for h in rows:
                h["currentHash"] = COMMAND
        elif scenario == "wrong version":
            rows[0]["currentHash"] = COMMAND + "/" + OLD
        return {"data": [{"cwd": str(tmp_path), "errors": [], "hooks": rows}]}

    events = iter(
        [
            event(root, "preToolUse"),
            *command_items(),
            event(root, "postToolUse", "failed" if scenario == "live failed" else "completed"),
        ]
    )
    args = (rpc, lambda deadline: next(events), tmp_path, root, hooks, config)
    if scenario in ("success", "outside"):
        update.verify_daemon(*args)
    else:
        with pytest.raises(update.Refused):
            update.verify_daemon(*args)
    assert calls[:2] == ["config/read", "config/batchWrite"]
    assert ("thread/resume" in calls) == (scenario in ("success", "live failed"))
    assert ("PostToolUse completed" in capsys.readouterr().out) == (scenario == "success")


@pytest.mark.parametrize("mode", ["diagnostic", "update"])
@pytest.mark.parametrize("legacy", ["no baseline", "combined", "other plugin"])
def test_stop_before_codex_migrates_trust(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy: str, mode: str
) -> None:
    cfg = tmp_path / "config.toml"
    raw = f'[plugins."{update.PLUGIN}"]\nenabled=true\n[hooks.state."{KEY}"]\ntrusted_hash="{COMMAND}"\n'
    if legacy != "no baseline":
        raw += f'trusted_content_hash="{NEW}"\n[hooks.state."other@market:hooks/hooks.json:stop:0:0"]\n'
        if legacy == "combined":
            raw += f'trusted_hash="{COMMAND}/{NEW}"\ntrusted_content_hash="{OLD}"\n'
        else:
            raw += f'trusted_hash="{COMMAND}"\n'
    cfg.write_text(raw)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(update.sys, "argv", ["test"] + ([] if mode == "diagnostic" else ["--approve-commit", "a" * 40]))
    monkeypatch.setattr(update, "read_hooks", lambda *_: pytest.fail("Codex can migrate this approval on discovery"))
    assert update.main() == 1
    assert cfg.read_text() == raw


def test_reject_combined_hash_before_reload(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text(
        f'[plugins."{update.PLUGIN}"]\nenabled=true\n[hooks.state."other"]\ntrusted_hash="{COMMAND}/{OLD}"\n'
    )
    original = tomllib.loads(config.read_text())

    def rpc(method: str, params: dict) -> dict:
        assert method == "config/read"
        return {"layers": [{"name": {"type": "user", "file": str(config)}, "config": original, "version": "v"}]}

    with pytest.raises(update.Refused):
        update.reload_config(rpc, tmp_path, original)


def test_no_socket_in_chat_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEX_THREAD_ID", "active")
    with pytest.raises(update.Refused):
        update.refresh_daemon(tmp_path, tmp_path, {}, {})


def test_rpc_eof_names_operation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from io import StringIO
    from unittest.mock import MagicMock

    server = MagicMock()
    child = server.return_value.__enter__.return_value
    child.stdout = StringIO('{"id":1,"result":{}}\n')
    child.stdin = StringIO()
    monkeypatch.setattr(subprocess, "Popen", server)
    with pytest.raises(update.Refused, match="hooks/list"), update.server(tmp_path) as rpc:
        rpc("hooks/list", {})


@pytest.mark.parametrize("name", ["README.md", "README.ru.md"])
def test_readmes_cover_live_verification(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    section = text[text.index("scripts/update_codex.py") :].split("\n## ", 1)[0]
    assert (
        "uv run --isolated --no-config --no-project --with websockets==15.0.1 python -I scripts/update_codex.py --approve-commit FULL_ID"
        in section
    )
    expected = (
        ("same completed shell command", "In a chat a missing socket is an error", "even if the plugin entry is gone")
        if name == "README.md"
        else (
            "\u043a \u043e\u0434\u043d\u043e\u0439 \u0437\u0430\u0432\u0435\u0440\u0448\u0451\u043d\u043d\u043e\u0439 shell-\u043a\u043e\u043c\u0430\u043d\u0434\u0435",
            "\u0412 \u0447\u0430\u0442\u0435 \u043e\u0442\u0441\u0443\u0442\u0441\u0442\u0432\u0438\u0435 \u0441\u043e\u043a\u0435\u0442\u0430 \u0441\u0447\u0438\u0442\u0430\u0435\u0442\u0441\u044f \u043e\u0448\u0438\u0431\u043a\u043e\u0439",
            "\u0434\u0430\u0436\u0435 \u0435\u0441\u043b\u0438 \u0437\u0430\u043f\u0438\u0441\u0438 \u043f\u043b\u0430\u0433\u0438\u043d\u0430 \u0443\u0436\u0435 \u043d\u0435\u0442",
        )
    )
    for detail in (
        *expected,
        "CODEX_THREAD_ID",
        "PreToolUse",
        "PostToolUse",
        "git status --short",
        "45",
        "Waiting for a shell tool",
    ):
        assert detail in section


def test_no_silent_skip_if_socket_disappears(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    with pytest.raises(update.Refused, match="daemon unavailable"):
        update.refresh_daemon(tmp_path, tmp_path, {}, {}, was_running=True)
    update.refresh_daemon(tmp_path, tmp_path, {}, {}, was_running=False)
    assert "Live hooks not checked" in capsys.readouterr().out


def test_inactive_legacy_approval_does_not_block_except_combined_hash() -> None:
    state = {"trusted_hash": COMMAND}
    config = {"plugins": {"other@market": {"enabled": False}}, "hooks": {"state": {"other@market:hook": state}}}
    update.reject_legacy(config)
    state["trusted_hash"] = COMMAND + "/" + NEW
    with pytest.raises(update.Refused):
        update.reject_legacy(config)


def test_missing_socket_in_chat_stops_before_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = f'[plugins."{update.PLUGIN}"]\nenabled=true\n[hooks.state."{KEY}"]\ntrusted_hash="{COMMAND}"\ntrusted_content_hash="{OLD}"\n'.encode()
    (tmp_path / "config.toml").write_bytes(raw)
    monkeypatch.setenv("CODEX_THREAD_ID", "active")
    monkeypatch.setattr(update, "snapshot", lambda *_: pytest.fail("should stop before snapshot or installation"))
    with pytest.raises(update.Refused, match="daemon unavailable"):
        update.update(tmp_path, "a" * 40, tmp_path / "work", tmp_path / "old", {KEY: hook(tmp_path, OLD)}, raw)
    assert not (tmp_path / "backups").exists()


def test_orphaned_legacy_approval_is_checked() -> None:
    update.reject_legacy({"plugins": {"other@market": {"enabled": True}}})
    with pytest.raises(update.Refused, match="Legacy plugin approvals"):
        update.reject_legacy({"hooks": {"state": {"other@market:hook": {"trusted_hash": COMMAND}}}})
