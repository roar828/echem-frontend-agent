"""JLCEDA Pro 客户端 CLI 封装（Linux）。

复用 cli-test 已验证的启动方式与绕法：
- Xvfb :99 + ELECTRON_DISABLE_SANDBOX=1，GUI 常驻（单独 open --headless 的会话不持久）。
- 客户端路径：hidden_files/cli-test/client/lceda-pro/lceda-pro（未装系统全局）。
- 所有 CLI 输出混有 dbus/GPU 的 stderr 日志：只取 stdout 里第一个 '{' 开始的 JSON。
- invoke 超时 60 s（saveFile 会挂起，自动化里禁用；导出用 arrayBuffer/base64 回传）。
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path

CLIENT = Path.home() / "workspace/goals/eda-agent/hidden_files/cli-test/client/lceda-pro/lceda-pro"
DISPLAY = ":99"
ENV = dict(os.environ, DISPLAY=DISPLAY, ELECTRON_DISABLE_SANDBOX="1")

_JSON_START = re.compile(r"\{", re.S)


def extract_json(text: str):
    """从混有日志的输出里抠出第一个完整 JSON 对象。"""
    m = _JSON_START.search(text)
    if not m:
        raise ValueError(f"no JSON in output: {text[:500]!r}")
    dec = json.JSONDecoder()
    obj, _ = dec.raw_decode(text[m.start():])
    return obj


class LcedaCli:
    def __init__(self, client: Path = CLIENT, run_dir: Path | None = None):
        self.client = str(client)
        self.run_dir = Path(run_dir) if run_dir else None
        self.session_id: str | None = None
        self._step = 0

    # ---- 进程管理 ----
    def _run(self, args, timeout=70):
        p = subprocess.run([self.client, *args], capture_output=True, text=True,
                           env=ENV, timeout=timeout)
        return p.stdout + p.stderr

    def _run_json(self, args, timeout=70):
        return extract_json(self._run(args, timeout=timeout))

    def start(self):
        """启动 Xvfb（如未运行）+ 常驻 GUI，返回 GUI 会话 id。"""
        if not _pgrep("Xvfb :99"):
            subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1280x800x24"],
                             stdout=open("/tmp/echem-xvfb.log", "w"),
                             stderr=subprocess.STDOUT, start_new_session=True)
            time.sleep(3)
        if not _pgrep("lceda-pro"):
            subprocess.Popen([self.client], stdout=open("/tmp/echem-gui.log", "w"),
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             env=ENV, start_new_session=True)
            time.sleep(12)
        doc = self._run_json(["doctor"])
        # 无编辑器时 {"ok":true,"connected":false}；有编辑器时 connected 藏在 value 里
        connected = doc.get("connected")
        if connected is None:
            connected = (doc.get("value") or {}).get("connected")
        if not doc.get("ok") or not connected:
            raise RuntimeError(f"doctor 未连上桥接：{doc}")
        sessions = self._run_json(["session", "list"])["value"]
        alive = [s for s in sessions if s.get("status") == "alive" and not s.get("headless")]
        if not alive:
            raise RuntimeError(f"无 alive 的 GUI 会话：{sessions}")
        self.session_id = alive[0]["sessionId"]
        return self.session_id

    def stop(self):
        try:
            self._run(["stop"], timeout=30)
        except Exception:
            pass
        for pat in ("lceda-pro", "Xvfb :99"):
            _pkill(pat)

    # ---- invoke ----
    def invoke(self, js: str, name: str = "") -> dict:
        """执行一段编辑器 JS，返回 CLI 信封；原始回包同时落盘到 run_dir/step-NN-*.json。"""
        self._step += 1
        tmp = Path(f"/tmp/echem-invoke-{self._step}.js")
        tmp.write_text(js, encoding="utf-8")
        out = self._run(["invoke", "--session", self.session_id, "--code-file", str(tmp)],
                        timeout=70)
        obj = extract_json(out)
        if self.run_dir:
            (self.run_dir / f"step-{self._step:02d}-{name or 'invoke'}.json").write_text(
                json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        return obj

    def invoke_value(self, js: str, name: str = ""):
        obj = self.invoke(js, name)
        if not obj.get("ok"):
            raise RuntimeError(f"invoke 失败 {name}: {obj}")
        return obj.get("value")

    # ---- 工程 ----
    def open_project(self, project_path: str) -> str:
        obj = self._run_json(["open", "--path", project_path, "--headless", "true"])
        sid = obj["value"]["sessionId"]
        # 打开工程后产生新的 headless 会话；后续 invoke 仍用 GUI 会话（桥接共享编辑器状态，
        # cli-test2/3 即如此操作）。记录以备查。
        self.project_session_id = sid
        return sid


def _pgrep(pat: str) -> bool:
    return subprocess.run(["pgrep", "-f", pat], capture_output=True).returncode == 0


def _pkill(pat: str):
    subprocess.run(["pkill", "-f", pat], capture_output=True)
