#!/usr/bin/env python3
"""imozuru プラグインのバージョン差を確認し、離れていれば更新を案内する。

自動更新はオフ (.claude/settings.json の autoUpdate: false) のため、
imozuru を使うタイミングでだけ最新版と比べ、差が大きいときに知らせる。

使い方:
  --hook   : Claude Code のフック (PreToolUse[Skill] / UserPromptSubmit) から呼ぶ。
             imozuru を使うときだけ動き、差が大きければ案内を出す。それ以外は何も出さない。
  (引数なし): 手動確認。結果を人が読める形で出す。

「離れている」の基準: メジャーが違う、またはマイナーが MINOR_GAP 以上遅れている。
ネットワークに失敗したら何も言わずに終わる (作業は止めない)。
"""
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

PLUGIN_ID = "imozuru@imozuru"
LATEST_URL = "https://raw.githubusercontent.com/MaryCache/imozuru/main/.claude-plugin/plugin.json"
MINOR_GAP = 2            # マイナーがこれ以上遅れたら案内
CACHE_TTL = 24 * 3600    # 最新版の問い合わせは1日1回まで
CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
CACHE_FILE = CLAUDE_DIR / "plugins" / "imozuru-version-check.json"


def parse(v):
    m = re.match(r"^\s*v?(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def installed_version():
    try:
        data = json.loads((CLAUDE_DIR / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    entries = data.get("plugins", {}).get(PLUGIN_ID, [])
    project = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    for e in entries:  # このプロジェクトの導入を優先
        if e.get("projectPath") and os.path.realpath(e["projectPath"]) == os.path.realpath(project):
            return e.get("version")
    versions = [e.get("version") for e in entries if parse(e.get("version"))]
    return max(versions, key=parse) if versions else None


def latest_version():
    try:
        cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if time.time() - cache.get("checked_at", 0) < CACHE_TTL and cache.get("latest"):
            return cache["latest"]
    except Exception:
        pass
    try:
        with urllib.request.urlopen(LATEST_URL, timeout=5) as r:
            latest = json.loads(r.read().decode("utf-8")).get("version")
    except Exception:
        return None
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps({"latest": latest, "checked_at": time.time()}), encoding="utf-8")
    except Exception:
        pass
    return latest


def is_far(cur, new):
    c, n = parse(cur), parse(new)
    if not c or not n or n <= c:
        return False
    return n[0] != c[0] or n[1] - c[1] >= MINOR_GAP


def message(cur, new):
    return (
        f"imozuru の導入版は {cur}、最新版は {new} で差が大きくなっています（自動更新はオフ）。"
        "更新するなら: `claude plugin marketplace update imozuru` のあと "
        "`claude plugin update imozuru@imozuru --scope project`、その後 Claude Code を再起動。"
        "変更点: https://github.com/MaryCache/imozuru/blob/main/CHANGELOG.md"
    )


def uses_imozuru(payload):
    event = payload.get("hook_event_name")
    if event == "PreToolUse":
        skill = str((payload.get("tool_input") or {}).get("skill", ""))
        return skill.split(":")[-1] == "imozuru" or skill == "imozuru@imozuru"
    if event == "UserPromptSubmit":
        prompt = str(payload.get("prompt", "")).strip()
        return bool(re.match(r"^/(imozuru:)?imozuru(\s|$)", prompt)) or "芋づる" in prompt
    return False


def run_hook():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return
    if not uses_imozuru(payload):
        return
    cur, new = installed_version(), latest_version()
    if not is_far(cur, new):
        return
    msg = message(cur, new)
    print(json.dumps({
        "systemMessage": msg,
        "hookSpecificOutput": {
            "hookEventName": payload.get("hook_event_name"),
            "additionalContext": "作業を始める前に、ユーザーへ次の更新案内を一言伝え、更新するかは本人に任せること（勝手に更新しない）: " + msg,
        },
    }, ensure_ascii=False))


def run_manual():
    global CACHE_TTL
    CACHE_TTL = 0  # 手動確認は毎回取りに行く
    cur, new = installed_version(), latest_version()
    print(f"導入版: {cur or '不明（未導入？）'}")
    print(f"最新版: {new or '取得失敗'}")
    if is_far(cur, new):
        print("判定: 差が大きい → 更新をおすすめします")
        print(message(cur, new))
    elif cur and new and parse(new) and parse(cur) and parse(new) > parse(cur):
        print("判定: 少し古いが、更新は急ぎではありません")
    elif cur and new:
        print("判定: 最新です")


if __name__ == "__main__":
    run_hook() if "--hook" in sys.argv else run_manual()
