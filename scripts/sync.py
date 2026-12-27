"""Private source bindings and checkpoints for a host agent's scheduled runs."""
import argparse
import re
from pathlib import Path

from auto_sync import record_sync_status
from ledger import atomic, check, encode, ident, load, projects, read
from views import dashboard

SOURCES = ("chatgpt", "codex", "gemini", "deepseek", "claude", "antigravity", "cursor", "kimi", "doubao", "local")
MODES = ("marked", "explicit", "smart")


def register(sub):
    sync = sub.add_parser("sync", help="管理本机同步来源，定时执行由宿主 Agent 负责")
    commands = sync.add_subparsers(dest="action", required=True)
    for action in ("bind", "status", "advance"):
        p = commands.add_parser(action)
        p.add_argument("link", help="本地来源别名，例如 math-web")
        if action == "bind":
            p.add_argument("--project", required=True)
            p.add_argument("--source", choices=SOURCES, required=True)
            p.add_argument("--thread", required=True, help="授权的对话 ID，不含 URL")
            p.add_argument("--time", required=True, help="当地时间 HH:MM")
            p.add_argument("--mode", choices=MODES, default="marked")
        if action != "status":
            p.add_argument("--after", required=True, help="已检查的最后一条消息 ID")
        if action == "advance":
            p.add_argument("--expected", required=True, help="检查开始时的旧位置")


def token(text):
    check(isinstance(text, str) and re.fullmatch(r"[A-Za-z0-9_:.~-]{1,200}", text),
          "需要稳定的对话或消息 ID，不能使用网址、口令或消息正文")
    return text


def binding(root, link):
    folder = root / "sync" / ident(link)
    check(folder.resolve().is_relative_to(root.resolve()), "同步目录不能指向外部")
    path = folder / "source.json"
    if not path.is_file():
        return None
    cfg = read(path)
    check(isinstance(cfg, dict) and cfg.get("version") == 1 and cfg.get("link") == link,
          "来源配置异常")
    ident(cfg.get("project"))
    token(cfg.get("thread"))
    token(cfg.get("after"))
    check(cfg.get("source") in SOURCES and cfg.get("mode") in MODES,
          "来源类型或模式异常")
    for seq, file in enumerate(sorted(folder.glob("step-*.json")), 1):
        step = read(file)
        check(file.name == f"step-{seq:08}.json" and step.get("previous") == cfg["after"],
              "同步位置不连续")
        cfg.update(after=token(step.get("after")), seq=seq)
    return cfg


def run(root: Path, args: argparse.Namespace):
    link = ident(args.link)
    cfg = binding(root, link)
    folder = root / "sync" / link
    if args.action == "bind":
        check(cfg is None and not folder.exists(), "别名已存在，拒绝覆盖")
        load(root, args.project)
        check(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", args.time), "时间应为 HH:MM")
        cfg = dict(version=1, link=link, project=args.project, source=args.source,
                   thread=token(args.thread), after=token(args.after), mode=args.mode,
                   time=args.time, seq=0)
        folder.mkdir(parents=True, exist_ok=False)
        atomic(folder / "source.json", encode(cfg))
        print("来源已登记。尚未启用定时任务，需由本机宿主创建并核验。")
    else:
        check(cfg is not None, "找不到指定的同步来源")
        if args.action == "advance":
            after = token(args.after)
            lock = folder / ".lock"
            lock.mkdir()
            try:
                cfg = binding(root, link)
                check(cfg["after"] == args.expected, "上次位置已变化，请重新检查")
                load(root, cfg["project"])
                dashboard(root, projects(root))
                if cfg["after"] != after:
                    step = {"previous": cfg["after"], "after": after}
                    atomic(folder / f"step-{cfg['seq']+1:08}.json", encode(step))
                    record_sync_status(
                        root,
                        mode="nightly_sync",
                        platform=cfg["source"],
                        status="ok",
                        added=0,
                        skipped=0,
                        message=f"已推进来源 {link} 游标",
                    )
            finally:
                lock.rmdir()
    print(encode(binding(root, link)))
