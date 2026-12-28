# iOS 工程配置、跨端桥接、文档勘误与踩坑指南

## 一、官方文档 vs SDK 头文件实测勘误表（必读）

> 以下条目已直接核对 `AMPSAdSDK` 最新公开头文件，若 `h-doc` 文档写法冲突，**以真实 SDK 头文件和本表为准**：

| 项目 | 常见文档/过时写法 | 真实 SDK 头文件与正确写法 |
| --- | --- | --- |
| GroMore 预初始化常量 | `kAMPSAdapterSDKManagerNameGM` | **`kAMPSAdapterSDKManagerNameGroMore`**（可用 `amps_ios.py verify-registry` 随时复验） |
| Debug 日志开关 | `configuration.openDebugLog = YES` | `AMPSAdSDKConfiguration.h` **无此属性**，切勿生成该代码 |
| 亿帆风船 (`yf`) Pod | `pod 'YFAdsSDK'` | 必须写 `pod 'YFAdsSDK', '<ver>', :subspecs => ['YFAdsSDK']`，否则默认全量拉取 6 个重复第三方渠道 |
| 优推 (`yt`) 系统版本 | 未标明 | `AMPSYTAdapter` 最低要求 **iOS 12.0** |
| 京东局部别名 | 仅认 `AMPSJDAdapter` | 部分历史工程写为 `AMPSJADAdapter`，脚本已自动兼容识别 |

## 二、CocoaPods trunk 只读、私有库凭证与手动下载兜底策略

1. **CocoaPods trunk 只读**：CocoaPods 官方 trunk 自 **2026-12** 起进入只读快照状态，后续 `AMPSAdSDK`、`AdScopeFoundation` 与各适配器新版本均发布至 Gitee 私有库源（或团队自建 CocoaPods Private Spec 源）。
2. **Gitee 私有库源与共享账号安全注入（参考 Android Maven 凭证机制）**：
   - 若主工程 `Podfile` 仍用标准 `pod 'AMPSAdSDK', '<ver>'` 导致 `Unable to find a specification`，请使用 `amps_ios.py plan --ios-channel-mode gitee` 生成的全量 Gitee 私有库源写法（特别留意 `AdScopeFoundation` 传递依赖版本超出 trunk 时须显式声明其私有库源）。
   - **严禁把共享账号密码或 Token 明文写进 `Podfile` 的 URL 中提交到 Git**。向 AMPS 运营获取共享账号/令牌后，按以下方式本地注入：
     - **脚本查询版本**：通过环境变量 `AMPS_GITEE_TOKEN`（推荐）或 `AMPS_GITEE_USERNAME` / `AMPS_GITEE_PASSWORD` 注入（也可通过 `--gitee-token` / `--gitee-user` / `--gitee-pass` 传入）。
     - **`pod install` 拉取私有仓**：配置本机 `~/.netrc`（权限 `chmod 600 ~/.netrc`）或 macOS Keychain Git 凭证：
       ```text
       machine gitee.com
       login <运营提供的共享账号>
       password <运营提供的共享密码或私人令牌>
       ```
   - 严禁漏写 Ruby Symbol 前导冒号（必须 `:git =>`、`:tag =>`、`:configurations => ['Debug']`）。
3. **无最新版本时的手动下载与本地导入兜底路径**：
   - 若 CocoaPods 与 Gitee 均未同步最新版本、或处于内网/无凭证环境，可通过轻变聚合后台、Gitee 仓库或联系 AMPS 运营**手动下载最新本地 SDK 压缩包**（**务必在 Mac 系统下解压**，避免 Windows/非 Mac 解压破坏 `.framework`/`.xcframework` 软链接），并任选以下方式接入：
     - **方式 A（推荐，本地路径 Pod）**：将解压后的 SDK 目录放入 `./LocalPods/`，运行 `amps_ios.py plan --ios-channel-mode manual` 生成 `pod 'AMPSAdSDK', :path => './LocalPods/AMPSAdSDK'` 等声明，保留 CocoaPods 依赖与脚本管理。
     - **方式 B（手动拖入 Xcode）**：将 `.xcframework` / `.framework` 及资源 Bundle 直接拖入工程并勾选 **`Copy items if needed`**；动态库须在 `Targets → General → Frameworks, Libraries, and Embedded Content` 中设为 **`Embed & Sign`**，并确保 `Other Linker Flags` 已配置 `-ObjC` 与所需系统库。

## 三、Xcode 工程与隐私配置

- **Build Settings → Other Linker Flags (`OTHER_LDFLAGS`)**：必须包含 `-ObjC`，否则分类方法无法加载导致运行时 `unrecognized selector`。
- **Swift 项目**：
  - 在 `Bridging-Header.h` 中引入 `#import <AMPSAdSDK/AMPSAdSDK.h>`（若 Debug 使用测试工具，用 `#if DEBUG` 包裹 `#import <AMPSTest/AMPSTest.h>`）。
  - 启用 `UIApplicationSceneManifest`（SceneDelegate）的现代工程，展示开屏广告时需从当前 `UIWindowScene` 获取活跃 `UIWindow`（确保该 window 已绑定 `rootViewController`）。
- **Info.plist**：
  - 配置 `NSUserTrackingUsageDescription`（ATT / IDFA 弹窗提示语）。
  - 同步添加聚合及所选渠道所需的 `SKAdNetworkItems`（详见 `amps_ios.py doc ios14` 与 `ad_network`）。
  - 如需兼容部分 HTTP 素材域名，配置 `NSAppTransportSecurity`。

## 四、跨端工程（Flutter / React Native / Unity / KMP / uni-app）原生接入与桥接要点

| 跨端框架 | 原生底座配置要点 | 桥接与线程安全红线 |
| --- | --- | --- |
| **Flutter** | 1. 优先确认官方插件 `adscope_sdk`（`python3 scripts/amps_ios.py doc flutter`）；<br>2. `ios/Podfile` 仍须配好渠道适配器、`-ObjC`、ATT 与 SKAdNetwork，留意 Flutter 默认 `use_frameworks!` 静态/动态库链接兼容。 | 自建 `MethodChannel` / `FlutterPlatformView` 时广告实例须由插件单例或常驻管理器强引用；展示须在主线程取当前 `window?.rootViewController`（兼容 Scene），不能只用临时局部桥接对象。 |
| **React Native** | 留意 `ios/Podfile` 是否开启 `use_frameworks! :linkage => :static`，确保核心库与渠道适配器无符号冲突且含 `-ObjC`。 | `RCTBridgeModule` / `RCTEventEmitter` 需设 `+ (BOOL)requiresMainQueueSetup { return YES; }` 并在主队列驱动广告 load/show；多生命周期事件通过 `RCTEventEmitter` 发送，避免单次 Promise 多次 resolve 崩溃。 |
| **Unity** | 确认 `Podfile` 准确挂载到 `Unity-iPhone` 与/或 `UnityFramework` target，避免双处链接导致重复符号或缺失适配器。 | 通过 `extern "C"` `.mm` 导出给 C#（`[DllImport("__Internal")]`）；展示控制器使用 `UnityGetGLViewController()`（主线程执行），全屏广告展示/关闭配合 `UnityPause(1)` / `UnityPause(0)` 防止画面和声音冲突。 |
| **KMP / uni-app** | 在 `iosApp/` 或原生动态/静态库工程完成 Pod 集成、Swift/ObjC 桥接及隐私配置。 | 统一由原生强引用管理广告对象，所有加载与展示均切到主队列执行，禁止虚构跨端 SDK 高层接口。 |

## 五、高频报错、错误码与日志排查

### 1. 控制台日志与常见依赖冲突
- Xcode Console 中筛选 `AMPS` / `AdScope`（内部 `CookieAMPSLog` 仅在 `#ifdef DEBUG` 输出）。
- 宿主同时依赖 `YYImage`（尤其是 `YYImage/WebP`）时极易与渠道 SDK 产生符号或 WebP 冲突，建议排查移除或改用兼容图像库。
- **Pod 与 SPM 严禁混用**：若曾尝试 SPM 导致编译冲突，需在 Xcode Package Dependencies 及所有 `Package.resolved` 中彻底清理后再跑 `pod install --repo-update`。
- **广告对象释放**：必须强引用广告对象（`strong` 属性），否则加载期间被释放导致无任何回调。

### 2. 高频聚合错误码与处理策略（核对 `AMPSAdSDKError.h`）

| 错误码 | 常量 / 含义 | 处理原则与排查动作 |
| --- | --- | --- |
| `100400` | `InitFail` 初始化失败 | **勿盲目发广告请求**：检查 AppId、`startAsyncWithAppId` 回调是否返回成功（状态 `4 = FailRepeat` 表示重复初始化或切换了 AppId）。 |
| `100401` | `AdvanceShow` 提前展示 | 广告尚未加载就绪即展示，须等待 LoadSuccess 且校验 `isReadyAd()`。 |
| `200400` | `RepeatRequest` 重复请求 | 同一实例尚有成功未关闭广告或请求中时重复请求，等关闭或失败后再拉取。 |
| `200500` | `AllFail` 全广告源无填充 | 查看 `failAdInfoList` 定位具体渠道失败原因，核对测试环境、瀑布流与广告位状态。 |
| `210400` | `Timeout` 请求超时 | **可退避重试**：检查网络与 `timeoutInterval` 配置。 |
| `210401` | `NotFoundAdSource` 未发现广告源 | **勿重试**：检查广告位 ID 是否正确及后台瀑布流是否配置广告源。 |
| `210402` | `AdTypeError` 广告类型不匹配 | **勿重试**：核对代码中使用的广告类与平台创建的广告位类型是否一致。 |
| `210403` | `InvalidAdSize` 非法尺寸 | **勿重试**：核对传入的 `adSize` 宽高是否为正数（当前主要在 Banner 直载负尺寸时拦截）。 |
| `220400` | `Frequent` 请求过于频繁 | 降低请求频率，避免短时间连续触发 `load`。 |
| `240401` | `CreatAdapterFail` 创建适配器失败 | **勿重试**：检查对应渠道适配器 Pod/依赖是否已完整打入且 `-ObjC` 已开启。 |
| `250500` | `NotFoundSelector` 缺少方法 | 检查核心 SDK 与适配器版本是否成套匹配。 |
| `270600` | `MaterialBlacklisted` 素材黑名单过滤 | 比价前被素材过滤策略拦截，检查屏蔽词/规则配置。 |
| `271400~271402` | `NativeRenderFail` / `MaterialEmpty` / `MaterialUnsupported` | 原生/渲染阶段图片下载或素材类型异常，核对容器视图与素材字段校验。 |
| `290400` | `AdSourceShowFail` 广告源展示失败 | 核对 `window` / `rootViewController` 是否有效及广告是否过期。 |

> 需要查看全部渠道细分错误码表，运行 `python3 scripts/amps_ios.py doc errors`。

## 六、发版前 4 维验收清单

1. **依赖与链接核验**：完成 `pod install` 并编译宿主 target（混编检查 Bridging-Header；跨端检查 `Unity-iPhone`/`UnityFramework` 或 `use_frameworks!`），确认 `-ObjC` 与 SKAdNetwork/ATT 已生效，`AMPSTest` 仅存在于 Debug。
2. **真机与生命周期核验**：使用真机完成冷启动、前后台切换与页面退出释放（`remove*Ad`），验证无强引用泄漏或野指针崩溃。
3. **激励与回调分支核验**：分别验证奖励生效（`ampsRewardedVideoAdDidRewardEffective:`）、失败、跳过与服务端校验路径，严禁关闭即发奖。
4. **ATT 与隐私路径核验**：分别在 ATT 允许 / 拒绝 / 未决定状态下实测，不得强迫或默认全授权。
