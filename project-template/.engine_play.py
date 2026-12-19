#!/usr/bin/env python3
"""按 project.godot 的 [engine_host] 准备 Godot 并直接启动游戏。"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / ".engine.py"


def load_engine_module():
    spec = importlib.util.spec_from_file_location("project_engine", ENGINE)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载引擎脚本：{ENGINE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str]) -> int:
    try:
        engine = load_engine_module()
        engine.hide_double_click_console()
        executable = engine.prepare_engine()
        if argv[:1] == ["--"]:
            argv = argv[1:]
        arguments = [str(executable), "--path", str(ROOT), *argv]
        if sys.platform == "win32":
            process = subprocess.Popen(
                arguments,
                cwd=ROOT,
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
        else:
            process = subprocess.Popen(
                arguments,
                cwd=ROOT,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        print(f"游戏进程 PID：{process.pid}")
        return 0
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
