#!/usr/bin/env python3
"""Dispatch one external STEAM task and verify its declared project outputs."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sqlite3
import struct
import subprocess
import sys
import zlib


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
BINDING = ("agent", "model", "level")


class Invalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Invalid(message)


def config():
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
    for agent in cfg["agents"].values():
        for name, entry in agent["models"].items():
            if isinstance(entry, list):
                entry = agent["models"][name] = {"levels": entry, "default": None}
            levels = entry["levels"]
            require(isinstance(levels, list) and levels and
                    (entry.get("default") is None or entry["default"] in levels),
                    f"请核对 {name} 的 levels 和 default")
    for name, route in cfg["routes"].items():
        agent = cfg["agents"][route["agent"]]
        require(route["level"] in agent["models"].get(route["model"], {}).get("levels", []),
                f"路由 {name} 的模型或档位未配置")
    return cfg


def native(agent):
    return agent["adapter"] == "claude"


def artifact_path(workspace, name):
    """Accept regular project files and future outputs below ordinary directories."""
    parts = name.split("/")
    require(name and "\x00" not in name and "\\" not in name and not PureWindowsPath(name).drive
            and all(p not in ("", ".", "..") for p in parts),
            f"请使用项目内的相对文件路径，以 / 分隔：{name!r}")
    current = workspace
    for part in parts:
        if os.name == "nt":
            require(":" not in part and part.rstrip(" .") == part and not PureWindowsPath(part).is_reserved(),
                    f"Windows 文件路径无效：{name}")
        require(not current.exists() or current.is_dir(), f"上级路径不是目录：{name}")
        current = current / part
        require(not current.is_symlink(), f"文件路径含符号链接：{name}")
    require(current.resolve() == current, f"文件路径被重定向：{name}")
    require(not current.exists() or current.is_file(), f"需要普通文件路径：{name}")
    return current


def digest(path):
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def check_png(path):
    """Check PNG chunk integrity, header dimensions and decompressed scanline length."""
    import binascii
    def ok(cond):
        require(cond, f"Invalid PNG output: {path.name}")

    with path.open("rb") as f:
        ok(f.read(8) == b"\x89PNG\r\n\x1a\n")
        start = True
        decoded = expected = 0
        data_seen = data_ended = palette_seen = False
        layouts = []
        pass_index = pass_bytes = 0
        inflater = zlib.decompressobj()
        while True:
            prefix = f.read(8)
            ok(len(prefix) == 8)
            length, kind = struct.unpack(">I4s", prefix)
            if start:
                ok(kind == b"IHDR" and length == 13)
            else:
                ok(kind != b"IHDR")
            crc, remaining = binascii.crc32(kind), length
            ok(re.fullmatch(rb"[A-Za-z]{4}", kind) and
               (kind[0] & 32 or kind in (b"IHDR", b"PLTE", b"IDAT", b"IEND")))
            if kind == b"PLTE":
                ok(not palette_seen and not data_seen and color not in (0, 4)
                   and 0 < length <= 768 and length % 3 == 0)
                if color == 3:
                    ok(length // 3 <= 2**bits)
                palette_seen = True
            if kind == b"IDAT":
                ok(not data_ended and (color != 3 or palette_seen))
                data_seen = True
            elif data_seen:
                data_ended = True
            while remaining:
                block = f.read(min(remaining, 65536))
                ok(bool(block))
                remaining -= len(block)
                crc = binascii.crc32(block, crc)
                if kind == b"IHDR":
                    w, h, bits, color, comp, filt, interlace = struct.unpack(">IIBBBBB", block)
                    valid = {0:(1,2,4,8,16), 2:(8,16), 3:(1,2,4,8), 4:(8,16), 6:(8,16)}
                    ok(0 < w < 2**31 and 0 < h < 2**31 and bits in valid.get(color, ())
                       and (comp, filt) == (0, 0) and interlace in (0, 1))
                    bpp = bits * {0:1, 2:3, 3:1, 4:2, 6:4}[color]
                    passes = ((0,0,1,1),) if not interlace else (
                        (0,0,8,8),(4,0,8,8),(0,4,4,8),(2,0,4,4),(0,2,2,4),(1,0,2,2),(0,1,1,2))
                    for x, y, dx, dy in passes:
                        cols, rows = (w-x+dx-1)//dx, (h-y+dy-1)//dy
                        if cols > 0 and rows > 0:
                            stride = 1 + (cols*bpp+7)//8
                            layouts.append((stride, stride*rows))
                            expected += stride*rows
                elif kind == b"IDAT":
                    try:
                        while block:
                            pixels = inflater.decompress(block, 1024*1024)
                            decoded += len(pixels)
                            ok(decoded <= expected and not inflater.unused_data)
                            offset = 0
                            while offset < len(pixels):
                                stride, size = layouts[pass_index]
                                take = min(size - pass_bytes, len(pixels) - offset)
                                first_filter = offset + (-pass_bytes) % stride
                                ok(max(pixels[first_filter:offset + take:stride], default=0) <= 4)
                                offset += take
                                pass_bytes += take
                                if pass_bytes == size:
                                    pass_index += 1
                                    pass_bytes = 0
                            block = inflater.unconsumed_tail
                    except zlib.error:
                        ok(False)
            stored = f.read(4)
            ok(len(stored) == 4 and struct.unpack(">I", stored)[0] == crc & 0xffffffff)
            start = False
            if kind == b"IEND":
                ok(length == 0 and data_seen and inflater.eof and decoded == expected and not f.read(1))
                return


def read_brief(args, workspace):
    if args.brief_file:
        path = Path(args.brief_file)
        if path.is_absolute():
            require(path.is_relative_to(workspace), "--brief-file 必须位于项目内")
            path = path.relative_to(workspace)
        path = artifact_path(workspace, path.as_posix())
        brief = path.read_text(encoding="utf-8-sig")
    elif args.brief is not None:
        brief = args.brief
    else:
        brief = sys.stdin.buffer.read().decode("utf-8-sig")
    require(brief.strip(), "请在标准输入、--brief 或 --brief-file 中提供任务说明")
    return brief


def task_binding(cfg, args, previous):
    require(args.route in cfg["routes"], f"未配置的路由：{args.route}")
    route = cfg["routes"][args.route]
    if args.command == "run":
        override = (args.agent, args.model, args.level)
        require(all(override) or all(v is None for v in override), "--agent、--model 和 --level 必须同时指定")
        return override if all(override) else tuple(route[k] for k in BINDING)

    agent_id = route["agent"]
    if previous is None:
        previous = (route["model"], route["level"])
    model = args.model if args.model is not None else previous[0]
    require(model, "旧会话未记录型号，请显式传入 --model；需要指定档位时同时传入 --level")
    entry = cfg["agents"][agent_id]["models"].get(model)
    require(entry, f"执行器 {agent_id} 没有配置型号 {model}")
    if args.level is not None:
        level = args.level
    elif args.model is not None:
        level = entry.get("default")
        require(level, f"型号 {model} 未配置默认档位，请显式传入 --level")
    else:
        level = previous[1]
        require(level, "旧会话未记录档位，请显式传入 --level")
    return agent_id, model, level


def run(cfg, args, workspace, codex_role=None, previous=None):
    import workers

    agent_id, model, level = task_binding(cfg, args, previous)
    agent = cfg["agents"].get(agent_id)
    require(agent and agent.get("enabled", True), f"Agent 不存在或已禁用：{agent_id}")
    if codex_role:
        require(agent["adapter"] == "codex", f"{args.command} 需要 Codex 执行器")
    if args.command == "agy-ask":
        require(agent["adapter"] == "antigravity", "agy-ask 需要 Antigravity 执行器")
    require(level in agent["models"].get(model, {}).get("levels", []),
            f"未配置的型号或推理档位：{agent_id} / {model} / {level}")
    image = args.route == "image"
    if image:
        require(agent.get("adapter") == "codex", "image 路由需要 Codex 内置图像工具")
    require(not native(agent), "此路由使用原生 Claude，请在 Claude Desktop 中直接执行或委派给子代理")
    access = args.access or ("write" if image else "read")
    if image:
        require(access == "write" and args.output and all(p.lower().endswith(".png") for p in args.output),
                "image 路由需要 write 权限并至少声明一个输出，所有输出均须为 PNG")
    require(access == "write" or not args.output, "read 任务不能声明输出文件，请显式使用 --access write")
    if args.conversation is not None and not codex_role:
        require(agent.get("adapter") == "antigravity" and args.conversation.strip(),
                "--conversation 仅接受 Antigravity 的会话 ID")

    for name in args.ref:
        require(artifact_path(workspace, name).is_file(), f"引用文件不存在：{name}")
    paths = [artifact_path(workspace, name) for name in args.output]
    targets = set(paths)
    require(len(targets) == len(paths) and not any(targets.intersection(p.parents) for p in paths),
            "输出路径重复，或与另一个输出的父目录冲突")
    before = {name: digest(path) for name, path in zip(args.output, paths)}
    task = {"brief": read_brief(args, workspace), "access": access, "refs": args.ref, "outputs": args.output,
            "kind": "image" if image else "files" if args.output else "text"}
    if getattr(args, "target_url", None):
        for index, value in enumerate(args.target_url, 1):
            require(workers.page_url(value), f"第 {index} 个 --target-url 需要有效的 http、https 或 file 页面地址")
        task["target_urls"] = args.target_url
    if codex_role:
        task.update(role=codex_role, persist_codex=True)
    elif args.route == "browser":
        task["role"] = "browser"
    if args.command == "agy-ask" and args.copy:
        task["brief"] = ("作为文案与交互顾问，结合简报提供的受众、目标、现稿和操作流程，"
                         "给出可直接采用的修改、每项修改的理由，并标出待核实的承诺。\n\n" + task["brief"])
    if args.conversation is not None:
        task["conversation"] = args.conversation
    report = workers.run_worker(agent_id, agent, model, level, task, workspace)
    if (not isinstance(report, dict) or report.get("status") not in ("success", "failed")
            or not isinstance(report.get("summary"), str) or not report["summary"].strip()):
        report = {"status": "failed", "summary": "外部 CLI 未返回有效的任务结果"}
    verified = []
    if report["status"] == "success":
        try:
            for name in args.output:
                path = artifact_path(workspace, name)
                require(path.is_file() and path.stat().st_size, f"输出文件缺失或为空：{name}")
                actual = digest(path)
                require(actual != before[name], f"输出文件内容未变：{name}")
                if image:
                    check_png(path)
                    evidence = report.get("evidence") or {}
                    require(evidence.get("image_provenance") in (
                        "native_tool_event", "current_thread_original", "artifact_and_worker_report_only"
                    ) and evidence.get("output_sha256", {}).get(name) == actual, f"图像来源或摘要记录不匹配：{name}")
                verified.append(name)
        except (OSError, ValueError, RuntimeError) as exc:
            report = dict(report, status="failed", worker_summary=report["summary"], summary=str(exc))
    return dict(report, route=args.route, agent=agent_id, model=model, level=level, outputs=verified)


def check(cfg, workspace):
    from workers import check_worker

    results = {}
    for name, agent in cfg["agents"].items():
        if not agent.get("enabled", True):
            results[name] = {"status": "disabled", "summary": "配置已禁用"}
        elif native(agent):
            results[name] = {"status": "native", "summary": "由 Claude Desktop 执行"}
        else:
            models = {model: entry["levels"] for model, entry in agent["models"].items()}
            results[name] = check_worker(name, agent, models, workspace)
    healthy = all(r["status"] in ("success", "disabled", "native") for r in results.values())
    result = {"status": "ok" if healthy else "attention", "agents": results}
    if "browser" in cfg["routes"]:
        result["browser"] = {"status": "unverified", "summary": "环境检查未调用浏览器。实际联通以 codex-browser 本轮取得的 Chrome 页面快照或截图为准。"}
    return result


def codex_command(cfg, args, workspace):
    """Bind resumable Codex IDs to the command and canonical workspace that created them."""
    role = "browser" if args.command == "codex-browser" else "worker"
    custom = os.environ.get("STEAM_STATE_DIR")
    if custom:
        directory = Path(custom).expanduser()
        require(directory.is_absolute(), "STEAM_STATE_DIR 需要绝对路径")
    elif os.name == "nt":
        directory = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "steam-skill"
    else:
        directory = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "steam-skill"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    scope = (role, os.path.normcase(str(workspace)))
    with closing(sqlite3.connect(directory / "sessions.sqlite3")) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, role TEXT, workspace TEXT, "
                       "model TEXT, level TEXT)")
            columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
            for column in ("model", "level"):
                if column not in columns:
                    db.execute(f"ALTER TABLE sessions ADD COLUMN {column} TEXT")
        previous = None
        if args.conversation is not None:
            row = db.execute("SELECT role, workspace, model, level FROM sessions WHERE id = ?",
                             (args.conversation,)).fetchone()
            require(row and row[:2] == scope,
                    "该会话 ID 未登记在当前角色和工作目录，请核对原命令、工作目录和 ID")
            previous = row[2:]
        report = run(cfg, args, workspace, role, previous)
        observed = report.get("conversation_id")
        if observed:
            require(isinstance(observed, str) and (args.conversation is None or observed == args.conversation),
                    "Codex 返回的会话 ID 与本次请求不符")
            with db:
                db.execute("INSERT OR IGNORE INTO sessions (id, role, workspace, model, level) VALUES (?, ?, ?, ?, ?)",
                           (observed, *scope, report["model"], report["level"]))
                saved_scope = db.execute("SELECT role, workspace FROM sessions WHERE id = ?", (observed,)).fetchone()
                require(saved_scope == scope, "Codex 返回了其他工作目录或角色的会话 ID")
                if report["status"] == "success":
                    db.execute("UPDATE sessions SET model = ?, level = ? WHERE id = ?",
                               (report["model"], report["level"], observed))
        elif report["status"] == "success":
            return dict(report, status="failed", summary="Codex 缺少已确认的会话 ID", worker_summary=report["summary"])
        return report


def brief_arguments(argv, subcommands):
    """Let a quoted brief begin with dashes while retaining normal option and help processing."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2 or args[0] not in subcommands:
        return args
    options = subcommands[args[0]]._option_string_actions

    def dashed_text(value):
        return value.startswith("-") and value != "--" and value.partition("=")[0] not in options

    if args[0] == "run":
        for i in reversed(range(1, len(args) - 1)):
            if args[i] == "--brief" and dashed_text(args[i + 1]):
                args[i:i + 2] = ["--brief=" + args[i + 1]]
    elif args[0] in ("agy-ask", "codex-worker", "codex-browser") and "--" not in args:
        # Options take zero or one value. Identify the brief among the positional
        # arguments so options may remain on either side of it.
        option_values = {i + 1 for i, token in enumerate(args[:-1])
                         if token in options and options[token].nargs != 0}
        positionals = [i for i in range(1, len(args))
                       if i not in option_values and args[i].partition("=")[0] not in options]
        expected = 1 if args[0] == "codex-browser" else 2
        if len(positionals) == expected and dashed_text(args[positionals[-1]]):
            brief = args.pop(positionals[-1])
            args.extend(("--", brief))
    return args


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("catalog", "check"):
        commands.add_parser(name).add_argument("--workspace", default=".")
    task = commands.add_parser("run")
    task.add_argument("route")
    task.add_argument("--workspace", required=True)
    task.add_argument("--access", choices=("read", "write"))
    source = task.add_mutually_exclusive_group()
    source.add_argument("--brief-file", help="UTF-8 project text file (default: stdin)")
    source.add_argument("--brief")
    task.add_argument("--ref", action="append", default=[])
    task.add_argument("--output", action="append", default=[])
    for key in (*BINDING, "conversation"):
        task.add_argument("--" + key)
    for name, route in (("agy-ask", "alternatives"), ("codex-worker", "implementation"), ("codex-browser", "browser")):
        entry = commands.add_parser(name)
        entry.set_defaults(route=route, ref=[], output=[], brief_file=None, agent=None, model=None, level=None,
                           conversation=None, workspace=".", access="write" if name == "codex-worker" else "read")
        if name == "agy-ask":
            entry.add_argument("--copy", action="store_true", help="向 Gemini 咨询文案和交互流程")
        else:
            entry.add_argument("--resume", dest="conversation", metavar="ID", help="继续此角色和工作目录的指定会话")
        entry.add_argument("--model", metavar="MODEL", help="指定本执行器的型号")
        entry.add_argument("--level", metavar="LEVEL", help="指定该型号的推理档位")
        if name == "codex-browser":
            entry.add_argument("--access", choices=("read", "write"), help="本轮工作区默认只读，保存截图等文件时选 write")
            entry.add_argument("--target-url", action="append", metavar="URL", help="需要核对的页面地址，可多次指定")
        if name != "codex-browser":
            entry.add_argument("workspace", metavar="目录")
        entry.add_argument("brief", metavar="任务")
    args = parser.parse_args(brief_arguments(argv, commands.choices))
    workspace_name = args.workspace
    if os.name == "nt" and os.environ.pop("STEAM_CYGPATH", None) and workspace_name.startswith("/"):
        workspace_name = subprocess.check_output(["cygpath", "-aw", "--", workspace_name],
                                                 encoding="utf-8").rstrip("\r\n")
    workspace = Path(workspace_name).expanduser().resolve(strict=True)
    require(workspace.is_dir(), f"项目路径不是目录：{workspace}")
    cfg = config()
    if args.command == "catalog":
        return {"status": "ok", "agents": cfg["agents"], "routes": cfg["routes"]}
    if args.command == "check":
        return check(cfg, workspace)
    if args.command in ("codex-worker", "codex-browser"):
        return codex_command(cfg, args, workspace)
    if args.command == "agy-ask" and args.copy:
        args.route = "reader_feedback"
    return run(cfg, args, workspace)


if __name__ == "__main__":
    try:
        # PowerShell 5.1 loses literal quotes forwarding native argv. Its launchers
        # transfer the complete argument list as UTF-8 JSON through stdin.
        result = cli(json.load(sys.stdin.buffer) if sys.argv[1:] == ["--argv-stdin"] else None)
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error) as exc:
        result = {"status": "error", "summary": str(exc)}
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    sys.exit(0 if result["status"] in ("ok", "success") else 1)
