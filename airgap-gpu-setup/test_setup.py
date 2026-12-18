import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent
STAGES = tuple(ROOT / "setup" / name for name in (
    "1-preflight.sh", "2-docker.sh", "3-gpu.sh", "4-ai-stack.sh", "5-offline-check.sh",
))
OFFLINE_READY = "必要な資材はすべてそろっています。外部ネットワークから切り離せます。"
FAKE = r'''
import json
import os
import sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
state_path = Path(os.environ["FAKE_STATE"])
state = json.loads(state_path.read_text())
with Path(os.environ["FAKE_LOG"]).open("a") as log:
    log.write(json.dumps([name, *args]) + "\n")

if name == "dpkg-query":
    version = state["packages"].get(args[-1])
    if version is None:
        sys.exit(1)
    print(f"installed {version}", end="")
elif name == "apt-get":
    for spec in args[args.index("--") + 1:]:
        package, _, version = spec.partition("=")
        state["packages"][package] = version or "1"
elif name == "id" and args[0] == "-nG":
    print("operator docker" if state["member"] else "operator")
elif name == "getent":
    sys.exit(0 if state["group"] else 1)
elif name == "groupadd":
    state["group"] = True
elif name == "usermod":
    state["member"] = True
elif name == "systemctl":
    state["docker_enabled"] = True
elif name == "nvidia-ctk":
    state["runtime"] = True
elif name == "nvidia-smi":
    print("GPU 0: 架空のGPU")
elif name == "lsb_release":
    print("Ubuntu" if args == ["-is"] else "24.04")
elif name == "df":
    print("Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/demo 128000000 1000 127999000 1% /")
elif name == "docker":
    if args[:2] == ["image", "inspect"]:
        sys.exit(0 if args[-1] in state["images"] else 1)
    if args[0] == "info":
        print('{"nvidia":{}}' if state["runtime"] else '{"runc":{}}')
    elif args[0] == "run":
        if not state["runtime"]:
            sys.exit(1)
        print("GPU 0: 架空のGPU")
    elif args[:2] == ["network", "inspect"]:
        if not state["network"]:
            sys.exit(1)
        print("bridge")
    elif args[:2] == ["network", "create"]:
        state["network"] = True
    elif args[0] == "compose" and "-p" in args:
        project = args[args.index("-p") + 1]
        command = args[args.index("-f") + 2:]
        if command == ["config", "--images"]:
            print(state["projects"][project])
        elif command[:1] == ["up"]:
            if project not in state["running"]:
                state["running"].append(project)
        elif "show" in command:
            sys.exit(0 if command[-1] in state["models"] else 1)
    elif args[0] == "save":
        Path(args[args.index("-o") + 1]).write_bytes(b"fake image archive")
    elif args[0] == "load":
        state["loads"] += 1
elif name == "python3":
    sys.exit(9)

state_path.write_text(json.dumps(state))
'''


@pytest.fixture
def machine(tmp_path: Path) -> tuple[Path, dict[str, str], dict]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("docker", "dpkg-query", "apt-get", "nvidia-smi", "nvidia-ctk", "systemctl",
                 "id", "getent", "groupadd", "usermod", "lsb_release", "df"):
        command = bin_dir / name
        command.write_text(f"#!{sys.executable}\n{FAKE}", encoding="utf-8")
        command.chmod(0o755)
    projects = {
        "airgap-ollama": "offline/ollama:1",
        "airgap-dify": "offline/dify:1",
    }
    images = [*projects.values(), "offline/gpu:1"]
    packages = ["docker-ce=1", "docker-ce-cli", "containerd.io", "docker-compose-plugin",
                "nvidia-container-toolkit"]
    manifest = tmp_path / "manifest.txt"
    manifest.write_text("\n".join([*(f"image {image}" for image in images), "model demo:1",
                                   "model demo:2", *(f"apt {spec}" for spec in packages)]),
                        encoding="utf-8")
    env = {**os.environ, "DRY_RUN": "0", "MANIFEST": str(manifest), "SETUP_USER": "operator",
           "GPU_TEST_IMAGE": "offline/gpu:1", "OLLAMA_IMAGE": "offline/ollama:1",
           "DIFY_COMPOSE": str(tmp_path / "dify.yaml"), "SHARED_NETWORK": "airgap-test",
           "FAKE_LOG": str(tmp_path / "calls"), "FAKE_STATE": str(tmp_path / "state"),
           "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    state = {"network": False, "group": False, "member": False, "runtime": False,
             "docker_enabled": False, "running": [], "packages": {}, "projects": projects,
             "images": images, "models": ["demo:1", "demo:2"], "loads": 0}
    save_state(env, state)
    return tmp_path, env, state


def save_state(env: dict[str, str], state: dict) -> None:
    Path(env["FAKE_STATE"]).write_text(json.dumps(state), encoding="utf-8")


def invoke(env: dict[str, str], script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(script), *args], cwd=ROOT, env=env, capture_output=True,
                          text=True, check=False)


def assert_ok(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stdout + result.stderr


def calls(env: dict[str, str]) -> list[list[str]]:
    return [json.loads(line) for line in Path(env["FAKE_LOG"]).read_text().splitlines()]


def test_dry_run_displays_commands_without_invoking_them(machine: tuple) -> None:
    path, env, _ = machine
    fake_python = path / "bin" / "python3"
    fake_python.write_text(f"#!{sys.executable}\n{FAKE}", encoding="utf-8")
    fake_python.chmod(0o755)
    env["DRY_RUN"] = "1"
    bundle = str(path / "bundle")
    commands = [(script, ()) for script in STAGES] + [
        (ROOT / "bundle/make-bundle.sh", (bundle,)), (ROOT / "bundle/load-bundle.sh", (bundle,))]
    for script, args in commands:
        result = invoke(env, script, *args)
        assert_ok(result)
        assert result.stdout.strip()
        assert OFFLINE_READY not in result.stdout
        if script.name == "5-offline-check.sh":
            assert result.stdout.splitlines()[-1] == "確認コマンドの表示のみです。切り離しの可否は判定していません。"
    assert not Path(env["FAKE_LOG"]).exists()
    assert not Path(bundle).exists()


def test_offline_check_reports_all_missing_items_and_wrong_version(machine: tuple) -> None:
    _, env, state = machine
    state["images"] = []
    state["models"] = []
    state["packages"]["docker-ce"] = "2"
    save_state(env, state)
    result = invoke(env, ROOT / "setup/5-offline-check.sh")
    assert result.returncode == 1
    assert result.stderr.count("イメージ:") == 3
    assert result.stderr.count("Ollama モデル:") == 2
    assert result.stderr.count("apt パッケージ:") == 5
    assert "apt パッケージ: docker-ce=1" in result.stderr
    assert OFFLINE_READY not in result.stdout


def test_setup_twice_keeps_the_same_state_and_offline_check_passes(machine: tuple) -> None:
    _, env, _ = machine
    for script in STAGES:
        assert_ok(invoke(env, script))
    first_state = Path(env["FAKE_STATE"]).read_bytes()
    for script in STAGES:
        assert_ok(invoke(env, script))
    assert Path(env["FAKE_STATE"]).read_bytes() == first_state
    for command in ("groupadd", "usermod", "nvidia-ctk"):
        assert sum(call[0] == command for call in calls(env)) == 1
    assert sum(call[:3] == ["docker", "network", "create"] for call in calls(env)) == 1
    assert invoke(env, ROOT / "setup/5-offline-check.sh").stdout == f"{OFFLINE_READY}\n"


def test_bundle_is_checked_before_load(machine: tuple) -> None:
    path, env, _ = machine
    bundle = path / "bundle"
    assert_ok(invoke(env, ROOT / "bundle/make-bundle.sh", str(bundle)))
    archive = bundle / "images.tar"
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert (bundle / "SHA256SUMS").read_text() == f"{checksum}  images.tar\n"
    assert_ok(invoke(env, ROOT / "bundle/load-bundle.sh", str(bundle)))
    archive.write_bytes(b"damaged")
    result = invoke(env, ROOT / "bundle/load-bundle.sh", str(bundle))
    assert result.returncode != 0
    assert sum(call[:2] == ["docker", "load"] for call in calls(env)) == 1


def test_bundle_cannot_verify_a_different_file(machine: tuple) -> None:
    path, env, _ = machine
    (path / "images.tar").write_bytes(b"unverified")
    (path / "other.tar").write_bytes(b"verified")
    checksum = hashlib.sha256(b"verified").hexdigest()
    (path / "SHA256SUMS").write_text(f"{checksum}  other.tar\n", encoding="utf-8")
    assert invoke(env, ROOT / "bundle/load-bundle.sh", str(path)).returncode != 0
    assert not Path(env["FAKE_LOG"]).exists()
