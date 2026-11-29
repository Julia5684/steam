#!/usr/bin/env python3
"""Dispatch one external STEAM task and verify its declared project outputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import struct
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


def run(cfg, args, workspace):
    from workers import run_worker

    require(args.route in cfg["routes"], f"未配置的路由：{args.route}")
    override = (args.agent, args.model, args.level)
    require(all(override) or all(v is None for v in override), "--agent、--model 和 --level 必须同时指定")
    route = cfg["routes"][args.route]
    agent_id, model, level = override if all(override) else (route[k] for k in BINDING)
    agent = cfg["agents"].get(agent_id)
    require(agent and agent.get("enabled", True), f"Agent 不存在或已禁用：{agent_id}")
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
    if args.conversation is not None:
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
    if args.conversation is not None:
        task["conversation"] = args.conversation
    report = run_worker(agent_id, agent, model, level, task, workspace)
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
    return {"status": "ok" if healthy else "attention", "agents": results}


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
    args = parser.parse_args(argv)
    workspace = Path(args.workspace).expanduser().resolve(strict=True)
    require(workspace.is_dir(), f"项目路径不是目录：{workspace}")
    cfg = config()
    if args.command == "catalog":
        return {"status": "ok", "agents": cfg["agents"], "routes": cfg["routes"]}
    if args.command == "check":
        return check(cfg, workspace)
    return run(cfg, args, workspace)


if __name__ == "__main__":
    try:
        result = cli()
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        result = {"status": "error", "summary": str(exc)}
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    sys.exit(0 if result["status"] in ("ok", "success") else 1)
