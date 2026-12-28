# 轻变聚合 iOS SDK 接入助手 (`amps-ios-integration`)

用于 AI Coding Agent（Antigravity / Claude Code / Codex / Cursor 等）的 **AMPS（倍孜 / 轻变聚合）iOS SDK** 接入与升级 Skill。

通过工程扫描脚本与实时 Gitee / 官方文档联动，帮助开发者在 iOS（Objective-C / Swift / 混编）及 Flutter、React Native、Unity、uni-app、KMP 工程的 iOS 原生层完成全新接入、渠道增量扩容、存量纯升级与问题排查。

## 核心能力

- **工程与语言自动识别**：探测 `AppDelegate` / `SceneDelegate` / `@main` 入口及跨端宿主 `ios/` / `iosApp/` 目录，自动路由 Objective-C / Swift 模板。
- **多渠道依赖规划**：支持 CocoaPods、Gitee 私有库及本地手动导入（`--ios-channel-mode auto|pod|gitee|manual`），支持 `--offline` 离线模式。
- **配置与红线核验**：覆盖 `-ObjC`、ATT / `SKAdNetwork`、`AMPSTest` Debug 调试工具、预初始化常量核验及符号冲突 / 回调排查。

## 目录结构

```text
.
├── SKILL.md                          # Skill 主说明与接入红线
├── agents/
│   └── openai.yaml                   # Agent 元数据配置
├── references/
│   ├── api-examples-swift.md         # Swift API 示例
│   ├── api-examples-objc.md          # Objective-C API 示例
│   ├── setup-and-pitfalls.md         # 工程配置、跨端桥接与避坑清单
│   └── registry.json                 # 渠道与文档索引
├── scripts/
│   └── amps_ios.py                   # 工程扫描、版本规划与文档拉取脚本
└── LICENSE
```

## 安装与使用

### 方式一：通过 `skills` CLI 安装

```bash
npx skills add AMPS-SDK-INTEGRATION-SKILLS/iOS
```

### 方式二：手动克隆到项目或全局 Skills 目录

```bash
# 放入当前项目的 .agents/skills/（或 .claude/skills/）
git clone https://github.com/AMPS-SDK-INTEGRATION-SKILLS/iOS.git .agents/skills/amps-ios-integration
```

### 本地直接运行规划脚本（可选）

```bash
python3 scripts/amps_ios.py plan --channels gm,gdt,ks --ad-formats splash,reward
```

> 如需访问私有 Gitee 仓库，请通过环境变量 `AMPS_GITEE_TOKEN`（或 `AMPS_GITEE_USERNAME` / `AMPS_GITEE_PASSWORD`）注入凭证，或追加 `--offline` / `--ios-channel-mode manual`。

## 三端 Skill 仓库

- Android：[AMPS-SDK-INTEGRATION-SKILLS/Android](https://github.com/AMPS-SDK-INTEGRATION-SKILLS/Android)
- iOS：[AMPS-SDK-INTEGRATION-SKILLS/iOS](https://github.com/AMPS-SDK-INTEGRATION-SKILLS/iOS)
- HarmonyOS Next：[AMPS-SDK-INTEGRATION-SKILLS/Harmony](https://github.com/AMPS-SDK-INTEGRATION-SKILLS/Harmony)

## License

[MIT](./LICENSE)
