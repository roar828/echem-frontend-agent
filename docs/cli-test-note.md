# CLI 实测摘要（本机，2026-12-16）

> 完整日志与原始命令输出在本地 `~/workspace/goals/eda-agent/hidden_files/cli-test/`（未进仓库）；
> 本文件是可随仓库发布的摘要，结论与之相符。

## 结论：能跑通

本机 Ubuntu 24.04.5 LTS（x86_64）上，嘉立创 EDA 专业版 Linux 客户端的 CLI 全链路跑通：
`--help` → `doctor` → `doc api` → GUI 常驻桥接 → `invoke` 执行编辑器 JS →
`createProject` 新建本地 `.eprj3` 工程 → `open --path` 打开该工程。
全程 OFFLINE 模式，未登录、未注册、未报名、未提交个人信息。

## 版本

- 客户端：**JLCEDA Pro 4.1.128.eafc08c8**（≥ 要求的 V4.1.70）
- 下载：官方 CDN 直链 `https://image.lceda.cn/files/lceda-pro-linux-x64-4.1.128.zip`
  （312 MB，SHA256 `461d5b2d6003f642ab96b6dc71d80c1dd3196c5829f8ba1ecbc6dfb1f1cb23f5`）
- 客户端未装系统全局、未改 PATH，解压后直接用解压目录下的 `lceda-pro` 可执行文件。

## 已验证的关键点

| 检查 | 结果 |
|---|---|
| `lceda-pro --help` | 退出码 0，版本 `JLCEDA Pro 4.1.128.eafc08c8` |
| `lceda-pro doctor`（编辑器运行中） | `{"ok":true,"connected":true,"bridgeVersion":"4.1.128.eafc08c8","versionMatch":true}` |
| `lceda-pro doc api --search createProject` | 命中 `DMT_Project.createProject` |
| `lceda-pro mode query` | `{"mode":"OFFLINE"}` |
| `invoke` 执行编辑器 JS | 返回 `{"isClient":true,"version":"4.1.128"}` |
| `createProject`（`eprj3`） | 返回 projectUuid，磁盘落盘 `.eprj3` 工程 |

## 必须遵守的启动方式（绕法）

- CLI 只认常驻 GUI + Xvfb：`Xvfb :99` + `ELECTRON_DISABLE_SANDBOX=1`，先让编辑器 GUI 常驻，
  再用 CLI 连桥接操作；单独 `open --headless` 的会话随 CLI 进程退出而消失，
  后续 `invoke` 报 `SESSION_NOT_FOUND`。
- CLI 输出混有 dbus / GPU 的 stderr 日志：只取 stdout 里第一个 `{` 开始的 JSON。
- 导出不用 `saveFile`（会挂起），用 arrayBuffer / base64 回传写盘。
- 半离线在线查库在本机出口代理下全灭；选型走 OFFLINE 本地库 + `supplierId`（C 编号）精确校验。
