# iOS Swift API 接入模板

> Swift 工程请在 `<Target>-Bridging-Header.h` 添加 `#import <AMPSAdSDK/AMPSAdSDK.h>`（若 Debug 集成了测试工具可加上 `#if DEBUG / #import <AMPSTest/AMPSTest.h> / #endif`）。所有广告对象必须作为 Controller/Manager 的强引用属性持有。

## 一、初始化（AppDelegate / 启动管理器）

```swift
func initAMPSSDK() {
    let config = AMPSAdSDKManager.sharedInstance().sdkConfiguration
    config.recommend = .open // 合规需要关闭时设为 .close
    config.isUseHttps = true
    // GroMore 真实预初始化常量为 kAMPSAdapterSDKManagerNameGroMore
    config.adapterName = [
        kAMPSAdapterSDKManagerNameGroMore,
        kAMPSAdapterSDKManagerNameGDT,
        kAMPSAdapterSDKManagerNameKS
    ]

    AMPSAdSDKManager.sharedInstance().startAsync(withAppId: "<Your_AMPS_AppId>") { status in
        if status == .success {
            print("[AMPS] init success, sdkVersion=\(AMPSAdSDKManager.sdkVersion())")
        } else {
            print("[AMPS] init status=\(status.rawValue)")
        }
    }
}
```

## 二、开屏广告（兼容 UIWindowScene）

```swift
final class SplashAdCoordinator: NSObject, AMPSSplashAdDelegate {
    private var splashAd: AMPSSplashAd?

    func loadSplash() {
        let cfg = AMPSAdConfiguration()
        cfg.adSize = UIScreen.main.bounds.size
        cfg.timeoutInterval = 5000

        let ad = AMPSSplashAd(spaceId: "<Splash_SpaceId>", adConfiguration: cfg)
        ad.delegate = self
        self.splashAd = ad
        ad.loadSplashAd()
    }

    func ampsSplashAdLoadSuccess(_ splashAd: AMPSSplashAd) {
        guard let window = activeKeyWindow(), window.rootViewController != nil, splashAd.isReadyAd() else {
            return
        }
        splashAd.showSplashView(in: window)
    }

    func ampsSplashAdDidClose(_ splashAd: AMPSSplashAd) {
        splashAd.removeSplashAd()
        self.splashAd = nil
    }

    private func activeKeyWindow() -> UIWindow? {
        UIApplication.shared.connectedScenes
            .compactMap { $0 as? UIWindowScene }
            .flatMap { $0.windows }
            .first { $0.isKeyWindow }
    }
}
```

## 三、激励视频与插屏（AMPSRewardedVideoAd / AMPSInterstitialAd）

```swift
final class VideoAdViewController: UIViewController, AMPSRewardedVideoAdDelegate, AMPSInterstitialAdDelegate {
    private var rewardAd: AMPSRewardedVideoAd?
    private var interstitialAd: AMPSInterstitialAd?

    func loadRewardVideo() {
        let cfg = AMPSAdConfiguration()
        cfg.timeoutInterval = 8000
        cfg.userID = "user_1001"

        let ad = AMPSRewardedVideoAd(spaceId: "<Reward_SpaceId>", adConfiguration: cfg)
        ad.delegate = self
        self.rewardAd = ad
        ad.loadRewardedVideoAd()
    }

    func ampsRewardedVideoAdLoadSuccess(_ rewardedVideoAd: AMPSRewardedVideoAd) {
        if rewardedVideoAd.isReadyAd() {
            rewardedVideoAd.showRewardedVideoAd(withRootViewController: self)
        }
    }

    func ampsRewardedVideoAdDidRewardEffective(_ rewardedVideoAd: AMPSRewardedVideoAd) {
        // 仅在此回调（或配合 S2S 服务端校验）发放奖励
    }

    func ampsRewardedVideoAdDidClose(_ rewardedVideoAd: AMPSRewardedVideoAd) {
        rewardedVideoAd.removeRewardedVideoAd()
        self.rewardAd = nil
    }

    func loadInterstitial() {
        let cfg = AMPSAdConfiguration()
        cfg.adSize = CGSize(width: 300, height: 300)

        let ad = AMPSInterstitialAd(spaceId: "<Interstitial_SpaceId>", adConfiguration: cfg)
        ad.delegate = self
        self.interstitialAd = ad
        ad.loadInterstitialAd()
    }

    func ampsInterstitialAdLoadSuccess(_ interstitialAd: AMPSInterstitialAd) {
        if interstitialAd.isReadyAd() {
            interstitialAd.showInterstitialAd(withRootViewController: self)
        }
    }

    func ampsInterstitialAdDidClose(_ interstitialAd: AMPSInterstitialAd) {
        interstitialAd.removeInterstitialAd()
        self.interstitialAd = nil
    }
}
```

## 四、横幅、信息流、Draw 流与 AMPSTest 速查

- **横幅（`AMPSBannerAd`）**：配置 `cfg.viewController = self` 与 `cfg.adSize` -> `loadBannerAd()` -> `ampsBannerAdLoadSuccess` 取 `bannerAd.bannerView` 挂载；销毁用 `removeBannerAd()`。
- **原生模板 / 自渲染 / Draw 流**：分别为 `AMPSNativeExpressManager`、`AMPSUnifiedNativeManager`、`AMPSDrawAdManager`，加载成功后将返回的视图数组绑定 `delegate`、`viewController = self` 并调用 `render()`。
- **Debug 调试面板（发版前务必清理）**：
  ```swift
  #if DEBUG
  AMPSTestAPI.shared().openTestInterface(from: self, animated: true)
  #endif
  ```
