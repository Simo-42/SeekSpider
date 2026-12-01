"""Run authenticated analysis providers on the WSL host, outside the dashboard container."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time

from analysis_provider import (
    AGY_MODEL, CODEX_EFFORT, CODEX_MODEL, CODEX_ONLY, DEFAULT_PROVIDER, MAX_DESCRIPTION,
    PROVIDER_CHOICES, PROVIDER_LABELS, QUOTE_SCHEMA,
    REQUEST_TIMEOUT, analysis_prompt, mailbox, verified_quotes, write_json,
)

HOME = Path.home()
AGY_AUTH_FILES = (
    ".config/antigravity/credential-user-scope",
    ".gemini/antigravity-cli/antigravity-oauth-token",
)
REQUEST_NAME = re.compile(r"[a-f0-9]{32}\.request\.json")


def cli(name: str) -> str:
    installed = HOME / ".local/bin" / name
    if os.access(installed, os.X_OK):
        return str(installed)
    executable = shutil.which(name)
    if executable is None:
        raise FileNotFoundError(name)
    return executable


def run_command(command, directory, *, prompt=None, timeout):
    with subprocess.Popen(command, cwd=directory, text=True, encoding="utf-8",
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          start_new_session=True, env={**os.environ, "PATH": f"{HOME}/.local/bin:{os.environ.get('PATH', '')}"}) as process:
        try:
            stdout, _ = process.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise
        if process.returncode:
            raise ValueError(f"Code CLI {process.returncode}")
        return stdout


def run_codex(prompt: str, directory: Path) -> dict:
    schema = directory / "schema.json"
    schema.write_text(json.dumps(QUOTE_SCHEMA), encoding="utf-8")
    output = directory / "answer.json"
    command = [
        cli("codex"), "-a", "never", "exec", "--ignore-user-config", "--ephemeral",
        "--disable", "shell_tool", "--disable", "plugins", "--disable", "multi_agent",
        "-m", CODEX_MODEL, "-c", f'model_reasoning_effort="{CODEX_EFFORT}"',
        "-c", 'web_search="disabled"', "-s", "read-only", "--skip-git-repo-check",
        "--output-schema", str(schema), "-o", str(output), "-",
    ]
    run_command(command, directory, prompt=prompt, timeout=43)
    return json.loads(output.read_text(encoding="utf-8"))


def run_antigravity(prompt: str, directory: Path) -> dict:
    private = directory / "private"
    for relative in AGY_AUTH_FILES:
        destination = private / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HOME / relative, destination)
    # No host workspace, profile, shell, Windows mounts or user MCP configuration.
    # Only the agent executable and libraries are visible besides its isolated auth store.
    command = [
        cli("bwrap"), "--unshare-all", "--share-net", "--die-with-parent",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
        "--ro-bind", "/usr/lib", "/usr/lib", "--ro-bind", "/usr/lib64", "/usr/lib64",
        "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--ro-bind", "/etc/ssl", "/etc/ssl", "--ro-bind", "/etc/hosts", "/etc/hosts",
        "--ro-bind", str(Path("/etc/resolv.conf").resolve()), "/etc/resolv.conf",
        "--ro-bind", cli("agy"), "/app/agy", "--bind", str(private), "/private",
        "--dir", "/work", "--chdir", "/work", "--clearenv",
        "--setenv", "HOME", "/private", "--setenv", "PATH", "/empty",
        "--setenv", "LANG", "C.UTF-8",
        "/app/agy", "--mode", "plan", "--model", AGY_MODEL,
        "--print-timeout", "58s", "--output-format", "json",
        "--json-schema", json.dumps(QUOTE_SCHEMA), "--print", prompt,
    ]
    envelope = json.loads(run_command(command, directory, timeout=62))
    if isinstance(envelope.get("structured_output"), dict):
        return envelope["structured_output"]
    answer = envelope.get("response")
    if isinstance(answer, str):
        answer = re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$", "", answer.strip())
        return json.loads(answer)
    return answer


def run_extraction(description: str, preferred: str, cooldown=None) -> dict:
    providers = {"codex": run_codex, "antigravity": run_antigravity}
    if preferred == CODEX_ONLY:
        order = [DEFAULT_PROVIDER]
    else:
        order = [preferred, *(provider for provider in providers if provider != preferred)]
    cooldown = {} if cooldown is None else cooldown
    for provider in order:
        if cooldown.get(provider, 0) > time.monotonic():
            continue
        try:
            with tempfile.TemporaryDirectory(prefix="seekspider-analysis-") as directory:
                parsed = providers[provider](analysis_prompt(description), Path(directory))
            submitted = parsed["requirements"]
            quotes = verified_quotes(description, submitted)
            if submitted and not quotes:
                raise ValueError("Aucun extrait vérifiable")
            return {"provider": provider, "requirements": quotes}
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            cooldown[provider] = time.monotonic() + 90
            print(f"{PROVIDER_LABELS[provider]} indisponible ({type(error).__name__})", flush=True)
    return {}


def process_request(path: Path, cooldown: dict):
    try:
        if path.stat().st_size > 200_000 or time.time() - path.stat().st_mtime > REQUEST_TIMEOUT:
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        preferred, description = data["provider"], data["description"]
        if preferred not in PROVIDER_CHOICES or not isinstance(description, str) or not description:
            return
        result = run_extraction(description[:MAX_DESCRIPTION], preferred, cooldown)
        if path.exists():
            write_json(path.with_name(path.name.replace(".request.", ".response.")), result)
    except (OSError, ValueError, KeyError, TypeError):
        return
    finally:
        path.unlink(missing_ok=True)


def serve(directory: Path):
    root = mailbox(directory)
    root.mkdir(parents=True, exist_ok=True)
    heartbeat = root / "heartbeat"
    with (root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for response in root.glob("*.response.json"):
            response.unlink(missing_ok=True)
        cooldown = {}
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                active = None
                while True:
                    heartbeat.touch()
                    if active is None or active.done():
                        if active is not None:
                            active.result()
                        request = next((p for p in root.glob("*.request.json")
                                        if REQUEST_NAME.fullmatch(p.name)), None)
                        active = pool.submit(process_request, request, cooldown) if request else None
                    for response in root.glob("*.response.json"):
                        try:
                            if time.time() - response.stat().st_mtime > REQUEST_TIMEOUT:
                                response.unlink(missing_ok=True)
                        except FileNotFoundError:
                            pass
                    time.sleep(1)
        finally:
            heartbeat.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path(__file__).parent / "data")
    parser.add_argument("--check", choices=PROVIDER_LABELS)
    args = parser.parse_args()
    if args.check:
        description = "Cloud Engineer. Applicants need two years of experience operating AWS and Terraform. Kubernetes is desirable."
        result = run_extraction(description, args.check)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("provider") == args.check and result.get("requirements") else 1
    serve(args.data_dir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
