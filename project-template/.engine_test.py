#!/usr/bin/env python3
from __future__ import annotations
import argparse
import contextlib
import csv
import difflib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
PROJECT = Path(__file__).resolve().parent
ENGINE = PROJECT / ".engine.py"
TESTS_DIRECTORY = PROJECT / "tests"
EXPORT_ROOT = PROJECT / ".export"
PACKAGE_DIRECTORY_NAME = "test"
IMPORT_CACHE_DIRECTORY = PROJECT / ".godot" / "imported"
SKIP_SOURCE_DIRECTORIES = {".git", ".godot", ".export", "node_modules"}
LOG_DIRECTORY = EXPORT_ROOT / f".test_{uuid.uuid4().hex}"
EXPORT_LOG_NAME = "export.log"
DEFAULT_TEST = "smoke"
MAX_TESTS = 32
TEST_CONFIG_DEFAULTS = {
    "jobs": "4",
}
TIER_ID_LABEL = "a 档（--id）"
TIER_CI_LABEL = "b 档（--ci）"
TIER_FULL_LABEL = "c 档（--full）"
FULL_DISABLED_HINT = "c 档（--full）只给定时任务用，开发自测请用 --id 或 --ci"
SKIPPED_EXIT_CODE = -1
TIMEOUT_EXIT_CODE = -2
TIMINGS_FILE_NAME = "timings.csv"
TIMEOUT_NOTICE = "测试超时，请精简测试项。禁止修改测试用时。"
BALANCE_NOTICE = "请合理规划测试项，使每个测试项耗时尽可能相同，以充分发挥并发优势"
LAUNCH_SPACING_SECONDS = 2.0
LOG_TAIL_LINES = 40
BOOT_TIMING_PATTERN = re.compile(r"TEST_TIMING boot_ms=(\d+)")
def export_preset_name() -> str:
    if sys.platform == "win32":
        return "Windows Desktop Test"
    if sys.platform == "darwin":
        return "macOS Desktop Test"
    return "Linux Desktop Test"
OFFENDING_PREFIXES = (
    "SCRIPT ERROR:",
    "ERROR:",
    "WARNING:",
    "USER WARNING:",
    "USER ERROR:",
)
WARNING_PREFIXES = ("WARNING:", "USER WARNING:")
def load_ignored_warning_pattern(
    config_path: Path = PROJECT / "project.godot",
) -> re.Pattern[str] | None:
    values: dict[str, str] = {"ignore_warning_pattern": ""}
    if config_path.is_file():
        in_section = False
        for raw_line in config_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.split(";", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                in_section = line[1:-1].strip() == "test"
                continue
            if not in_section or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    text = values.get("ignore_warning_pattern", "").strip()
    if not text:
        return None
    try:
        return re.compile(text)
    except re.error as error:
        print(
            f"WARNING：project.godot [test] ignore_warning_pattern 不是合法正则：{error}",
            file=sys.stderr,
        )
        return None
IGNORED_WARNING_PATTERN = load_ignored_warning_pattern()
def is_offending(line: str) -> bool:
    if (
        IGNORED_WARNING_PATTERN is not None
        and line.startswith(WARNING_PREFIXES)
        and IGNORED_WARNING_PATTERN.search(line)
    ):
        return False
    return line.startswith(OFFENDING_PREFIXES)
def quiet(call):
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stderr(buffer):
            return call()
    except Exception:
        sys.stderr.write(buffer.getvalue())
        raise
def print_text_tail(text: str, source: str = "", tail_lines: int = LOG_TAIL_LINES) -> None:
    lines = text.splitlines()
    if not lines:
        return
    if len(lines) > tail_lines:
        where = f"，完整日志见 {source}" if source else ""
        print(f"……仅显示最后 {tail_lines} 行{where}", file=sys.stderr)
        lines = lines[-tail_lines:]
    print("\n".join(lines), file=sys.stderr)
def print_log_tail(log_path: Path, tail_lines: int = LOG_TAIL_LINES) -> None:
    if log_path.is_file():
        text = log_path.read_text(encoding="utf-8", errors="replace")
        print_text_tail(text, str(log_path), tail_lines)
def discover_tests(include_underscored: bool = False) -> dict[str, str]:
    found: dict[str, str] = {}
    if not TESTS_DIRECTORY.is_dir():
        return found
    for path in sorted(TESTS_DIRECTORY.glob("*.gd")):
        if path.name.startswith("_") and not include_underscored:
            continue
        found[path.stem] = f"res://tests/{path.name}"
    return found
def merge_selection(args, tests: dict[str, str]) -> list[str]:
    ordered: list[str] = []
    for entry in args.ids or []:
        ordered.extend(part.strip() for part in entry.split(",") if part.strip())
    ordered.extend(name for name in tests if getattr(args, name))
    unique: list[str] = []
    for name in ordered:
        if name not in unique:
            unique.append(name)
    return unique
def report_unknown_tests(unknown: list[str], tests: dict[str, str]) -> None:
    for name in unknown:
        matches = difflib.get_close_matches(name, tests, n=3)
        hint = "；相近的：{}".format("、".join(matches)) if matches else ""
        print(f"没有这个测试 id：{name}{hint}", file=sys.stderr)
    print(
        f"测试共 {len(tests)} 项：--ci 跑 b 档、--full 跑 c 档、--id <名字>... 点名一批",
        file=sys.stderr,
    )
def load_test_jobs(engine_module) -> int:
    values = engine_module.read_config_section("test", TEST_CONFIG_DEFAULTS)
    try:
        jobs = int(values["jobs"])
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"project.godot [test] jobs 配置无效：{error}") from error
    if jobs < 1:
        raise RuntimeError("project.godot [test] jobs 至少是 1")
    return jobs
def main(argv: list[str] | None = None) -> int:
    engine_module = load_engine_module()
    configured_jobs = load_test_jobs(engine_module)
    raw_arguments = sys.argv[1:] if argv is None else list(argv)
    tests = discover_tests(include_underscored="--full" in raw_arguments)
    parser = argparse.ArgumentParser(description="导出 debug 包并跑三档测试")
    tier = parser.add_mutually_exclusive_group()
    tier.add_argument(
        "--ci",
        action="store_true",
        help=(
            f"b 档：tests/ 一层非 _ 开头的全部条目，并发取 project.godot [test] jobs"
            f"（当前 {configured_jobs}）、无单项 / 整轮时间上限"
        ),
    )
    tier.add_argument(
        "--full",
        action="store_true",
        help="c 档：tests/ 一层全部条目（含 _ 开头），无单项 / 整轮时间上限，只给定时任务",
    )
    tier.add_argument("--all", action="store_true", help="已退役，改用 --ci（CI）或 --full（定时全量）")
    tier.add_argument(
        "--id",
        dest="ids",
        nargs="+",
        action="extend",
        metavar="NAME",
        help="a 档：点名一个或多个测试，空格或逗号分隔（--id a,b,c）；可重复给，等价于 --id-<名字> 给一个",
    )
    parser.add_argument(
        "--jobs",
        type=positive_int,
        default=None,
        metavar="N",
        help=(
            f"同时运行的测试进程数，默认读 project.godot [test] jobs（当前 {configured_jobs}）；"
            "b 档（--ci）不接受覆盖"
        ),
    )
    parser.add_argument("--timing", action="store_true", help="打印按耗时降序的逐项表")
    parser.add_argument(
        "--reimport", action="store_true", help="导出前强制重新导入资源（.godot 缓存过期时用）"
    )
    parser.add_argument(
        "--export",
        action="store_true",
        help="导出 debug 包再在包里跑（默认用编辑器可执行文件直跑）；包里会丢内嵌节点，UI 相关条目会红",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="一批里第一个失败就停止其余测试（b/c 档与多项 --id 都适用）",
    )
    for name in tests:
        parser.add_argument(f"--id-{name}", dest=name, action="store_true", help=tests[name])
    args = parser.parse_args(argv)
    if args.all:
        print(
            "--all 已退役：提交与 CI 用 --ci（tests/ 一层非 _ 开头、并发取 [test] jobs、无整轮上限），"
            "定时全量用 --full（含 _ 开头的条目）",
            file=sys.stderr,
        )
        return 2
    if args.ci and args.jobs is not None:
        print(
            f"b 档（--ci）并发取 project.godot [test] jobs={configured_jobs}，不接受 --jobs",
            file=sys.stderr,
        )
        return 2
    selected = merge_selection(args, tests)
    if (args.ci or args.full) and selected:
        print(
            "--ci / --full 不能再带 --id：要么跑一整档，要么点名一批",
            file=sys.stderr,
        )
        return 2
    unknown = [name for name in selected if name not in tests]
    if unknown:
        report_unknown_tests(unknown, tests)
        return 2
    tier_label = TIER_ID_LABEL
    names = selected or [DEFAULT_TEST]
    jobs = args.jobs or configured_jobs
    if args.ci or args.full:
        tier_label = TIER_CI_LABEL if args.ci else TIER_FULL_LABEL
        names = list(tests)
        if args.ci:
            jobs = configured_jobs
        if len(names) > MAX_TESTS:
            print(
                f"{tier_label} 有 {len(names)} 个测试条目，超过上限 {MAX_TESTS}。请合并测试条目。",
                file=sys.stderr,
            )
            return 2
    if args.full:
        print(FULL_DISABLED_HINT, file=sys.stderr)
    executable = (
        prepare_export_templates(engine_module)
        if args.export
        else quiet(engine_module.prepare_engine)
    )
    if not ensure_imported(executable, args.reimport):
        return 1
    if not build_project(engine_module, executable):
        return 1
    export_directory = create_export_directory() if args.export else LOG_DIRECTORY
    concurrent = len(names) > 1
    result = run_tests(
        names,
        tests,
        export_directory,
        executable,
        concurrent=concurrent,
        jobs=jobs,
        tier_label=tier_label,
        exported=args.export,
        show_timing=args.timing,
        fail_fast=args.fail_fast,
    )
    enforce_workspace = args.ci or args.full
    workspace_label = "ERROR" if enforce_workspace else "提示"
    sys.stdout.flush()
    if has_uncommitted_files():
        print(f"{workspace_label}：测试完毕后工作区存在未提交文件", file=sys.stderr)
        if enforce_workspace:
            return 1
    invalid_sidecars = invalid_godot_sidecars()
    if invalid_sidecars:
        print(f"{workspace_label}：发现失效的 .uid / .import 伴生文件：", file=sys.stderr)
        for path in invalid_sidecars:
            print(f"  {path}", file=sys.stderr)
        if enforce_workspace:
            return 1
    return result
def has_uncommitted_files() -> bool:
    try:
        completed = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=PROJECT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return False
    if completed.returncode != 0:
        return False
    return any(line.strip() for line in completed.stdout.splitlines())
def invalid_godot_sidecars() -> list[str]:
    stale: list[str] = []
    for root, directories, files in os.walk(PROJECT):
        directories[:] = [
            name
            for name in directories
            if name not in SKIP_SOURCE_DIRECTORIES
            and not (Path(root) / name / "project.godot").is_file()
        ]
        for name in files:
            path = Path(root) / name
            if name.endswith(".uid"):
                if not path.with_suffix("").exists():
                    stale.append(path.relative_to(PROJECT).as_posix())
            elif name.endswith(".import"):
                source = import_source_file(path)
                if source is None or not source.exists():
                    stale.append(path.relative_to(PROJECT).as_posix())
    return sorted(stale)
def import_source_file(import_file: Path) -> Path | None:
    try:
        text = import_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() != "source_file":
            continue
        value = value.strip().strip('"')
        if not value.startswith("res://"):
            return None
        return PROJECT / value[len("res://") :]
    return None
def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("--jobs 至少是 1")
    return value
def load_engine_module():
    spec = importlib.util.spec_from_file_location("project_engine", ENGINE)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 {ENGINE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
def prepare_export_templates(engine_module) -> Path:
    executable = quiet(engine_module.prepare_engine)
    version_result = subprocess.run(
        [str(executable), "--version"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    template_version = version_result.stdout.strip().split(".official", 1)[0]
    if not template_version:
        raise RuntimeError(f"无法解析导出模板版本：{version_result.stdout!r}")
    templates_directory = godot_export_templates_directory(template_version)
    if (templates_directory / "version.txt").is_file():
        return executable
    if templates_directory.exists():
        shutil.rmtree(templates_directory)
    templates_directory.mkdir(parents=True)
    config = engine_module.load_engine_config()
    template_asset = (
        f"Godot_v{config['version']}_mono_export_templates.tpz"
        if engine_module.uses_dotnet(config)
        else f"Godot_v{config['version']}_export_templates.tpz"
    )
    archive_path = templates_directory / "export_templates.tpz"
    download_url = engine_module.github_release_url(config["version"], template_asset)
    print(f"下载导出模板：{download_url}", file=sys.stderr)
    engine_module.download_file(download_url, archive_path)
    extract_directory = templates_directory / "extract"
    extract_directory.mkdir()
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(extract_directory)
    packed_templates = extract_directory / "templates"
    if not packed_templates.is_dir():
        raise RuntimeError(f"导出模板压缩包里没有 templates 目录：{archive_path}")
    for child in packed_templates.iterdir():
        shutil.move(str(child), templates_directory / child.name)
    shutil.rmtree(extract_directory)
    archive_path.unlink()
    if not (templates_directory / "version.txt").is_file():
        raise RuntimeError(f"导出模板缺少 version.txt：{templates_directory}")
    return executable
def build_project(engine_module, executable: Path) -> bool:
    if not engine_module.uses_dotnet():
        return True
    completed = subprocess.run(
        [str(executable), "--headless", "--path", str(PROJECT), "--build-solutions", "--quit"],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assembly = project_assembly_path(engine_module)
    if not assembly.is_file():
        print(
            f"C# 没有编译出 {assembly}（引擎退出码 {completed.returncode}），构建输出如下：",
            file=sys.stderr,
        )
        print_text_tail(completed.stdout + completed.stderr)
        return False
    return True
def project_assembly_path(engine_module) -> Path:
    dotnet = engine_module.read_config_section("dotnet", {})
    assembly_name = dotnet.get("project/assembly_name", "").strip()
    if not assembly_name:
        application = engine_module.read_config_section("application", {})
        assembly_name = application.get("config/name", "").strip() or PROJECT.name
    return PROJECT / ".godot" / "mono" / "temp" / "bin" / "Debug" / f"{assembly_name}.dll"
def godot_export_templates_directory(template_version: str) -> Path:
    if sys.platform == "win32":
        data_directory = Path(os.environ["APPDATA"]) / "Godot"
    elif sys.platform == "darwin":
        data_directory = Path.home() / "Library" / "Application Support" / "Godot"
    else:
        data_home = os.environ.get("XDG_DATA_HOME")
        data_directory = Path(data_home) if data_home else Path.home() / ".local" / "share"
        data_directory = data_directory / "godot"
    return data_directory / "export_templates" / template_version
def import_cache_ready() -> bool:
    return IMPORT_CACHE_DIRECTORY.is_dir() and any(IMPORT_CACHE_DIRECTORY.iterdir())
def ensure_imported(executable: Path, force: bool) -> bool:
    if force or not import_cache_ready():
        return import_project(executable)
    return True
def import_project(executable: Path) -> bool:
    completed = subprocess.run(
        [str(executable), "--headless", "--path", str(PROJECT), "--import"],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    imported = import_cache_ready()
    if completed.returncode != 0 or not imported:
        reason = "引擎退出码非 0" if completed.returncode != 0 else ".godot/imported 仍是空的"
        print(f"导入失败（{reason}，退出码 {completed.returncode}），导出会缺导入产物", file=sys.stderr)
        print_text_tail(completed.stdout + completed.stderr)
        return False
    return True
def create_export_directory() -> Path:
    export_directory = EXPORT_ROOT / PACKAGE_DIRECTORY_NAME
    export_directory.mkdir(parents=True, exist_ok=True)
    return export_directory
def export_log_path() -> Path:
    log_path = LOG_DIRECTORY / EXPORT_LOG_NAME
    log_path.parent.mkdir(parents=True, exist_ok=True)
    return log_path
def test_log_path(name: str) -> Path:
    log_path = LOG_DIRECTORY / name / f"{name}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    return log_path
def test_run_directory(name: str) -> Path:
    run_directory = LOG_DIRECTORY / name
    shutil.rmtree(run_directory, ignore_errors=True)
    run_directory.mkdir(parents=True)
    return run_directory
def isolated_user_data_environment(base_directory: Path, name: str) -> dict[str, str]:
    user_data_directory = base_directory / "user_data" / name
    user_data_directory.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    if sys.platform == "win32":
        environment["APPDATA"] = str(user_data_directory)
    elif sys.platform == "darwin":
        environment["HOME"] = str(user_data_directory)
    else:
        environment["XDG_DATA_HOME"] = str(user_data_directory)
    return environment
def run_tests(
    names: list[str],
    tests: dict[str, str],
    export_directory: Path,
    executable: Path,
    concurrent: bool,
    jobs: int,
    show_timing: bool,
    exported: bool = False,
    fail_fast: bool = False,
    tier_label: str = TIER_ID_LABEL,
    test_timeout_seconds: float | None = None,
    total_timeout_seconds: float | None = None,
) -> int:
    started = time.monotonic()
    batch_deadline = started + total_timeout_seconds if total_timeout_seconds else None
    processes: list[subprocess.Popen[str]] = []
    processes_lock = threading.Lock()
    batch_timed_out = threading.Event()
    batch_timer = None
    if batch_deadline is not None:
        batch_timer = threading.Timer(
            max(0.0, batch_deadline - time.monotonic()),
            lambda: (batch_timed_out.set(), stop_registered(processes, processes_lock)),
        )
        batch_timer.daemon = True
        batch_timer.start()
    try:
        binary = executable
        if exported:
            binary = export_debug(
                executable, export_directory, processes, processes_lock, batch_deadline
            )
        if binary is None:
            remove_package_directory(export_directory)
            if batch_timed_out.is_set():
                print(
                    f"{tier_label} 超过 {total_timeout_seconds / 60:g} 分钟上限，已终止",
                    file=sys.stderr,
                )
                print(TIMEOUT_NOTICE, file=sys.stderr)
            print_log_tail(export_log_path())
            return 1
        cancel = threading.Event() if concurrent and fail_fast else None
        cancel_lock = threading.Lock()
        launch_gate = threading.Lock()
        last_launch = [0.0]
        def wait_launch_slot() -> None:
            if not concurrent:
                return
            with launch_gate:
                delay = last_launch[0] + LAUNCH_SPACING_SECONDS - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                last_launch[0] = time.monotonic()
        def run_named(name: str) -> tuple[str, float, int, str]:
            run_directory = test_run_directory(name)
            log_path = test_log_path(name)
            if cancel is not None and cancel.is_set():
                log_path.write_text("前面的测试失败，已跳过本项\n", encoding="utf-8")
                return name, 0.0, SKIPPED_EXIT_CODE, ""
            if batch_timed_out.is_set():
                log_path.write_text(f"{tier_label} 已到时间上限，本项未跑\n", encoding="utf-8")
                return name, 0.0, TIMEOUT_EXIT_CODE, ""
            test_started = time.monotonic()
            wait_launch_slot()
            code = run_and_watch(
                launch_command(
                    binary,
                    tests[name],
                    run_directory,
                    project_mode=not exported,
                    concurrent_jobs=jobs if concurrent else 0,
                ),
                log_path,
                working_directory=run_directory,
                environment=isolated_user_data_environment(run_directory.parent, name),
                cancel=cancel,
                processes=processes,
                processes_lock=processes_lock,
                timeout_seconds=test_timeout_seconds,
                deadline=batch_deadline,
            )
            seconds = time.monotonic() - test_started
            if code != 0 and cancel is not None:
                with cancel_lock:
                    if not cancel.is_set():
                        cancel.set()
                        stop_registered(processes, processes_lock)
            return name, seconds, code, boot_milliseconds(log_path)
        try:
            if concurrent:
                worker_count = min(jobs, max(len(names), 1))
                with ThreadPoolExecutor(max_workers=worker_count) as pool:
                    results = [
                        future.result()
                        for future in [pool.submit(run_named, name) for name in names]
                    ]
            else:
                results = [run_named(name) for name in names]
        finally:
            if exported:
                remove_package_directory(export_directory)
    finally:
        if batch_timer is not None:
            batch_timer.cancel()
    total_seconds = time.monotonic() - started
    write_timings(results)
    if show_timing:
        print_timing_table(results)
        print_balance_hint(results)
    problems = [result for result in results if result[2] not in (0, SKIPPED_EXIT_CODE)]
    failed = [name for name, _seconds, code, _boot in problems if code != TIMEOUT_EXIT_CODE]
    timed_out = [name for name, _seconds, code, _boot in problems if code == TIMEOUT_EXIT_CODE]
    skipped = [
        name for name, _seconds, code, _boot in results if code == SKIPPED_EXIT_CODE
    ]
    if batch_timed_out.is_set():
        print(
            f"{tier_label} 超过 {total_timeout_seconds / 60:g} 分钟上限，已终止；本轮结果不作通过依据",
            file=sys.stderr,
        )
        print(TIMEOUT_NOTICE, file=sys.stderr)
        print_problem_reports(problems)
        return 1
    if timed_out:
        limit = f"{test_timeout_seconds / 60:g} 分钟" if test_timeout_seconds else "上限"
        print(f"单项超过 {limit}：{'、'.join(timed_out)}", file=sys.stderr)
    if failed:
        for name, _seconds, code, _boot in problems:
            if code == TIMEOUT_EXIT_CODE:
                continue
            print(
                f"ERROR：{name} 测试失败（退出码 {code}），日志：{test_log_path(name)}",
                file=sys.stderr,
            )
        print(
            f"ERROR：共 {len(names)} 项，失败 {len(failed)} 项：{'、'.join(failed)}",
            file=sys.stderr,
        )
        if skipped:
            print(f"已跳过 {len(skipped)} 项：{'、'.join(skipped)}", file=sys.stderr)
    if problems:
        print_problem_reports(problems)
        return 1
    print("测试通过")
    print(f"总计 {total_seconds:.1f}s")
    return 0
def print_problem_reports(results: list[tuple[str, float, int, str]]) -> None:
    for name, _seconds, _code, _boot in results:
        log_path = test_log_path(name)
        print(f"—— {name} 日志尾部（{log_path}）——", file=sys.stderr)
        print_log_tail(log_path)
def write_timings(results: list[tuple[str, float, int, str]]) -> Path:
    timings_path = LOG_DIRECTORY / TIMINGS_FILE_NAME
    timings_path.parent.mkdir(parents=True, exist_ok=True)
    with timings_path.open("w", encoding="utf-8", newline="") as timings_file:
        writer = csv.writer(timings_file)
        writer.writerow(["name", "seconds", "code", "boot_ms"])
        for name, seconds, code, boot_ms in results:
            writer.writerow([name, f"{seconds:.3f}", code, boot_ms])
    return timings_path
def executed_seconds(results: list[tuple[str, float, int, str]]) -> list[float]:
    return [
        seconds
        for _name, seconds, code, _boot in results
        if code not in (SKIPPED_EXIT_CODE, TIMEOUT_EXIT_CODE)
    ]
def print_balance_hint(results: list[tuple[str, float, int, str]]) -> None:
    seconds = executed_seconds(results)
    if len(seconds) < 2:
        return
    longest = max(seconds)
    if longest - min(seconds) > longest * 0.5:
        print(BALANCE_NOTICE)
def print_timing_table(results: list[tuple[str, float, int, str]]) -> None:
    rows = sorted(results, key=lambda result: result[1], reverse=True)
    print(f"{'测试':<34}{'秒':>8}{'启动ms':>10}{'退出码':>8}")
    for name, seconds, code, boot_ms in rows:
        print(f"{name:<34}{seconds:>8.2f}{boot_ms or '-':>10}{code:>8}")
    boot_values = sorted(int(boot) for _name, _seconds, _code, boot in results if boot)
    if boot_values:
        print(
            "启动段中位数 {}ms / 最大 {}ms".format(median(boot_values), boot_values[-1])
        )
def median(values: list[int]) -> int:
    middle = len(values) // 2
    if len(values) % 2:
        return values[middle]
    return (values[middle - 1] + values[middle]) // 2
def boot_milliseconds(log_path: Path) -> str:
    if not log_path.is_file():
        return ""
    match = BOOT_TIMING_PATTERN.search(log_path.read_text(encoding="utf-8", errors="replace"))
    return match.group(1) if match else ""
def export_output_path(export_dir: Path) -> Path:
    if sys.platform == "win32":
        return export_dir / f"{PROJECT.name}.exe"
    if sys.platform == "darwin":
        return export_dir / f"{PROJECT.name}.app"
    return export_dir / PROJECT.name
def remove_package_directory(export_directory: Path) -> None:
    shutil.rmtree(export_directory, ignore_errors=True)
def export_debug(
    executable: Path,
    export_dir: Path,
    processes: list[subprocess.Popen[str]] | None = None,
    processes_lock: threading.Lock | None = None,
    deadline: float | None = None,
) -> Path | None:
    export_dir.mkdir(parents=True, exist_ok=True)
    output = export_output_path(export_dir)
    log_path = export_log_path()
    command = [
        str(executable),
        "--headless",
        "--path",
        str(PROJECT),
        "--export-debug",
        export_preset_name(),
        str(output),
    ]
    code = run_and_watch(
        command,
        log_path=log_path,
        processes=processes,
        processes_lock=processes_lock,
        deadline=deadline,
        watch_offending=False,
    )
    binary = exported_binary(output)
    if binary is None:
        reason = f"退出码 {code}" if code != 0 else "产物不存在"
        print(f"导出失败（{reason}），日志：{log_path}", file=sys.stderr)
        return None
    return binary
def exported_binary(output: Path) -> Path | None:
    if sys.platform == "win32":
        console = output.with_name(output.stem + ".console.exe")
        if console.is_file():
            return console
    if sys.platform == "darwin":
        return macos_binary(output)
    if output.is_file():
        return output
    return None
def macos_binary(output: Path) -> Path | None:
    if output.is_file():
        return output
    macos_directory = output / "Contents" / "MacOS"
    if not macos_directory.is_dir():
        return None
    candidates = sorted(
        path for path in macos_directory.iterdir() if path.is_file() and os.access(path, os.X_OK)
    )
    return candidates[0] if candidates else None
def launch_command(
    binary: Path,
    scene: str,
    run_directory: Path,
    project_mode: bool = False,
    concurrent_jobs: int = 0,
) -> list[str]:
    command = [str(binary), "--audio-driver", "Dummy"]
    if project_mode:
        command.extend(["--path", str(PROJECT)])
    if sys.platform.startswith("linux") and not project_mode:
        command.extend(["--display-driver", "headless"])
    command.extend(
        [
            "--",
            f"--test={scene}",
            f"--run-directory={run_directory}",
        ]
    )
    if concurrent_jobs > 1:
        command.append(f"--concurrent={concurrent_jobs}")
    return command
def run_and_watch(
    command: list[str],
    log_path: Path | None,
    working_directory: Path | None = None,
    environment: dict[str, str] | None = None,
    cancel: threading.Event | None = None,
    processes: list[subprocess.Popen[str]] | None = None,
    processes_lock: threading.Lock | None = None,
    timeout_seconds: float | None = None,
    deadline: float | None = None,
    watch_offending: bool = True,
) -> int:
    if cancel is not None and cancel.is_set():
        return SKIPPED_EXIT_CODE
    if deadline is not None and time.monotonic() >= deadline:
        return TIMEOUT_EXIT_CODE
    limit = None
    if timeout_seconds is not None:
        limit = time.monotonic() + timeout_seconds
    if deadline is not None:
        limit = deadline if limit is None else min(limit, deadline)
    process = subprocess.Popen(
        command,
        cwd=working_directory or PROJECT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    register_process(process, processes, processes_lock)
    timed_out = threading.Event()
    timer = None
    if limit is not None:
        timer = threading.Timer(
            max(0.0, limit - time.monotonic()),
            lambda: (timed_out.set(), stop(process)),
        )
        timer.daemon = True
        timer.start()
    log_file = log_path.open("w", encoding="utf-8") if log_path is not None else None
    def write_log(text: str) -> None:
        if log_file is not None:
            log_file.write(text)
            log_file.flush()
    offending = False
    cancelled = False
    assert process.stdout is not None
    try:
        for raw_line in process.stdout:
            if cancel is not None and cancel.is_set():
                cancelled = True
                stop(process)
                write_log("前面的测试失败，已停止本项\n")
                break
            write_log(raw_line)
            line = raw_line.strip()
            if watch_offending and is_offending(line):
                offending = True
                stop(process)
                write_log(f"日志出现错误或警告，已停止：{line}\n")
                break
    finally:
        if timer is not None:
            timer.cancel()
        if timed_out.is_set():
            write_log(f"{TIMEOUT_NOTICE}\n")
            print(TIMEOUT_NOTICE, file=sys.stderr, flush=True)
        if log_file is not None:
            log_file.close()
    return_code = process.wait()
    unregister_process(process, processes, processes_lock)
    if offending:
        return 1
    if timed_out.is_set():
        return TIMEOUT_EXIT_CODE
    if cancelled or (cancel is not None and cancel.is_set()):
        return SKIPPED_EXIT_CODE
    return return_code
def register_process(
    process: subprocess.Popen[str],
    processes: list[subprocess.Popen[str]] | None,
    processes_lock: threading.Lock | None,
) -> None:
    if processes is None or processes_lock is None:
        return
    with processes_lock:
        processes.append(process)
def unregister_process(
    process: subprocess.Popen[str],
    processes: list[subprocess.Popen[str]] | None,
    processes_lock: threading.Lock | None,
) -> None:
    if processes is None or processes_lock is None:
        return
    with processes_lock:
        if process in processes:
            processes.remove(process)
def stop_registered(
    processes: list[subprocess.Popen[str]],
    processes_lock: threading.Lock,
) -> None:
    with processes_lock:
        running = list(processes)
    for process in running:
        stop(process)
def stop(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            text=True,
        )
    else:
        process.kill()
if __name__ == "__main__":
    raise SystemExit(main())
