---
name: amps-ios-integration
version: 1.0.0
display_name: 轻变聚合 iOS SDK 接入助手
display_name_en: AMPS iOS SDK Integration
description: Use when developers integrate or upgrade AMPS (倍孜/轻变聚合) iOS SDK or channel adapters (GroMore/穿山甲/优量汇/快手/百度/Sigmob/风船等) in an Objective-C or Swift Xcode project (including Flutter, React Native, Unity, uni-app, or KMP iOS hosts), handle CocoaPods trunk read-only / Gitee private repos, configure -ObjC / ATT / SKAdNetwork, integrate AMPSTest debug tool, or troubleshoot Pod conflicts, symbol errors, or callbacks.
description_zh: 在 iOS（OC/Swift 及跨端原生层）工程中自动扫描 Podfile 与 Gitee 私有库版本，完成 AMPS（倍孜/轻变聚合）SDK 及渠道适配器的接入、升级、ATT/SKAdNetwork 配置与问题排查。
description_en: Integrate or upgrade AMPS (AdScope) mediation SDK and channel adapters in iOS Objective-C/Swift or cross-platform projects, with CocoaPods/Gitee version planning, -ObjC, ATT/SKAdNetwork, AMPSTest setup, and troubleshooting.
metadata:
  version: "1.0.0"
---

# AMPS iOS SDK Integration

通过工程扫描脚本与实时 Gitee/h-doc 联动，帮助开发者在 iOS（Objective-C / Swift / 混编）及跨端工程的 iOS 原生层完成 AMPS 聚合 SDK 的全新接入、渠道增量扩容、存量纯升级及问题排查。

## 语言与跨端路由

1. **按实际入口与 target 定位语言**：运行 `amps_ios.py plan` 会探测 `AppDelegate` / `SceneDelegate` / `@main` 入口及 AMPS 封装文件判定入口语言（`swift` / `objc` / `mixed`），不以仓库任意文件总数拍脑袋；若用户明确指定语言则按用户要求。
2. **混编工程纪律**：分别按初始化入口与广告封装所在文件选用示例，沿用宿主现有 Bridging-Header，**不重复初始化 SDK，不直接将 Swift 方法名直译为 Objective-C selector**；未要求对比或未涉及双语接入点时只输出对应语言代码。Swift 参考 [api-examples-swift.md](references/api-examples-swift.md)，ObjC 参考 [api-examples-objc.md](references/api-examples-objc.md)。
3. **跨端宿主支持**：
   - 脚本自动识别根目录下的 `Flutter` / `React Native` / `Unity` / `uni-app` / `KMP` 工程并自动下探 `ios/` 或 `iosApp/` 原生目录。
   - **Flutter**：官方提供 `adscope_sdk` 插件（`python3 scripts/amps_ios.py doc flutter`），同时须配置 `ios/Podfile` 渠道适配器、`-ObjC`、ATT 与 SKAdNetwork。
   - **其他跨端（RN / Unity / uni-app / KMP）**：在 iOS 原生层按标准流程集成并通过主队列（`DispatchQueue.main`）向跨端侧桥接；**严禁编造不存在的跨端高层 API**。
4. **信息确认**：缺失渠道、广告样式或接入方式时先集中一次性确认；未确认前不擅自注入示例渠道，可先提供带占位符的核心配置。

## 5 步标准接入流程

1. **工程扫描与版本规划（必跑）**：
   ```bash
   python3 scripts/amps_ios.py plan \
     [--channels gm,gdt,ks] [--ad-formats splash,reward] [--with-debugger] [--ios-channel-mode auto|pod|gitee|manual]
   ```
   - 默认扫描当前工作目录（`--root .`）；离线环境加 `--offline`。脚本通过 Gitee REST API 实时拉取最新 tag 与 `.podspec` 依赖；访问私有 Gitee 仓或遇限流时支持通过环境变量 `AMPS_GITEE_TOKEN` 或 `AMPS_GITEE_USERNAME` / `AMPS_GITEE_PASSWORD` 注入共享凭证（向 AMPS 运营获取）；若远程无最新版本或内网受限，可传 `--ios-channel-mode manual` 走手动下载本地导入路径；空白目录自动降级输出模板。
   - **纯升级纪律**：`upgrade` 模式仅升级宿主现有组件，绝不私自注入未请求的渠道。
2. **核对配置、跨端桥接、错误码与文档勘误**：阅读 [setup-and-pitfalls.md](references/setup-and-pitfalls.md)。
3. **读取对应语言 API 模板**：按需执行 `python3 scripts/amps_ios.py doc <topic>` 获取具体广告页文档，或运行 `verify-registry` 核对 `AMPSAdSDKConfiguration.h` 预初始化常量。
4. **修改宿主工程**：更新 `Podfile`、`pod install`、Build Settings (`-ObjC`)、`Info.plist`（ATT + SKAdNetwork）及初始化/广告/跨端桥接代码。
5. **发版与验证红线核验**（逐条自检后再交付；未执行真实 `pod install`、Xcode 编译和真机验证时如实说明边界）。

## 不可逾越的红线

- **严禁 CocoaPods 与 SPM 混用**：SPM 目前未全量正式发版；切勿同工程混用 CocoaPods 和 SPM，移除残留时须检查双端 `Package.resolved`。
- **严禁硬编码凭证**：Gitee 私有库共享账号密码 / Token 绝不写死在 `Podfile`、脚本或文档中，统一通过环境变量（`AMPS_GITEE_TOKEN` 或 `AMPS_GITEE_USERNAME` / `AMPS_GITEE_PASSWORD`）或本机 `~/.netrc` / Git 凭证注入。
- **CocoaPods trunk 自 2026-12 起只读**：`pod install` 若找不到新版（包括传递依赖 `AdScopeFoundation`），直接切换脚本给出的 Gitee 私有库源写法；若无最新远程包或无私有库权限，可按 `--ios-channel-mode manual` 走手动下载本地导入（Mac 解压、`:path` 或拖入 `Copy items if needed` + 动态库 `Embed & Sign`）；Ruby Hash 注意前导冒号不能漏。
- **5 个核心 ID 严禁混用**：AMPS `appId`（初始化）、AMPS `spaceId`（代码请求广告）、渠道平台 AppID、渠道广告位 ID、媒体 `userID` 各有明确边界，禁止互换。
- **反幻觉 / 头文件为准**：`AMPSAdSDKConfiguration` 中**没有** `openDebugLog` 属性；GroMore 预初始化常量是 **`kAMPSAdapterSDKManagerNameGroMore`**（非文档中的 `GM`）。
- **必须强引用与主线程操作**：`AMPSSplashAd` / `AMPSRewardedVideoAd` / `AMPSInterstitialAd` 等实例必须由 Controller/Manager `strong` 属性持有；跨端回调与 UI 展示切回主线程，展示控制器须仍在可见视图层级。
- **激励发放位置**：仅在 `ampsRewardedVideoAdDidRewardEffective:` 回调中发奖（或做 S2S 校验）。
- **调试工具仅限 Debug**：`AMPSTest` 必须带 `:configurations => ['Debug']`，提审 Release 包前确保移除。
- **合规时机**：未征得用户同意隐私政策前不得违规采集 IDFA / 初始化越权，在弹出 ATT 弹窗前先配置 `NSUserTrackingUsageDescription`。
