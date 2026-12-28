#!/usr/bin/env python3
"""
AMPS iOS SDK 工程扫描、Gitee/Pod 版本查询、文档拉取、常量核验与接入规划工具。

安全与网络边界说明：
1. 仅使用 Python 3 标准库（及本机 curl 工具），无任何第三方依赖，无硬编码账号或密钥。
2. 所有网络请求在发出前均通过 ALLOWED_HOSTS（gitee.com、h-doc.adscope.com.cn）白名单校验，直接调用 Gitee REST API，不依赖本地命令行代理或额外宿主工具。
3. 不向 CocoaPods trunk 等第三方域名发起网络请求。
4. 对宿主工程全程只读扫描，绝不修改任何宿主代码或配置文件，不使用 shell=True。
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ALLOWED_HOSTS: frozenset[str] = frozenset({
    "gitee.com",
    "h-doc.adscope.com.cn",
})

SKIP_DIRS: frozenset[str] = frozenset({
    "Pods",
    "DerivedData",
    "build",
    "Carthage",
    "__pycache__",
})

FORMAT_ALIASES: dict[str, str] = {
    "splash": "splash",
    "开屏": "splash",
    "reward": "reward",
    "rewarded": "reward",
    "rewardvideo": "reward",
    "rewardedvideo": "reward",
    "激励": "reward",
    "激励视频": "reward",
    "interstitial": "interstitial",
    "插屏": "interstitial",
    "banner": "banner",
    "横幅": "banner",
    "native_express": "native_express",
    "nativeexpress": "native_express",
    "express": "native_express",
    "原生模板": "native_express",
    "模板": "native_express",
    "unified_native": "unified_native",
    "unifiednative": "unified_native",
    "native": "unified_native",
    "自渲染": "unified_native",
    "原生自渲染": "unified_native",
    "draw": "draw",
    "draw流": "draw",
}


class SecurityError(RuntimeError):
    """URL 域名不在白名单内时抛出。"""


def validate_url_host(url: str) -> str:
    """严格校验请求 URL 仅使用 https 且域名命中 ALLOWED_HOSTS。"""
    parsed = urllib.parse.urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_HOSTS:
        raise SecurityError(
            f"拒绝访问未授权地址: {url}（仅允许 HTTPS 域名: {', '.join(sorted(ALLOWED_HOSTS))}）"
        )
    return url.strip()


def skill_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def load_registry() -> dict[str, Any]:
    reg_path = skill_dir() / "references" / "registry.json"
    return json.loads(reg_path.read_text(encoding="utf-8"))


def http_get(url: str, headers: dict[str, str] | None = None, timeout: int = 15) -> str:
    """校验白名单后发起 HTTPS GET。"""
    safe_url = validate_url_host(url)
    hdrs = {"User-Agent": "amps-ios-skill/1.0"}
    if headers:
        hdrs.update(headers)

    curl_bin = shutil.which("curl")
    if curl_bin and "h-doc.adscope.com.cn" in safe_url:
        cmd = [curl_bin, "-sSL", "--http1.1", "--max-time", str(timeout)]
        for k, v in hdrs.items():
            cmd.extend(["-H", f"{k}: {v}"])
        cmd.append(safe_url)
        for attempt in range(4):
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 8)
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout
            time.sleep(0.4 * (attempt + 1))

    req = urllib.request.Request(safe_url, headers=hdrs, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def read_text_safe(path: Path, limit: int = 1_024_000) -> str:
    try:
        if path.stat().st_size > limit:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def walk_files(root: Path) -> list[Path]:
    collected: list[Path] = []
    for cur_dir, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS and not d.endswith(".xcframework")]
        for fname in files:
            collected.append(Path(cur_dir) / fname)
    return collected


def parse_version_tuple(ver: str) -> tuple[Any, ...]:
    parts = re.split(r"[.\-_]", ver.strip().lstrip("vV"))
    out: list[Any] = []
    for p in parts:
        if p.isdigit():
            out.append((0, int(p)))
        else:
            out.append((1, p.lower()))
    return tuple(out)


def sort_versions_desc(versions: list[str]) -> list[str]:
    unique = list(dict.fromkeys(v.strip() for v in versions if v and v.strip()))
    return sorted(unique, key=parse_version_tuple, reverse=True)


def normalize_formats(raw: str | None) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    for tok in [t.strip() for t in raw.split(",") if t.strip()]:
        key = re.sub(r"[\s_-]+", "", tok.lower())
        norm = FORMAT_ALIASES.get(tok.lower()) or FORMAT_ALIASES.get(key)
        if not norm:
            raise SystemExit(
                f"未识别的广告样式: {tok}。支持: splash, reward, interstitial, banner, native_express, unified_native, draw"
            )
        if norm not in out:
            out.append(norm)
    return out


def parse_extra_coords(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def resolve_channels(reg: dict[str, Any], raw: str | None, strict: bool = True) -> list[str]:
    if not raw:
        return []
    chan_map = reg["channels"]
    alias_lookup: dict[str, str] = {}
    for code, meta in chan_map.items():
        alias_lookup[code.lower()] = code
        alias_lookup[meta["pod"].lower()] = code
        for al in meta.get("aliases", []):
            alias_lookup[al.lower()] = code

    out: list[str] = []
    unknown: list[str] = []
    for tok in [t.strip() for t in raw.split(",") if t.strip()]:
        c = alias_lookup.get(tok.lower())
        if c:
            if c not in out:
                out.append(c)
        else:
            unknown.append(tok)
    if unknown and strict:
        raise SystemExit(
            f"未识别渠道: {', '.join(unknown)}。若为运营临时测试渠道，请改用 --extra-coords 传入 Pod 名称。"
        )
    return out


def strip_ruby_comments(line: str) -> str:
    in_s = False
    in_d = False
    escaped = False
    for i, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and (in_s or in_d):
            escaped = True
            continue
        if ch == "'" and not in_d:
            in_s = not in_s
        elif ch == '"' and not in_s:
            in_d = not in_d
        elif ch == "#" and not in_s and not in_d:
            return line[:i]
    return line


def parse_podfile(podfile_text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """支持多行 pod '...' 声明的 Podfile 解析器。"""
    cleaned_lines = [strip_ruby_comments(ln) for ln in podfile_text.splitlines()]
    joined_lines: list[str] = []
    buf = ""
    for ln in cleaned_lines:
        s = ln.strip()
        if not s:
            continue
        if buf:
            buf += " " + s
        else:
            buf = s
        if not buf.endswith((",", "\\")):
            joined_lines.append(buf)
            buf = ""
    if buf:
        joined_lines.append(buf)

    sources: list[str] = []
    deps: list[dict[str, Any]] = []
    pod_re = re.compile(r"""^\s*pod\s+['"]([^'"]+)['"]\s*(?:,(.*))?$""")
    src_re = re.compile(r"""^\s*source\s+['"]([^'"]+)['"]""")

    for stmt in joined_lines:
        m_src = src_re.match(stmt)
        if m_src:
            sources.append(m_src.group(1))
            continue
        m_pod = pod_re.match(stmt)
        if not m_pod:
            continue
        name = m_pod.group(1).strip()
        rest = (m_pod.group(2) or "").strip()

        source_type = "pod"
        git_url = ""
        tag = ""
        path_val = ""
        version = ""
        subspecs: list[str] = []

        if ":git" in rest or "git:" in rest:
            source_type = "git"
            mg = re.search(r"""(?::git\s*=>|git:)\s*['"]([^'"]+)['"]""", rest)
            if mg:
                git_url = mg.group(1)
            mt = re.search(r"""(?::tag\s*=>|tag:)\s*['"]([^'"]+)['"]""", rest)
            if mt:
                tag = mt.group(1)
        elif ":path" in rest or "path:" in rest:
            source_type = "path"
            mp = re.search(r"""(?::path\s*=>|path:)\s*['"]([^'"]+)['"]""", rest)
            if mp:
                path_val = mp.group(1)
        else:
            mv = re.match(r"""^['"]([^'"]+)['"]""", rest)
            if mv:
                version = mv.group(1)

        ms = re.search(r"""(?::subspecs\s*=>|subspecs:)\s*\[([^\]]*)\]""", rest)
        if ms:
            subspecs = re.findall(r"""['"]([^'"]+)['"]""", ms.group(1))

        deps.append({
            "name": name,
            "source": source_type,
            "version": version,
            "git": git_url,
            "tag": tag,
            "path": path_val,
            "subspecs": subspecs,
            "raw": stmt,
        })

    return deps, sources


def detect_cross_platform(root: Path) -> dict[str, Any]:
    """识别 Flutter / React Native / Unity / uni-app / KMP 等跨端宿主并定位 iOS 原生目录。"""
    framework = "native"
    details: dict[str, Any] = {}

    pubspec = root / "pubspec.yaml"
    pkg_json = root / "package.json"
    manifest_json = root / "manifest.json"
    if pubspec.is_file():
        framework = "flutter"
        txt = read_text_safe(pubspec)
        details["has_adscope_sdk_plugin"] = bool(re.search(r"^\s*adscope_sdk\s*:", txt, re.M))
    elif pkg_json.is_file() and '"react-native"' in read_text_safe(pkg_json):
        framework = "react-native"
    elif ((root / "Assets").is_dir() and (root / "ProjectSettings").is_dir()) or (root / "Unity-iPhone.xcodeproj").is_dir():
        framework = "unity"
    elif (manifest_json.is_file() and any(k in read_text_safe(manifest_json) for k in ('"uni-app"', '"appid"', '"app-plus"'))) or (root / "uni_modules").is_dir():
        framework = "uni-app"
    elif (root / "shared").is_dir() and (root / "iosApp").is_dir():
        framework = "kmp"

    def _has_ios_markers(path: Path) -> bool:
        if (path / "Podfile").is_file() or (path / "Package.resolved").is_file():
            return True
        return any(p.name.endswith(".xcodeproj") for p in path.iterdir() if p.is_dir())

    native_root = root
    for sub in ("ios", "iosApp"):
        cand = root / sub
        if cand.is_dir() and _has_ios_markers(cand):
            native_root = cand
            break

    return {"framework": framework, "native_root": str(native_root), "details": details}


def detect_entrypoint_language(root: Path, src_files: list[Path]) -> tuple[str, list[str]]:
    """根据实际 AppDelegate/SceneDelegate 启动入口与 AMPS 封装文件判定主要接入语言。"""
    swift_entries: list[str] = []
    objc_entries: list[str] = []
    for sf in src_files:
        if sf.suffix not in {".swift", ".m", ".mm"}:
            continue
        name_low = sf.name.lower()
        txt = read_text_safe(sf)
        is_entry = (
            "appdelegate" in name_low
            or "scenedelegate" in name_low
            or ("@main" in txt and "SwiftUI" in txt)
            or "AMPSAdSDKManager" in txt
            or "startAsyncWithAppId" in txt
            or "startAsync(withAppId" in txt
        )
        if not is_entry:
            continue
        rel = str(sf.relative_to(root))
        if sf.suffix == ".swift":
            swift_entries.append(rel)
        else:
            objc_entries.append(rel)

    if swift_entries and objc_entries:
        return "mixed", swift_entries + objc_entries
    if swift_entries:
        return "swift", swift_entries
    if objc_entries:
        return "objc", objc_entries
    return "unknown", []


def inspect_ios(root: Path, files: list[Path]) -> dict[str, Any]:
    podfiles = [f for f in files if f.name == "Podfile"]
    pbxprojs = [f for f in files if f.name == "project.pbxproj"]
    pkg_resolved = [f for f in files if f.name == "Package.resolved"]
    plists = [f for f in files if f.name == "Info.plist"]
    src_files = [f for f in files if f.suffix in {".swift", ".m", ".mm", ".h"}]
    bridging_headers = [f for f in files if f.name.endswith("Bridging-Header.h")]

    detected = bool(podfiles or pbxprojs or pkg_resolved)
    if not detected:
        return {"detected": False}

    swift_count = sum(1 for f in src_files if f.suffix == ".swift")
    objc_count = sum(1 for f in src_files if f.suffix in {".m", ".mm"})

    pod_deps: list[dict[str, Any]] = []
    pod_sources: list[str] = []
    raw_podfile_errors: list[str] = []
    for pf in podfiles:
        txt = read_text_safe(pf)
        deps, srcs = parse_podfile(txt)
        pod_sources.extend(srcs)
        for d in deps:
            d["file"] = str(pf.relative_to(root))
            pod_deps.append(d)
        # 检测 Podfile 常见语法笔误：:git / :tag 缺少前导冒号
        if re.search(r"""pod\s+['"][^'"]+['"]\s*,\s*(?:git|tag|path)\s*=>""", txt):
            raw_podfile_errors.append(f"{pf.relative_to(root)} 存在 Ruby Hash 笔误（如 `git =>` 缺少冒号，应为 `:git =>`）。")

    has_private_spec_repo = any(
        s for s in pod_sources
        if "cdn.cocoapods.org" not in s and "CocoaPods/Specs" not in s
    )

    # 解析 SPM Package.resolved 及 pbxproj 中的 XCRemoteSwiftPackageReference
    spm_deps: list[dict[str, Any]] = []
    seen_spm: set[str] = set()
    for pr in pkg_resolved:
        try:
            pdata = json.loads(read_text_safe(pr))
            pins = pdata.get("pins") or pdata.get("object", {}).get("pins", [])
            for pin in pins:
                ident = pin.get("identity") or pin.get("package") or ""
                loc = pin.get("location") or pin.get("repositoryURL") or ""
                ver = (pin.get("state") or {}).get("version") or (pin.get("state") or {}).get("revision") or ""
                key = f"{ident}|{loc}".lower()
                if key not in seen_spm:
                    seen_spm.add(key)
                    spm_deps.append({"identity": ident, "location": loc, "version": ver, "file": str(pr.relative_to(root))})
        except Exception:
            pass

    has_objc_flag = False
    deployment_targets: list[str] = []
    for pbx in pbxprojs:
        txt = read_text_safe(pbx)
        if "-ObjC" in txt:
            has_objc_flag = True
        for m in re.finditer(r"IPHONEOS_DEPLOYMENT_TARGET\s*=\s*([0-9.]+)\s*;", txt):
            deployment_targets.append(m.group(1))
        for m in re.finditer(r'repositoryURL\s*=\s*"([^"]+)"', txt):
            url = m.group(1)
            if "adscope" in url.lower() or "amps" in url.lower():
                ident = url.rstrip("/").split("/")[-1].removesuffix(".git")
                key = f"{ident}|{url}".lower()
                if key not in seen_spm:
                    seen_spm.add(key)
                    spm_deps.append({"identity": ident, "location": url, "version": "", "file": str(pbx.relative_to(root))})

    # 只关注 AMPS 相关依赖（保留第三方冲突 Pod 检查）
    amps_pods = [
        d for d in pod_deps
        if d["name"].startswith(("AMPS", "AdScope")) or "adscope" in d.get("git", "").lower() or "amps" in d.get("path", "").lower()
    ]
    all_pod_names = {d["name"]: d for d in pod_deps}

    has_scene_manifest = False
    has_att_desc = False
    skad_count = 0
    for pl in plists:
        try:
            pdata = plistlib.loads(pl.read_bytes())
        except Exception:
            continue
        if isinstance(pdata, dict):
            if "UIApplicationSceneManifest" in pdata:
                has_scene_manifest = True
            if "NSUserTrackingUsageDescription" in pdata:
                has_att_desc = True
            items = pdata.get("SKAdNetworkItems")
            if isinstance(items, list) and len(items) > skad_count:
                skad_count = len(items)

    has_init_call = False
    uses_gm_typo = False
    uses_ampstest_debug = False
    for sf in src_files:
        txt = read_text_safe(sf)
        if "startWithAppId" in txt or "AMPSAdSDKManager" in txt:
            has_init_call = True
        if "kAMPSAdapterSDKManagerNameGM" in txt:
            uses_gm_typo = True
        if "AMPSTestAPI" in txt:
            uses_ampstest_debug = True

    entrypoint_language, entry_files = detect_entrypoint_language(root, src_files)

    warnings: list[str] = list(raw_podfile_errors)
    if amps_pods and any("adscope" in s.get("location", "").lower() or "amps" in s.get("identity", "").lower() for s in spm_deps):
        warnings.append("检测到 CocoaPods 与 SPM 同时引入了 AMPS/AdScope 依赖！严禁混用，务必二选一。")
    if len(pkg_resolved) > 1:
        warnings.append(f"检测到多处 Package.resolved ({len(pkg_resolved)} 个)，清理 SPM 缓存时需同步排查。")
    if pbxprojs and not has_objc_flag:
        warnings.append("Xcode Build Settings 中未检测到 `-ObjC`（OTHER_LDFLAGS），可能导致 Category 找不到方法崩溃。")
    if "YFAdsSDK" in all_pod_names and "YFAdsSDK" not in all_pod_names["YFAdsSDK"].get("subspecs", []):
        warnings.append("`YFAdsSDK` 未显式指定 `:subspecs => ['YFAdsSDK']`，默认全量拉取会引入 6 个重复第三方渠道适配器！")
    if "YYImage" in all_pod_names:
        warnings.append("检测到 Podfile 包含 `YYImage`（常见 `YYImage/WebP` 与广告 SDK 内置组件冲突），若遇符号或 WebP 冲突需排查移除。")
    if uses_gm_typo:
        warnings.append("宿主代码使用了文档笔误常量 `kAMPSAdapterSDKManagerNameGM`，真实头文件常量为 `kAMPSAdapterSDKManagerNameGroMore`。")
    if has_scene_manifest:
        warnings.append("工程启用了 UIApplicationSceneManifest（SceneDelegate），注意通过当前激活 UIWindowScene 获取 keyWindow 与 rootViewController。")
    if plists and not has_att_desc:
        warnings.append("Info.plist 尚未检测到 `NSUserTrackingUsageDescription`（IDFA / ATT 权限说明）。")

    return {
        "detected": True,
        "languages": {"swift": swift_count, "objc": objc_count},
        "entrypoint_language": entrypoint_language,
        "entry_files": entry_files[:6],
        "bridging_headers": [str(b.relative_to(root)) for b in bridging_headers],
        "podfiles": [str(p.relative_to(root)) for p in podfiles],
        "pod_sources": pod_sources,
        "has_private_spec_repo": has_private_spec_repo,
        "pod_deps": amps_pods,
        "all_pod_names": sorted(all_pod_names.keys()),
        "spm_deps": [s for s in spm_deps if "adscope" in s.get("location", "").lower() or "amps" in s.get("identity", "").lower()],
        "deployment_targets": sorted(set(deployment_targets)),
        "has_objc_flag": has_objc_flag,
        "has_scene_manifest": has_scene_manifest,
        "has_att_desc": has_att_desc,
        "skad_count": skad_count,
        "has_init_call": has_init_call,
        "uses_ampstest_debug": uses_ampstest_debug,
        "warnings": warnings,
    }


def detect_existing_channels(pdata: dict[str, Any], reg: dict[str, Any]) -> list[str]:
    channels_map = reg["channels"]
    pod_to_code = {meta["pod"].lower(): code for code, meta in channels_map.items()}
    repo_to_code = {
        meta["git"].rstrip("/").split("/")[-1].removesuffix(".git").lower(): code
        for code, meta in channels_map.items()
    }
    alias_to_code = dict(pod_to_code)
    for code, meta in channels_map.items():
        for alias in meta.get("aliases", []):
            alias_to_code.setdefault(alias.lower(), code)

    def match_ios_name(name: str) -> str | None:
        low = name.lower()
        code = alias_to_code.get(low)
        if code:
            return code
        if low.startswith("amps") and low.endswith("adapter"):
            return alias_to_code.get(low.removeprefix("amps").removesuffix("adapter"))
        return None

    found: list[str] = []
    for dep in pdata.get("pod_deps", []):
        c = match_ios_name(dep.get("name", ""))
        if c and c not in found:
            found.append(c)
    for dep in pdata.get("spm_deps", []):
        ident = dep.get("identity", "")
        loc_repo = dep.get("location", "").rstrip("/").split("/")[-1].removesuffix(".git")
        c = match_ios_name(ident) or match_ios_name(loc_repo) or repo_to_code.get(ident.lower()) or repo_to_code.get(loc_repo.lower())
        if c and c not in found:
            found.append(c)
    return found


def gitee_auth_headers(
    token: str | None = None,
    user: str | None = None,
    password: str | None = None,
) -> dict[str, str]:
    """构造 Gitee 共享账号/Token 鉴权头（仅从参数或环境变量读取，绝不硬编码）。"""
    tok = (token if token is not None else os.environ.get("AMPS_GITEE_TOKEN", "")).strip()
    if tok:
        return {"Authorization": f"token {tok}"}
    u = (user if user is not None else os.environ.get("AMPS_GITEE_USERNAME", "")).strip()
    p = (password if password is not None else os.environ.get("AMPS_GITEE_PASSWORD", "")).strip()
    if u and p:
        raw = base64.b64encode(f"{u}:{p}".encode("utf-8")).decode("ascii")
        return {"Authorization": f"Basic {raw}"}
    return {}


def parse_gitee_owner_repo(git_url: str) -> tuple[str, str] | None:
    safe_url = validate_url_host(git_url)
    parsed = urllib.parse.urlparse(safe_url)
    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(parts) >= 2:
        return parts[0], parts[1].removesuffix(".git")
    return None


def fetch_repo_tags(repo_url: str, auth_headers: dict[str, str] | None = None) -> list[str]:
    """通过 Gitee v5 REST API 获取仓库 Tag 列表（受 ALLOWED_HOSTS 白名单限制）。"""
    parsed = parse_gitee_owner_repo(repo_url)
    if not parsed:
        return []
    owner, repo = parsed
    api_url = f"https://gitee.com/api/v5/repos/{owner}/{repo}/tags?sort=updated&direction=desc&per_page=100"
    raw = http_get(api_url, headers=auth_headers, timeout=15)
    arr = json.loads(raw)
    if isinstance(arr, list):
        return [item.get("name", "") for item in arr if isinstance(item, dict) and item.get("name")]
    return []


def split_pod_and_spm_tags(tags: list[str]) -> tuple[list[str], list[str]]:
    pod_tags: list[str] = []
    spm_tags: list[str] = []
    for t in tags:
        clean = t.strip().lstrip("vV")
        if "spm" in t.lower() or clean.startswith("0."):
            spm_tags.append(t)
        elif re.fullmatch(r"\d+(?:\.\d+)+", clean):
            pod_tags.append(t)
    return sort_versions_desc(pod_tags), sort_versions_desc(spm_tags)


def fetch_podspec_info(
    git_url: str,
    pod_name: str,
    tag: str,
    auth_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    parsed = parse_gitee_owner_repo(git_url)
    if not parsed or not tag:
        return {}
    owner, repo = parsed
    raw_url = f"https://gitee.com/{owner}/{repo}/raw/{urllib.parse.quote(tag)}/{pod_name}.podspec"
    try:
        text = http_get(raw_url, headers=auth_headers, timeout=12)
    except Exception:
        return {}

    deps: list[str] = []
    for m in re.finditer(r"""\.dependency\s+['"]([^'"]+)['"]\s*(?:,\s*(['"][^'"]+['"](?:\s*,\s*['"][^'"]+['"])*))?""", text):
        dep_name = m.group(1)
        constr = re.findall(r"""['"]([^'"]+)['"]""", m.group(2) or "")
        deps.append(f"{dep_name} ({', '.join(constr)})" if constr else dep_name)

    min_ios = ""
    m_plat = re.search(r"""\.platform\s*=\s*:ios\s*,\s*['"]([^'"]+)['"]""", text)
    if m_plat:
        min_ios = m_plat.group(1)
    if not min_ios:
        m_dt = re.search(r"""\.ios\.deployment_target\s*=\s*['"]([^'"]+)['"]""", text)
        if m_dt:
            min_ios = m_dt.group(1)

    return {"dependencies": deps, "min_ios": min_ios}


def inspect_gitee_pod_entry(
    pod_name: str,
    git_url: str,
    auth_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    tags = fetch_repo_tags(git_url, auth_headers=auth_headers)
    pod_tags, spm_tags = split_pod_and_spm_tags(tags)
    latest_pod = pod_tags[0] if pod_tags else ""
    spec_info = fetch_podspec_info(git_url, pod_name, latest_pod, auth_headers=auth_headers) if latest_pod else {}

    return {
        "pod": pod_name,
        "git": git_url,
        "latest_pod_tag": latest_pod,
        "recent_pod_tags": pod_tags[:6],
        "latest_spm_tag": spm_tags[0] if spm_tags else "",
        "podspec_dependencies": spec_info.get("dependencies", []),
        "min_ios": spec_info.get("min_ios", ""),
        "pod_in_trunk": None,
        "latest_trunk_version": None,
    }


def fetch_ios_versions(
    reg: dict[str, Any],
    channels: list[str],
    with_debugger: bool,
    extra_coords: list[str],
    auth_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    core_repos = reg["core_repos"]
    core_out: dict[str, Any] = {
        "AMPSAdSDK": inspect_gitee_pod_entry("AMPSAdSDK", core_repos["AMPSAdSDK"]["git"], auth_headers=auth_headers),
        "AdScopeFoundation": inspect_gitee_pod_entry("AdScopeFoundation", core_repos["AdScopeFoundation"]["git"], auth_headers=auth_headers),
    }
    if with_debugger:
        core_out["AMPSTest"] = inspect_gitee_pod_entry("AMPSTest", core_repos["AMPSTest"]["git"], auth_headers=auth_headers)

    chan_out: dict[str, Any] = {}
    for c in channels:
        meta = reg["channels"][c]
        chan_out[c] = inspect_gitee_pod_entry(meta["pod"], meta["git"], auth_headers=auth_headers)

    extra_out: dict[str, Any] = {}
    for raw_c in extra_coords:
        if raw_c.startswith("https://"):
            repo_name = raw_c.rstrip("/").split("/")[-1].removesuffix(".git")
            extra_out[repo_name] = inspect_gitee_pod_entry(repo_name, raw_c, auth_headers=auth_headers)
        else:
            guess_git = f"https://gitee.com/adscope_admin/{raw_c}.git"
            try:
                extra_out[raw_c] = inspect_gitee_pod_entry(raw_c, guess_git, auth_headers=auth_headers)
            except Exception:
                extra_out[raw_c] = {"pod": raw_c, "git": "", "latest_pod_tag": "", "pod_in_trunk": False}

    return {"core": core_out, "channels": chan_out, "extra_channels": extra_out}


def clean_doc_text(raw: str) -> str:
    """提取 h-doc 正文 Markdown/文本，完整保留代码块。"""
    body = ""
    title = ""
    m_nuxt = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>([\s\S]*?)</script>', raw)
    if m_nuxt:
        try:
            arr = json.loads(m_nuxt.group(1))
            if isinstance(arr, list):
                for item in arr:
                    if (
                        isinstance(item, str)
                        and len(item) > 120
                        and not item.lstrip().startswith(("{", "[", "<", "http"))
                        and ("## " in item or "```" in item or "|:---" in item)
                    ):
                        return item.strip()
                for item in arr:
                    if isinstance(item, str) and item.startswith('{"data":') and '"published_time"' in item:
                        try:
                            d = json.loads(item).get("data", {})
                        except Exception:
                            continue
                        if isinstance(d, dict):
                            title = str(d.get("name") or "")
                            content = d.get("content") or d.get("md_content") or d.get("body")
                            if isinstance(content, str) and content.strip():
                                body = content.strip()
                                break
        except Exception:
            pass

    if not body:
        m_art = re.search(r"<article\b[^>]*>([\s\S]*?)</article>", raw, re.I)
        if m_art:
            body = m_art.group(1)
        else:
            m_prev = re.search(r'<div[^>]*id="preview-only-preview"[^>]*>([\s\S]*?)</div>\s*</div>\s*</div>', raw, re.I)
            body = m_prev.group(1) if m_prev else raw

    body = re.sub(r'<div class="md-editor-code-head">[\s\S]*?</div>\s*</div>', "\n", body, flags=re.I)
    body = re.sub(r"<span rn-wrapper[^>]*>[\s\S]*?</span>\s*</span>", "", body, flags=re.I)
    fenced_blocks: list[str] = []

    def _save_fenced(match: re.Match[str]) -> str:
        inner = re.sub(r"</?(?:span|code)(?=[\s/>])[^>]*>", "", match.group(0), flags=re.I)
        fenced_blocks.append(html.unescape(inner))
        return f"\n@@FENCED_BLOCK_{len(fenced_blocks) - 1}@@\n"

    body = re.sub(r"```[\s\S]*?```", _save_fenced, body)

    def _save_pre(match: re.Match[str]) -> str:
        inner = re.sub(r"</?(?:code|span)(?=[\s/>])[^>]*>", "", match.group(1), flags=re.I)
        fenced_blocks.append("```\n" + html.unescape(inner).strip() + "\n```")
        return f"\n@@FENCED_BLOCK_{len(fenced_blocks) - 1}@@\n"

    body = re.sub(r"<pre\b[^>]*>([\s\S]*?)</pre>", _save_pre, body, flags=re.I)
    body = re.sub(r"<br\s*/?>", "\n", body, flags=re.I)
    body = re.sub(
        r"</?(?:p|div|center|font|span|u|strong|em|b|i|a|ul|ol|li|section|header|footer|h[1-6]|table|thead|tbody|tr|td|th|blockquote|code)(?=[\s/>])[^>]*>",
        "\n",
        body,
        flags=re.I,
    )
    body = html.unescape(body)

    for idx, blk in enumerate(fenced_blocks):
        body = body.replace(f"@@FENCED_BLOCK_{idx}@@", blk)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if title and not body.startswith("# "):
        return f"# {title}\n\n{body}"
    return body


def resolve_doc_slug(reg: dict[str, Any], target: str) -> tuple[str, str]:
    topics = reg["hdoc"]["topics"]
    low = target.strip().lower()
    for k, slug in topics.items():
        if low == k.lower() or low == slug.lower():
            return k, slug
    return target, target.strip()


def cmd_inspect(args: argparse.Namespace) -> None:
    root = Path(args.root).resolve()
    cp = detect_cross_platform(root)
    native_root = Path(cp["native_root"])
    files = walk_files(native_root)
    pdata = inspect_ios(native_root, files)
    pdata["cross_platform"] = cp
    reg = load_registry()
    if pdata.get("detected"):
        pdata["existing_channels"] = detect_existing_channels(pdata, reg)
    if args.format == "json":
        print(json.dumps({"root": str(root), "ios": pdata}, ensure_ascii=False, indent=2))
        return
    if not pdata.get("detected"):
        print(f"在 {root}（宿主类型: {cp['framework']}）未检测到 iOS 工程特征文件。")
        return
    print(f"iOS 工程: {native_root} (宿主类型: {cp['framework']})")
    print(f"- 入口语言: {pdata.get('entrypoint_language', 'unknown')} | 文件统计: Swift {pdata['languages']['swift']} / ObjC {pdata['languages']['objc']}")
    print(f"- 私有 Spec 源: {pdata['has_private_spec_repo']} | -ObjC: {pdata['has_objc_flag']} | SceneManifest: {pdata['has_scene_manifest']}")
    print(f"- 已安装 AMPS Pods: {[d['name'] for d in pdata.get('pod_deps', [])]}")
    print(f"- 已识别渠道: {', '.join(pdata.get('existing_channels', [])) or '无'}")
    if pdata.get("warnings"):
        print("- 工程告警:")
        for w in pdata["warnings"]:
            print(f"  * {w}")


def cmd_versions(args: argparse.Namespace) -> None:
    reg = load_registry()
    chans = resolve_channels(reg, args.channels, strict=True) if args.channels else []
    extras = parse_extra_coords(args.extra_coords)
    auth_hdrs = gitee_auth_headers(args.gitee_token, args.gitee_user, args.gitee_pass)
    res = fetch_ios_versions(reg, chans, args.with_debugger, extras, auth_headers=auth_hdrs)
    if args.format == "json":
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    for name, info in res["core"].items():
        print(f"- {name}: Pod={info['latest_pod_tag']} | SPM={info['latest_spm_tag']} | deps={info.get('podspec_dependencies', [])}")
    for c, info in res["channels"].items():
        print(f"- {c} ({info['pod']}): Pod={info['latest_pod_tag']} | deps={info.get('podspec_dependencies', [])}")
    for nm, info in res["extra_channels"].items():
        print(f"- extra ({nm}): Pod={info.get('latest_pod_tag', '')}")


def cmd_doc(args: argparse.Namespace) -> None:
    reg = load_registry()
    label, slug = resolve_doc_slug(reg, args.target)
    base_url = reg["hdoc"]["base_url"].rstrip("/")
    url = f"{base_url}/{slug}"
    raw = http_get(url, timeout=18)
    print(f"# {label} ({url})\n")
    print(raw if args.raw else clean_doc_text(raw))


def cmd_verify_registry(args: argparse.Namespace) -> None:
    reg = load_registry()
    auth_hdrs = gitee_auth_headers(args.gitee_token, args.gitee_user, args.gitee_pass)
    sdk_git = reg["core_repos"]["AMPSAdSDK"]["git"]
    tags = fetch_repo_tags(sdk_git, auth_headers=auth_hdrs)
    pod_tags, _ = split_pod_and_spm_tags(tags)
    if not pod_tags:
        raise SystemExit("未能从 Gitee 获取 AMPSAdSDK tag")
    latest_tag = pod_tags[0]

    tree_url = f"https://gitee.com/api/v5/repos/adscope/amps-ad-sdk/git/trees/{urllib.parse.quote(latest_tag)}?recursive=1"
    tree_data = json.loads(http_get(tree_url, headers=auth_hdrs, timeout=15))
    cfg_path = ""
    for node in tree_data.get("tree", []):
        p = node.get("path", "")
        if p.endswith("AMPSAdSDKConfiguration.h"):
            cfg_path = p
            break
    if not cfg_path:
        raise SystemExit(f"在 AMPSAdSDK@{latest_tag} 未找到 AMPSAdSDKConfiguration.h")

    raw_url = f"https://gitee.com/adscope/amps-ad-sdk/raw/{urllib.parse.quote(latest_tag)}/{cfg_path}"
    hdr_text = http_get(raw_url, headers=auth_hdrs, timeout=15)
    header_consts = re.findall(r"\b(kAMPSAdapterSDKManagerName[A-Za-z0-9_]+)\b", hdr_text)
    header_consts = list(dict.fromkeys(header_consts))

    reg_consts = {
        c: meta["manager_const"]
        for c, meta in reg["channels"].items()
        if meta.get("manager_const")
    }
    missing_in_reg = [c for c in header_consts if c not in reg_consts.values()]
    unknown_in_hdr = {k: v for k, v in reg_consts.items() if v not in header_consts}

    report = {
        "sdk_tag": latest_tag,
        "header_path": cfg_path,
        "header_constants": header_consts,
        "registry_constants": reg_consts,
        "missing_in_registry": missing_in_reg,
        "unknown_in_header": unknown_in_hdr,
    }
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"AMPSAdSDK@{latest_tag} ({cfg_path})")
        print(f"- 头文件预初始化常量 ({len(header_consts)}): {', '.join(header_consts)}")
        print(f"- registry 漏录: {missing_in_reg or '无'}")
        print(f"- registry 与头文件不匹配: {unknown_in_hdr or '无'}")
    if missing_in_reg or unknown_in_hdr:
        raise SystemExit(1)


def build_ios_plan(
    pdata: dict[str, Any],
    reg: dict[str, Any],
    target_channels: list[str],
    ad_formats: list[str],
    versions: dict[str, Any] | None,
    with_debugger: bool,
    extra_coords: list[str],
    ios_channel_mode: str,
) -> tuple[list[str], dict[str, str], list[str]]:
    advisories: list[str] = list(pdata.get("warnings", []))
    snippets: dict[str, str] = {}
    doc_cmds: list[str] = []

    if ios_channel_mode == "spm":
        advisories.append("iOS SPM 通道目前尚未正式全量发布，当前优先按 CocoaPods（公有源 / Gitee 私有库源）生成方案。")
        eff_mode = "auto"
    elif ios_channel_mode == "git":
        eff_mode = "gitee"
    else:
        eff_mode = ios_channel_mode

    pod_deps = pdata.get("pod_deps", [])
    has_private_spec = bool(pdata.get("has_private_spec_repo"))
    existing_git_pods = {d.get("name") for d in pod_deps if d.get("source") == "git"}
    existing_all_git = bool(pod_deps) and all(d.get("source") == "git" for d in pod_deps)

    if eff_mode == "auto":
        eff_mode = "gitee" if existing_all_git else "pod"

    core_repos = reg["core_repos"]
    chan_map = reg["channels"]
    core_vers = (versions or {}).get("core", {})

    sdk_info = core_vers.get("AMPSAdSDK", {})
    sdk_pod_tag = sdk_info.get("latest_pod_tag") or "<AMPSAdSDK_Version>"
    fnd_info = core_vers.get("AdScopeFoundation", {})
    fnd_pod_tag = fnd_info.get("latest_pod_tag") or "<AdScopeFoundation_Version>"
    test_info = core_vers.get("AMPSTest", {})
    test_tag = test_info.get("latest_pod_tag") or "<AMPSTest_Version>"

    req_fnd_ver: str | None = None
    for dep_str in sdk_info.get("podspec_dependencies", []):
        m_fnd = re.match(r"^AdScopeFoundation\s*\(([^)]+)\)", dep_str)
        if m_fnd:
            m_num = re.search(r"\d+(?:\.\d+)+", m_fnd.group(1))
            if m_num:
                req_fnd_ver = m_num.group(0)
                break
    fnd_trunk_ver = fnd_info.get("latest_trunk_version")
    need_explicit_fnd_git = bool(
        "AdScopeFoundation" in existing_git_pods
        or (
            versions is not None
            and not has_private_spec
            and req_fnd_ver
            and (
                fnd_info.get("pod_in_trunk") is False
                or (fnd_trunk_ver and parse_version_tuple(req_fnd_ver) > parse_version_tuple(fnd_trunk_ver))
            )
        )
    )

    targets_dt = [float(x) for x in pdata.get("deployment_targets", []) if re.fullmatch(r"\d+(?:\.\d+)?", x)]
    min_dt = min(targets_dt) if targets_dt else None

    for c in target_channels:
        meta = chan_map[c]
        if meta.get("pod_caveat"):
            advisories.append(f"`{c}` 注意事项：{meta['pod_caveat']}")
        req_min = meta.get("min_ios") or (versions or {}).get("channels", {}).get(c, {}).get("min_ios")
        if req_min and min_dt is not None and re.fullmatch(r"\d+(?:\.\d+)?", req_min) and min_dt < float(req_min):
            advisories.append(f"`{meta['pod']}` 最低要求 iOS {req_min}，当前工程检测到部署目标 {min_dt}。")

    git_required_pods: list[str] = []

    def format_pod_entry(
        pod_name: str,
        git_url: str,
        tag: str,
        v_info: dict[str, Any],
        force_git: bool,
        extra_opts: str = "",
        comment: str = "",
    ) -> str:
        in_trunk = v_info.get("pod_in_trunk")
        trunk_ver = v_info.get("latest_trunk_version")
        must_use_git = (
            force_git
            or (pod_name in existing_git_pods)
            or (versions is not None and in_trunk is False and not has_private_spec)
        )
        note_parts = [comment] if comment else []
        if must_use_git:
            if not force_git and pod_name not in existing_git_pods and versions is not None and in_trunk is False:
                git_required_pods.append(pod_name)
                note_parts.append(f"trunk 停留在 {trunk_ver}" if trunk_ver else "走 Gitee 私有库")
            suffix = f" # {' | '.join(note_parts)}" if note_parts else ""
            return f"pod '{pod_name}', :git => '{git_url}', :tag => '{tag}'{extra_opts}{suffix}"
        suffix = f" # {' | '.join(note_parts)}" if note_parts else ""
        return f"pod '{pod_name}', '{tag}'{extra_opts}{suffix}"

    def collect_pod_lines(force_git: bool) -> list[str]:
        lines_out: list[str] = []
        if need_explicit_fnd_git or force_git:
            target_fnd_tag = req_fnd_ver or fnd_pod_tag
            lines_out.append(
                f"pod 'AdScopeFoundation', :git => '{core_repos['AdScopeFoundation']['git']}', :tag => '{target_fnd_tag}' # AMPSAdSDK 传递依赖基础库"
            )
        lines_out.append(
            format_pod_entry("AMPSAdSDK", core_repos["AMPSAdSDK"]["git"], sdk_pod_tag, sdk_info, force_git)
        )
        for c in target_channels:
            meta = chan_map[c]
            c_info = (versions or {}).get("channels", {}).get(c, {})
            pod_t = c_info.get("latest_pod_tag") or "<最新版本号>"
            deps = c_info.get("podspec_dependencies", [])
            dep_comment = f"{meta['name']} | 依赖: {', '.join(deps)}" if deps else meta["name"]
            lines_out.append(format_pod_entry(meta["pod"], meta["git"], pod_t, c_info, force_git, comment=dep_comment))
            if c == "yf":
                lines_out.append("pod 'YFAdsSDK', '6.1.6.0', :subspecs => ['YFAdsSDK'] # 必须显式指定 subspecs")
        for pod_nm, item in ((versions or {}).get("extra_channels") or {}).items():
            pod_t = item.get("latest_pod_tag") or "<Tag>"
            lines_out.append(
                format_pod_entry(
                    pod_nm,
                    item.get("git") or f"<私有库地址/{pod_nm}.git>",
                    pod_t,
                    item,
                    True,
                    comment="运营临时渠道",
                )
            )
        if with_debugger:
            lines_out.append(
                format_pod_entry(
                    "AMPSTest",
                    core_repos["AMPSTest"]["git"],
                    test_tag,
                    test_info,
                    True,
                    extra_opts=", :configurations => ['Debug']",
                    comment="仅Debug调试，上线前彻底移除",
                )
            )
        return lines_out

    def collect_manual_local_pod_lines() -> list[str]:
        manual_lines: list[str] = [
            "# 将从轻变聚合后台 / Gitee 仓库手动下载并在 Mac 下解压的 SDK 目录放入 ./LocalPods/",
            "pod 'AdScopeFoundation', :path => './LocalPods/AdScopeFoundation'",
            "pod 'AMPSAdSDK', :path => './LocalPods/AMPSAdSDK'",
        ]
        for c in target_channels:
            meta = chan_map[c]
            manual_lines.append(
                f"pod '{meta['pod']}', :path => './LocalPods/{meta['pod']}' # {meta['name']}（三方渠道 SDK 可继续走 Pod 或同法本地导入）"
            )
            if c == "yf":
                manual_lines.append("pod 'YFAdsSDK', '6.1.6.0', :subspecs => ['YFAdsSDK'] # 必须显式指定 subspecs")
        if with_debugger:
            manual_lines.append(
                "pod 'AMPSTest', :path => './LocalPods/AMPSTest', :configurations => ['Debug'] # 仅Debug调试，上线前彻底移除"
            )
        return manual_lines

    if eff_mode == "manual":
        advisories.append(
            "手动下载/本地导入模式：请从轻变聚合后台、Gitee 仓库或联系 AMPS 运营获取最新 SDK 压缩包，务必在 Mac 下解压；可采用下方本地 `:path` Pod 写法，或直接拖入 `.xcframework`/`.framework` 到 Xcode（勾选 Copy items if needed，动态库设为 Embed & Sign，并确保 `-ObjC`）。"
        )
        snippets["Podfile (本地路径 Pod 手动导入写法)"] = "\n".join(collect_manual_local_pod_lines())
    elif eff_mode == "gitee":
        snippets["Podfile (Gitee 私有库源统一写法)"] = "\n".join(collect_pod_lines(force_git=True))
    else:
        primary_lines = collect_pod_lines(force_git=False)
        if has_private_spec:
            advisories.append("检测到 Podfile 已配置自定义私有 Spec 源：默认使用标准 `pod` 声明，未同步新 tag 的单个组件可切换下方 Gitee 私有库写法。")
            snippets["Podfile (优先 Pod / 私有 Spec 源写法)"] = "\n".join(primary_lines)
        else:
            if git_required_pods:
                advisories.append(
                    f"CocoaPods trunk 自 2026-12 起只读，`{', '.join(git_required_pods)}` 已自动切换为 Gitee 私有库源码源写法。"
                )
            else:
                advisories.append(
                    "CocoaPods trunk 自 2026-12 起进入只读状态：若 `pod install` 提示找不到最新版本，请直接使用下方【全量 Gitee 私有库源统一写法】或仅将缺失 Pod 切换至 Gitee 私有库源；若无最新远程包或内网受限，可走手动下载本地导入。"
                )
            snippets["Podfile (标准 Pod / 按需 Gitee 私有库源)"] = "\n".join(primary_lines)
        uniform_git_lines = collect_pod_lines(force_git=True)
        if uniform_git_lines != primary_lines:
            snippets["Podfile (全量 Gitee 私有库源统一写法)"] = "\n".join(uniform_git_lines)

    if eff_mode != "manual":
        snippets["Gitee 私有库共享账号配置 (~/.netrc，严禁写进 Podfile)"] = (
            "# 方式1：本机 ~/.netrc（权限 chmod 600 ~/.netrc），供 pod install 拉取私有 Gitee 仓\n"
            "machine gitee.com\n"
            "login <运营提供的共享账号>\n"
            "password <运营提供的共享密码或私人令牌>\n\n"
            "# 方式2：脚本查版本时通过环境变量注入（参考 Android AMPS_MAVEN_* 模式）\n"
            "export AMPS_GITEE_TOKEN=<运营提供的Token>  # 或 AMPS_GITEE_USERNAME / AMPS_GITEE_PASSWORD"
        )
        if versions is None or not sdk_info.get("latest_pod_tag"):
            advisories.append(
                "当前未拉取到最新远程版本（离线或 Gitee 鉴权/网络受限）：可使用下方【本地路径 Pod 手动导入写法】，或联系运营/前往轻变后台手动下载最新 `.xcframework` 后在 Mac 解压拖入 Xcode（勾选 Copy items if needed，动态库设 Embed & Sign）。"
            )
            snippets["Podfile (兜底：手动下载本地路径 Pod 写法)"] = "\n".join(collect_manual_local_pod_lines())

    mgr_consts = [chan_map[c]["manager_const"] for c in target_channels if chan_map[c].get("manager_const")]
    entry_lang = pdata.get("entrypoint_language", "unknown")
    if entry_lang == "swift":
        is_swift_dominant = True
    elif entry_lang == "objc":
        is_swift_dominant = False
    else:
        is_swift_dominant = pdata["languages"]["swift"] > 0 and pdata["languages"]["objc"] == 0

    if mgr_consts:
        if is_swift_dominant:
            snippets["AMPSAdSDKConfiguration.adapterName (Swift 按需预初始化)"] = (
                "config.adapterName = [\n    " + ",\n    ".join(mgr_consts) + "\n]"
            )
        else:
            snippets["AMPSAdSDKConfiguration.adapterName (ObjC 按需预初始化)"] = (
                "config.adapterName = @[\n    " + ",\n    ".join(mgr_consts) + "\n];"
            )

    topics = reg["hdoc"]["topics"]
    for fmt in ad_formats:
        if fmt in topics:
            doc_cmds.append(f"python3 scripts/amps_ios.py doc {topics[fmt]}")
    doc_cmds.append(f"python3 scripts/amps_ios.py doc {topics['compat']}")

    cp = pdata.get("cross_platform") or {}
    fw = cp.get("framework", "native")
    if fw == "flutter":
        has_plug = cp.get("details", {}).get("has_adscope_sdk_plugin")
        plug_note = "已检测到 `adscope_sdk`" if has_plug else "如需在 Dart 层调用官方跨端插件，可引入 `flutter pub add adscope_sdk`"
        advisories.append(
            f"Flutter 跨端提醒：{plug_note}；同时 `ios/Podfile` 仍须配好渠道适配器、`-ObjC`、ATT 与 SKAdNetwork，留意 Flutter 默认 `use_frameworks!` 静态/动态库兼容与主线程（`DispatchQueue.main.async`）调用。"
        )
        doc_cmds.append("python3 scripts/amps_ios.py doc flutter")
    elif fw == "react-native":
        advisories.append(
            "React Native 跨端提醒：留意 `ios/Podfile` 中 `use_frameworks! :linkage => :static` 兼容性；在 `RCTBridgeModule`/`RCTEventEmitter` 中设 `requiresMainQueueSetup` 返回 `YES` 并使用主队列，强引用广告实例防跨桥释放。"
        )
    elif fw == "unity":
        advisories.append(
            "Unity 跨端提醒：Podfile 需准确挂载到 `Unity-iPhone` / `UnityFramework` target 防符号重复或缺失；通过 `extern \"C\"` `.mm` 桥接并用 `UnityGetGLViewController()` 展示，全屏广告展示/关闭配合 `UnityPause(1)` / `UnityPause(0)`。"
        )
    elif fw in {"uni-app", "kmp"}:
        advisories.append(
            f"{fw} 跨端提醒：先在 iOS 原生层（如 `{cp.get('native_root', '.')}`）完成 Pod/Swift/ObjC 集成与强引用管理，再通过主线程桥接至上层，禁止编造不存在的跨端 SDK API。"
        )

    if entry_lang == "mixed" or (pdata.get("bridging_headers") and pdata["languages"]["objc"] > 0 and pdata["languages"]["swift"] > 0):
        advisories.append("OC/Swift 混编提醒：按初始化入口与广告封装所在文件选用对应示例，沿用宿主 Bridging-Header，切勿重复初始化，也不要硬把 Swift 方法名翻译成 ObjC selector。")

    return advisories, snippets, list(dict.fromkeys(doc_cmds))


def cmd_plan(args: argparse.Namespace) -> None:
    reg = load_registry()
    root = Path(args.root).resolve()
    cp = detect_cross_platform(root)
    native_root = Path(cp["native_root"])
    files = walk_files(native_root)
    pdata = inspect_ios(native_root, files)
    if not pdata.get("detected"):
        pdata = {
            "detected": False,
            "languages": {"swift": 0, "objc": 0},
            "entrypoint_language": "unknown",
            "entry_files": [],
            "bridging_headers": [],
            "podfiles": [],
            "pod_sources": [],
            "has_private_spec_repo": False,
            "pod_deps": [],
            "all_pod_names": [],
            "spm_deps": [],
            "deployment_targets": [],
            "has_objc_flag": True,
            "has_scene_manifest": False,
            "has_att_desc": True,
            "skad_count": 0,
            "has_init_call": False,
            "uses_ampstest_debug": False,
            "warnings": ["当前目录未检测到现有 iOS 工程文件，已按全新空白模板生成配置。"],
        }
    pdata["cross_platform"] = cp

    existing_channels = detect_existing_channels(pdata, reg)
    already_integrated = bool(pdata.get("pod_deps") or pdata.get("spm_deps"))
    extra_coords = parse_extra_coords(args.extra_coords)
    ad_formats = normalize_formats(args.ad_formats)
    requested_channels = resolve_channels(reg, args.channels, strict=True) if args.channels else []

    mode = args.mode
    if mode == "auto":
        if not already_integrated:
            mode = "fresh"
        elif any(c not in existing_channels for c in requested_channels) or extra_coords:
            mode = "add"
        else:
            mode = "upgrade"

    extra_advisories: list[str] = []
    if mode == "upgrade":
        if requested_channels:
            extra_advisories.append("纯升级模式：已锁定仅升级宿主工程现有组件，忽略未要求的新增渠道。")
        new_channels: list[str] = []
        target_channels = existing_channels
    elif mode == "add":
        new_channels = [c for c in requested_channels if c not in existing_channels]
        target_channels = existing_channels + new_channels
    else:
        new_channels = requested_channels
        target_channels = requested_channels

    versions: dict[str, Any] | None = None
    version_error: str | None = None
    auth_hdrs = gitee_auth_headers(args.gitee_token, args.gitee_user, args.gitee_pass)
    if not args.offline:
        try:
            versions = fetch_ios_versions(reg, target_channels, args.with_debugger, extra_coords, auth_headers=auth_hdrs)
        except Exception as exc:
            version_error = str(exc)

    advisories, snippets, doc_cmds = build_ios_plan(
        pdata, reg, target_channels, ad_formats, versions, args.with_debugger, extra_coords, args.ios_channel_mode
    )
    all_advisories = list(dict.fromkeys(extra_advisories + advisories))

    result = {
        "root": str(root),
        "native_root": str(native_root),
        "cross_platform": cp,
        "platform": "ios",
        "mode": mode,
        "entrypoint_language": pdata.get("entrypoint_language", "unknown"),
        "languages": pdata.get("languages"),
        "already_integrated": already_integrated,
        "existing_channels": existing_channels,
        "new_channels": new_channels,
        "target_channels": target_channels,
        "extra_coords": extra_coords,
        "ad_formats": ad_formats,
        "versions": versions,
        "version_error": version_error,
        "advisories": all_advisories,
        "snippets": snippets,
        "recommended_doc_commands": doc_cmds,
    }

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    mode_cn = {"upgrade": "纯升级 (仅更新已有组件)", "add": "增量加渠道", "fresh": "全新接入"}[mode]
    langs = pdata["languages"]
    entry_lang = pdata.get("entrypoint_language", "unknown")
    if entry_lang == "swift":
        lang_str = f"Swift (入口认定; 文件 Swift {langs['swift']}/ObjC {langs['objc']})"
    elif entry_lang == "objc":
        lang_str = f"Objective-C (入口认定; 文件 Swift {langs['swift']}/ObjC {langs['objc']})"
    elif entry_lang == "mixed":
        lang_str = f"OC/Swift 混编 (入口认定; 文件 Swift {langs['swift']}/ObjC {langs['objc']})"
    else:
        lang_str = "Swift" if langs["swift"] > 0 and langs["objc"] == 0 else ("Objective-C" if langs["swift"] == 0 else f"OC/Swift 混编 ({langs['objc']}/{langs['swift']})")
    lines = [
        f"# AMPS 智能接入方案 (iOS | {mode_cn})\n",
        f"- **工作目录 / 原生目录**: `{root}`" + (f" → `{native_root}`" if native_root != root else ""),
        f"- **宿主框架 / 工程语言**: `{cp['framework']}` | `{lang_str}`",
        f"- **工程已有渠道**: {', '.join(existing_channels) if existing_channels else '无'}",
        f"- **本次目标渠道**: {', '.join(target_channels) if target_channels else '未指定（仅核心 SDK）'}",
    ]
    if ad_formats:
        lines.append(f"- **目标广告样式**: {', '.join(ad_formats)}")
    if version_error:
        lines.append(f"- **⚠️ 实时版本查询降级**: `{version_error}`（以下片段使用占位符）")

    if all_advisories:
        lines.append("\n## 一、智能避坑提醒与工程告警")
        for idx, adv in enumerate(all_advisories, 1):
            lines.append(f"{idx}. {adv}")

    lines.append("\n## 二、可直接套用的配置片段")
    for title, body in snippets.items():
        lines.append(f"\n### {title}\n```")
        lines.append(body)
        lines.append("```")

    if doc_cmds:
        lines.append("\n## 三、按需拉取完整官方文档命令")
        for cmd in doc_cmds:
            lines.append(f"- `{cmd}`")

    print("\n".join(lines))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="AMPS iOS SDK integration helper.")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_insp = sub.add_parser("inspect", help="Inspect host iOS project.")
    p_insp.add_argument("--root", default=".", help="iOS project root.")
    p_insp.add_argument("--format", default="text", choices=["text", "json"])
    p_insp.set_defaults(func=cmd_inspect)

    p_ver = sub.add_parser("versions", help="Query latest AMPS Gitee/Pod versions.")
    p_ver.add_argument("--channels", help="Comma-separated channel codes/aliases.")
    p_ver.add_argument("--with-debugger", action="store_true")
    p_ver.add_argument("--extra-coords", help="Extra temporary Pod names or Gitee URLs.")
    p_ver.add_argument("--gitee-token", help="Optional Gitee access token (default env AMPS_GITEE_TOKEN).")
    p_ver.add_argument("--gitee-user", help="Optional Gitee shared username (default env AMPS_GITEE_USERNAME).")
    p_ver.add_argument("--gitee-pass", help="Optional Gitee shared password (default env AMPS_GITEE_PASSWORD).")
    p_ver.add_argument("--format", default="markdown", choices=["markdown", "json"])
    p_ver.set_defaults(func=cmd_versions)

    p_plan = sub.add_parser("plan", help="Generate iOS integration/upgrade plan.")
    p_plan.add_argument("--root", default=".", help="iOS project root.")
    p_plan.add_argument("--mode", default="auto", choices=["auto", "upgrade", "add", "fresh"])
    p_plan.add_argument("--channels", help="Comma-separated channel codes/aliases.")
    p_plan.add_argument("--ad-formats", help="Comma-separated ad formats.")
    p_plan.add_argument("--extra-coords", help="Extra temporary Pod names or Gitee URLs.")
    p_plan.add_argument("--with-debugger", action="store_true")
    p_plan.add_argument("--ios-channel-mode", default="auto", choices=["auto", "pod", "gitee", "manual", "spm", "git"])
    p_plan.add_argument("--gitee-token", help="Optional Gitee access token (default env AMPS_GITEE_TOKEN).")
    p_plan.add_argument("--gitee-user", help="Optional Gitee shared username (default env AMPS_GITEE_USERNAME).")
    p_plan.add_argument("--gitee-pass", help="Optional Gitee shared password (default env AMPS_GITEE_PASSWORD).")
    p_plan.add_argument("--offline", action="store_true")
    p_plan.add_argument("--format", default="markdown", choices=["markdown", "json"])
    p_plan.set_defaults(func=cmd_plan)

    p_doc = sub.add_parser("doc", help="Fetch h-doc iOS page.")
    p_doc.add_argument("target", help="Topic key (init/splash/...), or h-doc slug.")
    p_doc.add_argument("--raw", action="store_true")
    p_doc.set_defaults(func=cmd_doc)

    p_vr = sub.add_parser("verify-registry", help="Verify AMPSAdSDKConfiguration.h constants against registry.json.")
    p_vr.add_argument("--gitee-token", help="Optional Gitee access token (default env AMPS_GITEE_TOKEN).")
    p_vr.add_argument("--gitee-user", help="Optional Gitee shared username (default env AMPS_GITEE_USERNAME).")
    p_vr.add_argument("--gitee-pass", help="Optional Gitee shared password (default env AMPS_GITEE_PASSWORD).")
    p_vr.add_argument("--format", default="text", choices=["text", "json"])
    p_vr.set_defaults(func=cmd_verify_registry)

    return p


def main() -> None:
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
