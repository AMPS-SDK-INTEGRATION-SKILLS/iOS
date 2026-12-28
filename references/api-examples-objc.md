# iOS Objective-C API 接入模板

> 以下所有类与方法名均直接核对 AMPSAdSDK 公开头文件；如开启 ARC，请务必将广告实例声明为当前类的 `strong` 属性。

## 一、初始化与隐私合规（AppDelegate）

```objc
#import <AMPSAdSDK/AMPSAdSDK.h>

// 用户同意隐私协议后调用初始化
- (void)initAMPSSDK {
    AMPSAdSDKConfiguration *config = [AMPSAdSDKManager sharedInstance].sdkConfiguration;
    config.recommend = AMPSPersonalizedRecommendOpen; // 关闭可传 AMPSPersonalizedRecommendClose
    config.isUseHttps = YES;
    // 可选：按需指定预初始化适配器（注意 GroMore 真实常量为 kAMPSAdapterSDKManagerNameGroMore）
    config.adapterName = @[
        kAMPSAdapterSDKManagerNameGroMore,
        kAMPSAdapterSDKManagerNameGDT,
        kAMPSAdapterSDKManagerNameKS
    ];

    [[AMPSAdSDKManager sharedInstance] startAsyncWithAppId:@"<Your_AMPS_AppId>"
                                                   results:^(AMPSAdSDKInitStatus statusResult) {
        if (statusResult == kAMPSAdSDKInitStatusSuccess) {
            NSLog(@"[AMPS] 初始化成功, SDK Version: %@", [AMPSAdSDKManager sdkVersion]);
        } else {
            NSLog(@"[AMPS] 初始化状态异常: %ld", (long)statusResult);
        }
    }];
}
```

## 二、开屏广告（AMPSSplashAd）

```objc
@interface SplashViewController () <AMPSSplashAdDelegate>
@property (nonatomic, strong) AMPSSplashAd *splashAd;
@end

- (void)loadSplash {
    AMPSAdConfiguration *cfg = [[AMPSAdConfiguration alloc] init];
    cfg.adSize = [UIScreen mainScreen].bounds.size;
    cfg.timeoutInterval = 5000;

    self.splashAd = [[AMPSSplashAd alloc] initWithSpaceId:@"<Splash_SpaceId>" adConfiguration:cfg];
    self.splashAd.delegate = self;
    [self.splashAd loadSplashAd];
}

- (void)ampsSplashAdLoadSuccess:(AMPSSplashAd *)splashAd {
    UIWindow *window = [UIApplication sharedApplication].keyWindow; // 多 Scene 工程请取当前激活 Scene 的 window
    if ([self.splashAd isReadyAd] && window.rootViewController) {
        [self.splashAd showSplashViewInWindow:window];
    }
}

- (void)ampsSplashAdLoadFail:(AMPSSplashAd *)splashAd error:(NSError *)error {
    NSLog(@"[AMPS] 开屏加载失败: %@", error);
}

- (void)ampsSplashAdDidClose:(AMPSSplashAd *)splashAd {
    [self.splashAd removeSplashAd];
    self.splashAd = nil;
}
```

## 三、激励视频（AMPSRewardedVideoAd）

```objc
@interface RewardViewController () <AMPSRewardedVideoAdDelegate>
@property (nonatomic, strong) AMPSRewardedVideoAd *rewardAd;
@end

- (void)loadRewardVideo {
    AMPSAdConfiguration *cfg = [[AMPSAdConfiguration alloc] init];
    cfg.timeoutInterval = 8000;
    cfg.userID = @"user_1001"; // 可选：S2S 服务端验证

    self.rewardAd = [[AMPSRewardedVideoAd alloc] initWithSpaceId:@"<Reward_SpaceId>" adConfiguration:cfg];
    self.rewardAd.delegate = self;
    [self.rewardAd loadRewardedVideoAd];
}

- (void)ampsRewardedVideoAdLoadSuccess:(AMPSRewardedVideoAd *)rewardedVideoAd {
    if ([self.rewardAd isReadyAd]) {
        [self.rewardAd showRewardedVideoAdWithRootViewController:self];
    }
}

- (void)ampsRewardedVideoAdDidRewardEffective:(AMPSRewardedVideoAd *)rewardedVideoAd {
    // 仅在此回调（或结合 S2S 服务端验证）发放奖励
}

- (void)ampsRewardedVideoAdDidClose:(AMPSRewardedVideoAd *)rewardedVideoAd {
    [self.rewardAd removeRewardedVideoAd];
    self.rewardAd = nil;
}
```

## 四、插屏广告（AMPSInterstitialAd）

```objc
@interface InterstitialViewController () <AMPSInterstitialAdDelegate>
@property (nonatomic, strong) AMPSInterstitialAd *interstitialAd;
@end

- (void)loadInterstitial {
    AMPSAdConfiguration *cfg = [[AMPSAdConfiguration alloc] init];
    cfg.adSize = CGSizeMake(300, 300);

    self.interstitialAd = [[AMPSInterstitialAd alloc] initWithSpaceId:@"<Interstitial_SpaceId>" adConfiguration:cfg];
    self.interstitialAd.delegate = self;
    [self.interstitialAd loadInterstitialAd];
}

- (void)ampsInterstitialAdLoadSuccess:(AMPSInterstitialAd *)interstitialAd {
    if ([self.interstitialAd isReadyAd]) {
        [self.interstitialAd showInterstitialAdWithRootViewController:self];
    }
}

- (void)ampsInterstitialAdDidClose:(AMPSInterstitialAd *)interstitialAd {
    [self.interstitialAd removeInterstitialAd];
    self.interstitialAd = nil;
}
```

## 五、横幅、信息流、Draw 流与 AMPSTest 速查

- **横幅（`AMPSBannerAd`）**：`cfg.viewController = self;` 与 `cfg.adSize` 必填 -> `[self.bannerAd loadBannerAd]` -> 在 `ampsBannerAdLoadSuccess:` 中将 `bannerAd.bannerView` 加入父视图；关闭时 `removeBannerAd`。
- **原生模板（`AMPSNativeExpressManager`）**：`loadNativeExpressManager` -> `ampsNativeAdLoadSuccess:` 遍历 `nativeAd.viewsArray`，设 `view.viewController = self` 与 `view.delegate` 并 `[view render]` -> 在 `ampsNativeAdRenderSuccess:` 加入列表。
- **原生自渲染（`AMPSUnifiedNativeManager`）**：`loadUnifiedNativeManager` -> `ampsNativeAdLoadSuccess:` 读取 `nativeAd.adArray`（`AMPSUnifiedNativeAd`）。
- **Draw 流（`AMPSDrawAdManager`）**：`loadDrawAdManager` -> `ampsDrawAdLoadSuccess:` 遍历 `drawVideoAd.drawAdsArray` 并 `[view render]`。
- **Debug 调试工具（上线前移除）**：
  ```objc
  #if DEBUG
  #import <AMPSTest/AMPSTest.h>
  [[AMPSTestAPI shared] openTestInterfaceFromViewController:self animated:YES];
  #endif
  ```
