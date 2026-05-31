from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


POS_RE = re.compile(r"BotC pos=\(([-0-9.eE]+), ([-0-9.eE]+), ([-0-9.eE]+)\)")
SYNC_POS_RE = re.compile(r"server position sync .*?position=\(([-0-9.eE]+), ([-0-9.eE]+), ([-0-9.eE]+)\)")
MOVE_POS_RE = re.compile(r"movement debug task=.*?bot_pos=\(([-0-9.eE]+), ([-0-9.eE]+), ([-0-9.eE]+)\)")
FOLLOW_ENTITY_RE = re.compile(r"follow resolved player=.*?entity_id=([0-9]+)")


@dataclass
class CommandResult:
    command: str
    sent_at: float
    status: str
    observed: str = ""
    error: str = ""
    duration_s: float = 0.0


@dataclass
class RunResult:
    log_dir: str
    botc_command: list[str]
    username: str
    target_username: str
    started_at: float
    ended_at: float | None = None
    commands: list[CommandResult] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    positions: list[tuple[float, float, float]] = field(default_factory=list)
    target_entity_id: int | None = None
    initial_position: tuple[float, float, float] | None = None
    step_target: tuple[float, float, float] | None = None
    step_final_position: tuple[float, float, float] | None = None
    botc_exit_code: int | None = None


class LogBuffer:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.lines: list[str] = []
        self.lock = threading.Lock()

    def append(self, line: str) -> None:
        with self.lock:
            self.lines.append(line.rstrip("\n"))

    def snapshot(self) -> str:
        with self.lock:
            return "\n".join(self.lines)

    def find_since(self, start: int, pattern: str) -> tuple[int, str] | None:
        regex = re.compile(pattern)
        with self.lock:
            for idx, line in enumerate(self.lines[start:], start=start):
                if regex.search(line):
                    return idx + 1, line
        return None

    def line_count(self) -> int:
        with self.lock:
            return len(self.lines)


def timestamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def log_driver(driver_log: Path, result: RunResult, message: str) -> None:
    line = f"{timestamp()} {message}"
    result.events.append(line)
    with driver_log.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line, flush=True)


def start_reader(proc: subprocess.Popen[str], buffer: LogBuffer) -> threading.Thread:
    def run() -> None:
        assert proc.stdout is not None
        with buffer.path.open("a", encoding="utf-8") as fh:
            for line in proc.stdout:
                fh.write(line)
                fh.flush()
                buffer.append(line)

    thread = threading.Thread(target=run, name="botc-log-reader", daemon=True)
    thread.start()
    return thread


def wait_for(buffer: LogBuffer, pattern: str, timeout: float, *, start: int = 0) -> str | None:
    deadline = time.monotonic() + timeout
    cursor = start
    while time.monotonic() < deadline:
        found = buffer.find_since(cursor, pattern)
        if found is not None:
            return found[1]
        time.sleep(0.05)
    return None


def parse_position_from_line(line: str | None) -> tuple[float, float, float] | None:
    if line is None:
        return None
    for regex in (POS_RE, SYNC_POS_RE, MOVE_POS_RE):
        match = regex.search(line)
        if match:
            return tuple(float(part) for part in match.groups())
    return None


def send_command(
    proc: subprocess.Popen[str],
    buffer: LogBuffer,
    result: RunResult,
    driver_log: Path,
    command: str,
    *,
    timeout: float = 8.0,
    expect_result: bool = True,
) -> CommandResult:
    started = time.time()
    start_line = buffer.line_count()
    log_driver(driver_log, result, f"SEND {command}")
    assert proc.stdin is not None
    proc.stdin.write(command + "\n")
    proc.stdin.flush()
    kind = command.split(maxsplit=1)[0].lower()
    observed = ""
    status = "pass"
    error = ""
    if expect_result:
        line = wait_for(buffer, rf"console command {re.escape(kind)} result:", timeout, start=start_line)
        if line is None:
            status = "fail"
            error = f"timed out waiting for console result for {kind}"
        else:
            observed = line
            if " failed:" in line or "ERROR " in line:
                status = "fail"
    cmd_result = CommandResult(
        command=command,
        sent_at=started,
        status=status,
        observed=observed,
        error=error,
        duration_s=time.time() - started,
    )
    result.commands.append(cmd_result)
    return cmd_result


class TargetClient:
    def __init__(self, host: str, port: int, username: str, driver_log: Path, result: RunResult) -> None:
        from pymcclient import MinecraftClient

        self.client = MinecraftClient(host, port, timeout=1.0)
        self.username = username
        self.driver_log = driver_log
        self.result = result
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.error: str = ""

    def start(self) -> bool:
        try:
            self.client.connect(self.username)
        except Exception as exc:  # noqa: BLE001 - integration harness records raw failure.
            self.error = repr(exc)
            log_driver(self.driver_log, self.result, f"TARGET_CONNECT_FAIL {self.error}")
            return False
        log_driver(self.driver_log, self.result, f"TARGET_CONNECTED pos={self.client.position}")
        self.thread = threading.Thread(target=self._poll_loop, name="target-client-poll", daemon=True)
        self.thread.start()
        return True

    def _poll_loop(self) -> None:
        while not self.stop.is_set():
            try:
                self.client.poll()
            except TimeoutError:
                continue
            except Exception as exc:  # noqa: BLE001 - integration harness records raw failure.
                self.error = repr(exc)
                log_driver(self.driver_log, self.result, f"TARGET_POLL_FAIL {self.error}")
                return

    def move_relative(self, dx: float, dz: float) -> None:
        pos = self.client.position
        if pos is None:
            return
        try:
            self.client.move_to(pos[0] + dx, pos[1], pos[2] + dz)
            log_driver(self.driver_log, self.result, f"TARGET_MOVE pos={self.client.position}")
        except Exception as exc:  # noqa: BLE001
            self.error = repr(exc)
            log_driver(self.driver_log, self.result, f"TARGET_MOVE_FAIL {self.error}")

    def close(self) -> None:
        self.stop.set()
        try:
            self.client.command("logout")
        except Exception:
            pass
        try:
            self.client.close()
        except Exception:
            pass


def parse_last_status_position(result: RunResult) -> tuple[float, float, float] | None:
    for command in reversed(result.commands):
        match = POS_RE.search(command.observed)
        if match:
            return tuple(float(part) for part in match.groups())
    return None


def collect_movement_positions(buffer: LogBuffer, result: RunResult) -> None:
    for match in MOVE_POS_RE.finditer(buffer.snapshot()):
        result.positions.append(tuple(float(part) for part in match.groups()))


def command_matrix(args: argparse.Namespace, log_dir: Path, result: RunResult) -> int:
    driver_log = log_dir / "driver.log"
    botc_log = log_dir / "botc.log"
    buffer = LogBuffer(botc_log)
    env = os.environ.copy()
    env["PYTHONPATH"] = args.pythonpath
    botc_cmd = [
        sys.executable,
        "-u",
        "-m",
        "botc",
        "--entry-flow",
        "direct",
        "--host",
        args.host,
        "--port",
        str(args.port),
        "--username",
        args.username,
        "--once",
        "--log-level",
        "DEBUG",
        "--timeout",
        "10",
        "--poll-timeout",
        "0.10",
    ]
    result.botc_command = botc_cmd

    target: TargetClient | None = None
    target_started = False
    try:
        target = TargetClient(args.host, args.port, args.target_username, driver_log, result)
        target_started = target.start()

        log_driver(driver_log, result, "BOTC_START " + " ".join(botc_cmd))
        proc = subprocess.Popen(
            botc_cmd,
            cwd=args.workspace,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        start_reader(proc, buffer)

        line = wait_for(buffer, r"entry flow complete; listening", 25.0)
        if line is None:
            log_driver(driver_log, result, "BOTC_ENTRY_TIMEOUT")
            result.botc_exit_code = proc.poll()
            return 2
        log_driver(driver_log, result, "BOTC_ENTRY_OK")
        sync_line = wait_for(buffer, r"server position sync .*position=\(", 8.0)
        result.initial_position = parse_position_from_line(sync_line)
        if result.initial_position is None:
            movement_line = wait_for(buffer, r"movement debug task=.*bot_pos=\(", 4.0)
            result.initial_position = parse_position_from_line(movement_line)
        log_driver(driver_log, result, f"INITIAL_POSITION {result.initial_position}")

        send_command(proc, buffer, result, driver_log, "debug on")
        send_command(proc, buffer, result, driver_log, "show_logs on")
        send_command(proc, buffer, result, driver_log, "status")
        result.initial_position = parse_last_status_position(result) or result.initial_position

        send_command(proc, buffer, result, driver_log, "list")
        send_command(proc, buffer, result, driver_log, "inventory_items")
        send_command(proc, buffer, result, driver_log, "slot 0")
        send_command(proc, buffer, result, driver_log, "use")

        send_command(proc, buffer, result, driver_log, f"command give {args.username} minecraft:diamond_helmet 1")
        time.sleep(1.0)
        send_command(proc, buffer, result, driver_log, "inventory_items")
        send_command(proc, buffer, result, driver_log, "wear_armor minecraft:diamond_helmet helmet")

        if result.initial_position is not None:
            x, y, z = result.initial_position
            flat_target = (x + 1.0, y, z)
            send_command(proc, buffer, result, driver_log, f"goto {flat_target[0]:.3f} {flat_target[1]:.3f} {flat_target[2]:.3f} 0.55")
            time.sleep(4.0)
            send_command(proc, buffer, result, driver_log, "status")
            send_command(proc, buffer, result, driver_log, "stop")

            floor_y = math.floor(y)
            step_x = math.floor(x) + 2
            step_z = math.floor(z)
            result.step_target = (step_x + 0.5, float(floor_y + 1), step_z + 0.5)
            send_command(proc, buffer, result, driver_log, f"command setblock {step_x} {floor_y} {step_z} minecraft:stone")
            send_command(proc, buffer, result, driver_log, f"command setblock {step_x} {floor_y + 1} {step_z} minecraft:air")
            send_command(proc, buffer, result, driver_log, f"command setblock {step_x} {floor_y + 2} {step_z} minecraft:air")
            time.sleep(1.0)
            send_command(
                proc,
                buffer,
                result,
                driver_log,
                f"goto {result.step_target[0]:.3f} {result.step_target[1]:.3f} {result.step_target[2]:.3f} 0.45",
            )
            time.sleep(10.0)
            send_command(proc, buffer, result, driver_log, "status")
            result.step_final_position = parse_last_status_position(result)
            send_command(proc, buffer, result, driver_log, "stop")

        if target_started:
            send_command(proc, buffer, result, driver_log, f"follow {args.target_username} 2.0")
            follow_line = wait_for(buffer, r"follow resolved player=.*entity_id=", 14.0)
            if follow_line:
                entity_match = FOLLOW_ENTITY_RE.search(follow_line)
                if entity_match:
                    result.target_entity_id = int(entity_match.group(1))
                    log_driver(driver_log, result, f"FOLLOW_ENTITY_ID {result.target_entity_id}")
            target.move_relative(1.0, 0.0)
            time.sleep(4.0)
            send_command(proc, buffer, result, driver_log, "stop")

            if result.target_entity_id is not None:
                send_command(proc, buffer, result, driver_log, f"follow_entity {result.target_entity_id} 2.0")
                wait_for(buffer, rf"follow_entity resolved id={result.target_entity_id}", 6.0)
                time.sleep(3.0)
                send_command(proc, buffer, result, driver_log, "stop")
            else:
                cr = CommandResult(
                    command="follow_entity <target-id>",
                    sent_at=time.time(),
                    status="fail",
                    error="could not resolve target entity id from follow debug log",
                )
                result.commands.append(cr)
        else:
            result.commands.append(
                CommandResult(
                    command="follow/follow_entity target setup",
                    sent_at=time.time(),
                    status="fail",
                    error="target client could not connect",
                )
            )

        send_command(proc, buffer, result, driver_log, f"pve {args.target_username}")
        time.sleep(2.0)
        send_command(proc, buffer, result, driver_log, "stop")
        send_command(proc, buffer, result, driver_log, f"cpvp {args.target_username}")
        time.sleep(2.0)
        send_command(proc, buffer, result, driver_log, "stop")

        child_name = args.child_username
        send_command(proc, buffer, result, driver_log, f"create_bot {child_name} Owner")
        wait_for(buffer, rf"child bot {re.escape(child_name)} entry flow complete|{re.escape(child_name)}: ready", 20.0)
        send_command(proc, buffer, result, driver_log, f"squad create sq{args.suffix} {child_name}")
        send_command(proc, buffer, result, driver_log, f"squad status sq{args.suffix}")
        send_command(proc, buffer, result, driver_log, f"squad pve sq{args.suffix} guard:{args.username} radius:8")
        time.sleep(2.0)
        send_command(proc, buffer, result, driver_log, f"squad stop sq{args.suffix}")
        send_command(proc, buffer, result, driver_log, f"squad disband sq{args.suffix}")
        send_command(proc, buffer, result, driver_log, "spuad status typo", timeout=2.0, expect_result=False)
        typo_line = wait_for(buffer, r"unknown console command 'spuad status typo'", 2.0)
        result.commands[-1].status = "pass" if typo_line else "fail"
        result.commands[-1].observed = typo_line or ""
        result.commands[-1].error = "" if typo_line else "typo command was not explicitly rejected in logs"

        send_command(proc, buffer, result, driver_log, "shutdown", expect_result=False)
        try:
            result.botc_exit_code = proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            log_driver(driver_log, result, "BOTC_SHUTDOWN_TIMEOUT_TERMINATE")
            proc.terminate()
            try:
                result.botc_exit_code = proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                result.botc_exit_code = proc.wait(timeout=5.0)

        collect_movement_positions(buffer, result)
        return 0
    finally:
        if target is not None:
            target.close()
        result.ended_at = time.time()
        collect_movement_positions(buffer, result)
        (log_dir / "result.json").write_text(
            json.dumps(asdict(result), ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", default="/Users/wuzhixiang/mccl")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=25566)
    parser.add_argument("--pythonpath", default="pymcclient/src:runs/botc/src")
    args = parser.parse_args()
    suffix = str(int(time.time()))[-5:]
    args.suffix = suffix
    args.username = f"BotCD{suffix}"
    args.target_username = f"BotCT{suffix}"
    args.child_username = f"BotCS{suffix}"
    log_dir = Path(args.workspace) / "runs" / "botc" / "tmp" / f"direct_integration_{time.strftime('%Y%m%d_%H%M%S')}_{suffix}"
    log_dir.mkdir(parents=True, exist_ok=True)
    result = RunResult(
        log_dir=str(log_dir),
        botc_command=[],
        username=args.username,
        target_username=args.target_username,
        started_at=time.time(),
    )
    rc = command_matrix(args, log_dir, result)
    print(f"RESULT_JSON={log_dir / 'result.json'}", flush=True)
    print(f"BOTC_LOG={log_dir / 'botc.log'}", flush=True)
    print(f"DRIVER_LOG={log_dir / 'driver.log'}", flush=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
