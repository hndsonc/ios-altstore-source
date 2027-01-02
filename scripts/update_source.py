#!/usr/bin/env python3
"""Regenerate the AltStore/SideStore source (apps.json) from upstream releases.

For each app below, fetch the latest GitHub release, download its IPA,
read bundle id / version / minimum iOS / privacy strings / entitlements
from inside the IPA, and rewrite apps.json + README.md deterministically.
If an app fails (e.g. upstream has no IPA asset), its previous entry is
kept; if there is none, the app is skipped with a warning.
"""
import hashlib
import io
import json
import os
import plistlib
import re
import struct
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_URL = "https://raw.githubusercontent.com/hndsonc/ios-altstore-source/main/apps.json"
TOKEN = os.environ.get("GITHUB_TOKEN", "")

# Reloc: upstream (Reukix/Reloc) publishes no IPA, so the entry points at
# the hndsonc/Reloc fork, whose Actions sync upstream weekly and build an
# unsigned IPA release whenever the source changes.
APPS = [
    {
        "slug": "facet", "repo": "huami1314/Facet", "name": "Facet",
        "developer": "huami1314", "subtitle": "iOS 系统自定义工具",
        "description": "iOS 系统自定义工具：Wallet 卡面、自定义 App 图标与角标、状态栏覆盖、相机开关、系统 tweaks、通话录音提示音、控制中心小部件。部分功能需要较高系统版本（控制中心小部件需 iOS 18+）。",
        "tint": "7c5cff", "category": "utilities",
        "icon": "https://raw.githubusercontent.com/huami1314/Facet/main/Sources/Assets.xcassets/AppIcon.appiconset/AppIcon.png",
        "screenshots": [
            "https://raw.githubusercontent.com/huami1314/Facet/main/docs/facet-tools.png",
            "https://raw.githubusercontent.com/huami1314/Facet/main/docs/app-card-list.png",
            "https://raw.githubusercontent.com/huami1314/Facet/main/docs/statusbar-page.png",
            "https://raw.githubusercontent.com/huami1314/Facet/main/docs/facet-about.png",
        ],
        "asset_pattern": r"^Facet_.*\.ipa$", "asset_template": "Facet_{v}.ipa",
    },
    {
        "slug": "gestaltx", "repo": "huami1314/GestaltX", "name": "GestaltX",
        "developer": "huami1314", "subtitle": "MobileGestalt 编辑器",
        "description": "MobileGestalt 编辑器：改地区码尝试启用 Apple Intelligence、灵动岛/AOD 等设备能力预设、字段编辑、备份恢复。注意：本机 MobileGestalt 功能仅支持 iOS/iPadOS 27.0–27.3 beta 1，签名时需保留 App Group 与分享扩展。",
        "tint": "0a84ff", "category": "utilities",
        "icon": "https://raw.githubusercontent.com/huami1314/GestaltX/main/GestaltX/Assets.xcassets/AppIcon.appiconset/AppIcon.png",
        "screenshots": [],
        "asset_pattern": r"^GestaltX_.*\.ipa$", "asset_template": "GestaltX_{v}.ipa",
    },
    {
        "slug": "wclab", "repo": "huami1314/WCLab", "name": "WCLab",
        "developer": "huami1314", "subtitle": "微信实验室开关工具",
        "description": "在 iPhone 上开关微信灰度实验（如液态玻璃），不注入、不重签微信、不越狱，只改微信本地实验缓存。",
        "tint": "07c160", "category": "utilities",
        "icon": "https://raw.githubusercontent.com/huami1314/WCLab/main/Sources/Assets.xcassets/AppIcon.appiconset/AppIcon.png",
        "screenshots": [],
        "asset_pattern": r"^WCLab_.*\.ipa$", "asset_template": "WCLab_{v}.ipa",
    },
    {
        "slug": "battlab", "repo": "huami1314/BattLab", "name": "BattLab",
        "developer": "huami1314", "subtitle": "电池底层遥测体检",
        "description": "手机端电池底层遥测体检：只读分析系统 Analytics 日志，显示真实容量保持率、循环次数、内阻、电芯真伪等。",
        "tint": "30d158", "category": "utilities",
        "icon": "https://raw.githubusercontent.com/huami1314/BattLab/main/Sources/Assets.xcassets/AppIcon.appiconset/icon-1024.png",
        "screenshots": [],
        "asset_pattern": r"^BattLab_.*\.ipa$", "asset_template": "BattLab_{v}.ipa",
    },
    {
        "slug": "orca", "repo": "huami1314/orca-ios", "name": "Orca",
        "developer": "huami1314", "subtitle": "Orca AI Agent 远程客户端",
        "description": "远程查看与操作 Orca 的 AI agent 聊天、终端与工作区，支持实时活动、画中画与推送通知。需要 iOS 26+。",
        "tint": "64d2ff", "category": "productivity",
        "icon": "https://raw.githubusercontent.com/huami1314/orca-ios/main/docs/images/icon.png",
        "screenshots": ["https://raw.githubusercontent.com/huami1314/orca-ios/main/docs/images/preview.png"],
        "asset_pattern": r"^Orca-iOS-.*\.ipa$", "asset_template": "Orca-iOS-v{v}-unsigned.ipa",
    },
    {
        "slug": "eros-fe", "repo": "erosTeam/eros_fe", "name": "Eros-FE",
        "developer": "erosTeam", "subtitle": "非官方 E-Hentai 客户端",
        "description": "Flutter 编写的非官方 E-Hentai 客户端，可浏览、搜索、阅读和下载画廊。",
        "tint": "e88ca0", "category": "entertainment",
        "icon": "https://raw.githubusercontent.com/erosTeam/eros_fe/master/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024@1x.png",
        "screenshots": [
            "https://raw.githubusercontent.com/erosTeam/eros_fe/master/screenshot/home.png",
            "https://raw.githubusercontent.com/erosTeam/eros_fe/master/screenshot/gallery1.png",
            "https://raw.githubusercontent.com/erosTeam/eros_fe/master/screenshot/search1.png",
            "https://raw.githubusercontent.com/erosTeam/eros_fe/master/screenshot/read1.png",
        ],
        "asset_pattern": r"^Eros-FE_.*\.ipa$", "asset_template": "Eros-FE_{v}.ipa",
    },
    {
        "slug": "bilisail", "repo": "CKopoer/BiliSail", "name": "BiliSail · 哔帆",
        "developer": "CKopoer", "subtitle": "第三方哔哩哔哩客户端",
        "description": "专注观看体验的跨平台哔哩哔哩第三方客户端，支持弹幕、离线下载和多标签浏览。",
        "tint": "00aeec", "category": "entertainment",
        "icon": "https://raw.githubusercontent.com/CKopoer/BiliSail/master/assets/branding/app_icon.png",
        "screenshots": [],
        "asset_pattern": r"^BiliSail-.*\.ipa$", "asset_template": "BiliSail-{v}-ios-arm64-unsigned.ipa",
    },
    {
        "slug": "bilifast", "repo": "KaiC5504/BiliFast", "name": "BiliFast",
        "developer": "KaiC5504", "subtitle": "主打播放更快的 B 站客户端",
        "description": "界面仿官方、内置 BTR 多 CDN 并行下载引擎的第三方 B 站 iOS 客户端，主打播放更快。需要 iOS 26+。",
        "tint": "fb7299", "category": "entertainment",
        "icon": "https://raw.githubusercontent.com/KaiC5504/BiliFast/main/ios/Runner/Assets.xcassets/AppIcon.appiconset/icon-1024.png",
        "screenshots": [
            "https://raw.githubusercontent.com/KaiC5504/BiliFast/main/docs/screenshots/home.png",
            "https://raw.githubusercontent.com/KaiC5504/BiliFast/main/docs/screenshots/video.png",
        ],
        "asset_pattern": r"^BiliFast-.*\.ipa$", "asset_template": "BiliFast-{v}.ipa",
    },
    {
        "slug": "cilicili", "repo": "Rone89/cilicili", "name": "cilicili",
        "developer": "Rone89", "subtitle": "原生 SwiftUI B 站客户端",
        "description": "原生 SwiftUI 第三方 B 站 iOS/iPadOS 客户端，支持浏览、动态、HLS 播放、弹幕、直播与 Liquid Glass 界面。需要 iOS 26.1+。",
        "tint": "00a1d6", "category": "entertainment",
        "icon": "https://raw.githubusercontent.com/Rone89/cilicili/main/bili/Assets.xcassets/AppIcon.appiconset/cilicili-classic.png",
        "screenshots": [
            "https://raw.githubusercontent.com/Rone89/cilicili/main/assets/screenshots/home.png",
            "https://raw.githubusercontent.com/Rone89/cilicili/main/assets/screenshots/dynamic.png",
            "https://raw.githubusercontent.com/Rone89/cilicili/main/assets/screenshots/search.png",
            "https://raw.githubusercontent.com/Rone89/cilicili/main/assets/screenshots/mine.png",
        ],
        "asset_pattern": r"\.ipa$", "asset_template": "bili-release-unsigned.ipa",
    },
    {
        "slug": "lilite", "repo": "liuliuya2333/LiLite", "name": "轻哩 LiLite",
        "developer": "liuliuya2333", "subtitle": "第三方 B 站客户端",
        "description": "面向 iPhone/iPad 的第三方 B 站客户端，SwiftUI 原生界面，mpv/AVPlayer 双播放内核，支持弹幕、直播、离线缓存与主题商店。",
        "tint": "ff7aa2", "category": "entertainment",
        "icon": "https://raw.githubusercontent.com/liuliuya2333/LiLite/main/Resources/Brand/icon.png",
        "screenshots": [],
        "asset_pattern": r"^LiLite-.*\.ipa$", "asset_template": "LiLite-{v}-unsigned.ipa",
    },
    {
        "slug": "reloc", "repo": "hndsonc/Reloc", "name": "Reloc",
        "developer": "Reukix", "subtitle": "本机虚拟外设定位模拟",
        "description": "iPhone/iPad 本机虚拟外设定位模拟工具：创建虚拟外设注入模拟坐标，支持定格定位、轨迹模拟、虚拟摇杆与快捷指令，无需电脑、配对文件或实体外设。项目已停更；此 IPA 由 fork 仓库 Actions 从上游源码构建并注入 MFi 凭据。",
        "tint": "34c759", "category": "navigation",
        "icon": "https://raw.githubusercontent.com/Reukix/Reloc/main/docs/icon.png",
        "screenshots": [],
        "asset_pattern": r"^Reloc.*\.ipa$", "asset_template": "Reloc.ipa",
    },
    {
        "slug": "ireloc", "repo": "copymuse/iReloc", "name": "iReloc",
        "developer": "copymuse", "subtitle": "虚拟外设 GPS 定位模拟",
        "description": "iOS 外设级定位模拟工具（虚拟外设 GPS）：通过虚拟外设向系统注入模拟坐标，支持轨迹模拟与防回弹等功能。IPA 直接链接上游 Release。",
        "tint": "30b0c7", "category": "navigation",
        "icon": "https://raw.githubusercontent.com/copymuse/iReloc/main/docs/icon.png",
        "screenshots": ["https://raw.githubusercontent.com/copymuse/iReloc/main/docs/home.jpg"],
        "asset_pattern": r"^iReloc-.*\.ipa$", "asset_template": "iReloc-v{v}.ipa",
    },
    {
        # Merged from the former hndsonc/ytkace-altstore source. Two IPA
        # variants per release: current YouTube (iOS 17+) and an iOS 16
        # build; AltStore picks by minOSVersion.
        "slug": "ytkace", "repo": "itzzace/ytkace", "name": "YouTube (YTKACE)",
        "developer": "itzzace", "subtitle": "YTKACE 增强版 YouTube",
        "description": "YTKACE 增强版 YouTube：去广告、下载、后台播放、SponsorBlock、Liquid Glass 界面等。包含两个版本：新版 YouTube（iOS 17+）与 iOS 16 专用版，AltStore 会按系统版本自动选择。",
        "tint": "bf0013", "category": "entertainment",
        # The IPA's primary icon file is a transparent glyph (red play
        # button, no background); the official App Store artwork below
        # renders better in the source list, so prefer it over extraction.
        "prefer_configured_icon": True,
        "icon": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/01/77/e7/0177e7c3-4911-c8e3-3a9f-c3b4c25ccad0/logo_youtube_2024_q4_color-0-0-1x_U007emarketing-0-0-0-7-0-0-0-85-220.png/512x512bb.jpg",
        "screenshots": [
            "https://raw.githubusercontent.com/itzzace/ytkace/main/screenshots/framed/settings.png",
            "https://raw.githubusercontent.com/itzzace/ytkace/main/screenshots/framed/video-download-menu.png",
            "https://raw.githubusercontent.com/itzzace/ytkace/main/screenshots/framed/audio-player.png",
            "https://raw.githubusercontent.com/itzzace/ytkace/main/screenshots/framed/glass-menu.png",
        ],
        "assets": [
            {"pattern": r"^YTKACE_.*_YouTube_(?!iOS16_)[\d.]+\.ipa$"},
            {"pattern": r"^YTKACE_.*_YouTube_iOS16_[\d.]+\.ipa$"},
        ],
    },
    {
        # Upstream ships sideload / unsigned / trollstore variants; the
        # sideload IPA carries Network Extension entitlements for
        # AltStore/SideStore signing.
        "slug": "mitmcat", "repo": "missuo/MitmCat", "name": "MitmCat",
        "developer": "missuo", "subtitle": "免 CA 证书的 HTTPS 抓包工具",
        "description": "iOS 本机 HTTP/HTTPS MITM 抓包工具：通过 Network Extension 本地隧道内嵌 Go 代理拦截流量，利用 CVE-2026-114015 无需安装或信任 CA 证书即可解密 HTTPS（仅限未修复该漏洞的系统版本）。需要 iOS 16+。",
        "tint": "ff9f0a", "category": "utilities",
        "icon": "https://raw.githubusercontent.com/missuo/MitmCat/main/MitmCat/Assets.xcassets/AppIcon.appiconset/AppIcon.png",
        "screenshots": [
            "https://raw.githubusercontent.com/missuo/MitmCat/main/docs/screenshots/main.png",
            "https://raw.githubusercontent.com/missuo/MitmCat/main/docs/screenshots/detail.png",
            "https://raw.githubusercontent.com/missuo/MitmCat/main/docs/screenshots/history.png",
        ],
        "asset_pattern": r"^MitmCat-sideload\.ipa$", "asset_template": "MitmCat-sideload.ipa",
    },
    {
        # Standard unsigned IPA (not the -lite variant), built from the
        # hndsonc/ipadn fork: upstream public repo is archived at v2.3.5
        # (newer author builds are sponsor-only and not redistributed);
        # the fork wires TestFlightKit + AppleAuth back in and fixes the
        # GrandSlam -29004 sign-in refusal with fresh-identity retries.
        "slug": "ipadn", "repo": "hndsonc/ipadn", "name": "iPadn",
        "developer": "mengangs", "subtitle": "下载已购与历史版本应用",
        "description": "在 iPhone 和 iPad 上搜索、下载、安装你拥有的 App，支持 iPhone、iPad、Apple TV 与 Mac 应用，包括历史版本与已下架应用。需要登录 Apple ID。本源为 hndsonc/ipadn fork 构建（基于最后一个公开版本 v2.3.5），修复了 TestFlight 登录 GrandSlam -29004 被拒的问题；作者后续版本通过爱发电/Telegram 渠道获取。需要 iOS 16+。",
        "tint": "3a6ea5", "category": "utilities",
        "icon": "https://raw.githubusercontent.com/mengangs/ipadn/main/docs/images/icon.png",
        "screenshots": [
            "https://raw.githubusercontent.com/mengangs/ipadn/main/docs/images/zh/01-search.jpg",
            "https://raw.githubusercontent.com/mengangs/ipadn/main/docs/images/zh/02-detail.jpg",
            "https://raw.githubusercontent.com/mengangs/ipadn/main/docs/images/zh/03-versions.jpg",
            "https://raw.githubusercontent.com/mengangs/ipadn/main/docs/images/zh/05-downloads.jpg",
        ],
        "asset_pattern": r"^iPadn-[\d.]+-unsigned\.ipa$", "asset_template": "iPadn-{v}-unsigned.ipa",
    },
    {
        # Upstream publishes the unsigned IPA wrapped in a .zip, which
        # AltStore cannot install directly. The sync unwraps it and
        # re-hosts the untouched IPA as a release asset in this repo.
        # Built-in loopback needs Network Extension + VPN entitlements
        # at signing time; without them an external loopback is needed.
        "slug": "3ufpsync", "repo": "soci-art/3uFPSync-iOS", "name": "3uFPSync-iOS",
        "developer": "soci-art", "subtitle": "安装 3u 加密 IPA 与设备授权同步",
        "description": "无线配对、内置回环隧道与 3u FairPlay 授权同步，可在本机安装 3uTools 下载的加密 IPA，并一键安装 LocalDevVPN。内置回环需要签名带 Network Extension 与 VPN 权限（免费 Apple ID 一般批不下来），没有时可改用外部回环。需要 iOS 17+。",
        "tint": "30d158", "category": "utilities",
        "icon": "https://raw.githubusercontent.com/soci-art/3uFPSync-iOS/main/docs/icon.png",
        "screenshots": [],
        "asset_pattern": r"^FPSync-[\d.]+-unsigned\.zip$", "asset_template": "FPSync-{v}-unsigned.zip",
        "unwrap_zip": True, "host_tag_prefix": "3ufpsync-v",
    },
    {
        # Release tag tracks the macOS version; the iOS asset carries its
        # own version (tag v1.2.8 -> IPA-Decrypt-iOS-1.1.6-unsigned.ipa),
        # so the pattern match is authoritative and the template is only
        # a rate-limit fallback guess.
        "slug": "ipadecrypt", "repo": "Re13orn/IPA-Decrypt", "name": "IPA Decrypt",
        "developer": "Re13orn", "subtitle": "下载并解密 App Store 与 TestFlight IPA",
        "description": "在 iPhone 上下载并解密 App Store 与 TestFlight 的 IPA，支持历史版本与 FairPlay 凭据复用。需要登录 Apple ID。需要 iOS 16+。",
        "tint": "bf5af2", "category": "utilities",
        "icon": "https://raw.githubusercontent.com/Re13orn/IPA-Decrypt/main/apps/ios/App/Assets.xcassets/AppIcon.appiconset/Icon.png",
        "screenshots": [],
        "asset_pattern": r"^IPA-Decrypt-iOS-[\d.]+-unsigned\.ipa$",
        "asset_template": "IPA-Decrypt-iOS-{v}-unsigned.ipa",
    },
    {
        # Multi-platform release; only the iOS no_sign IPA is listed.
        "slug": "kazumi", "repo": "Predidit/Kazumi", "name": "Kazumi",
        "developer": "Predidit", "subtitle": "基于自定义规则的番剧播放器",
        "description": "基于自定义规则的番剧采集与播放 App，支持流媒体在线观看、弹幕与实时超分辨率。未签名 IPA，侧载签名安装。需要 iOS 15+。",
        "tint": "ff8fab", "category": "entertainment",
        "icon": "https://raw.githubusercontent.com/Predidit/Kazumi/main/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024@1x.png",
        "screenshots": [],
        "asset_pattern": r"^Kazumi_ios_[\d.]+_no_sign\.ipa$",
        "asset_template": "Kazumi_ios_{v}_no_sign.ipa",
    },
]


def http(url, method="GET", headers=None, data=None):
    h = {"User-Agent": "ios-altstore-source-updater", "Accept": "application/vnd.github+json"}
    if TOKEN and ("api.github.com" in url or "uploads.github.com" in url):
        h["Authorization"] = f"Bearer {TOKEN}"
    if headers:
        h.update(headers)
    return urllib.request.urlopen(
        urllib.request.Request(url, method=method, headers=h, data=data), timeout=120)


def latest_release(cfg):
    """Return dict(tag, name, body, published_at, html_url, asset{name,url,size,updated_at})."""
    repo = cfg["repo"]
    try:
        with http(f"https://api.github.com/repos/{repo}/releases/latest") as r:
            rel = json.load(r)
        exts = (".ipa", ".zip") if cfg.get("unwrap_zip") else (".ipa",)
        ipas = [a for a in rel.get("assets", []) if a["name"].lower().endswith(exts)]
        specs = cfg.get("assets") or [{"pattern": cfg["asset_pattern"]}]
        chosen_list = []
        for spec in specs:
            pat = re.compile(spec["pattern"])
            chosen = next((a for a in ipas if pat.search(a["name"])), None)
            if chosen is None and len(specs) == 1 and ipas:
                chosen = max(ipas, key=lambda a: a["size"])
            if chosen is None:
                raise RuntimeError(f"{repo} latest release {rel.get('tag_name')} has no IPA asset matching {spec['pattern']}")
            chosen_list.append({"name": chosen["name"], "url": chosen["browser_download_url"],
                                "size": chosen["size"], "updated_at": chosen["updated_at"]})
        return {
            "tag": rel["tag_name"], "body": rel.get("body") or "",
            "published_at": rel.get("published_at") or chosen_list[0]["updated_at"],
            "html_url": rel["html_url"],
            "assets": chosen_list,
        }
    except urllib.error.HTTPError as e:
        if e.code not in (403, 429):
            raise
        print(f"::warning::{repo}: GitHub API {e.code}, falling back to redirect+template", file=sys.stderr)
    # Fallback without API: resolve /releases/latest redirect for the tag,
    # build the asset URL from the known naming template, HEAD for size/date.
    req = urllib.request.Request(f"https://github.com/{repo}/releases/latest",
                                 headers={"User-Agent": "ios-altstore-source-updater"})
    opener = urllib.request.build_opener(NoRedirect())
    try:
        opener.open(req, timeout=30)
        raise RuntimeError(f"{repo}: unexpected non-redirect from releases/latest")
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location", "")
    m = re.search(r"/releases/tag/(.+)$", loc)
    if not m:
        raise RuntimeError(f"{repo}: cannot resolve latest tag from {loc!r}")
    tag = urllib.request.unquote(m.group(1))
    version = tag[1:] if tag.startswith("v") else tag
    if "assets" in cfg:
        raise RuntimeError(f"{repo}: multi-asset app needs the GitHub API (rate limited)")
    asset_name = cfg["asset_template"].format(v=version)
    url = f"https://github.com/{repo}/releases/download/{tag}/{asset_name}"
    with http(url, method="HEAD") as r:
        size = int(r.headers["Content-Length"])
        updated = parsedate_to_datetime(r.headers["Last-Modified"]).astimezone(timezone.utc)
    return {
        "tag": tag, "body": "",
        "published_at": updated.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "html_url": f"https://github.com/{repo}/releases/tag/{tag}",
        "assets": [{"name": asset_name, "url": url, "size": size,
                    "updated_at": updated.strftime("%Y-%m-%dT%H:%M:%SZ")}],
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def parse_ipa(data):
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    app_dirs = sorted({n.split("/")[1] for n in names
                       if n.startswith("Payload/") and n.count("/") >= 2 and n.split("/")[1].endswith(".app")})
    if not app_dirs:
        raise RuntimeError("no Payload/*.app in IPA")
    app = app_dirs[0]
    info = plistlib.loads(zf.read(f"Payload/{app}/Info.plist"))
    privacy = {k: v for k, v in sorted(info.items())
               if k.startswith("NS") and k.endswith("UsageDescription") and isinstance(v, str)}
    entitlements = extract_entitlements(zf, app, info)
    return zf, app, info, privacy, entitlements


def extract_entitlements(zf, app, info):
    exe_name = info.get("CFBundleExecutable")
    if not exe_name:
        return []
    try:
        exe = zf.read(f"Payload/{app}/{exe_name}")
    except KeyError:
        return []
    keys = set()
    for m in re.finditer(rb"<\?xml.*?</plist>", exe, re.S):
        try:
            pl = plistlib.loads(m.group(0))
        except Exception:
            continue
        if isinstance(pl, dict) and any(k in pl for k in
                ("application-identifier", "keychain-access-groups", "com.apple.security.application-groups")):
            keys.update(pl.keys())
    return sorted(keys)


def _png_size(data):
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return 0, 0
    # Find IHDR (iOS-optimized CgBI PNGs have a CgBI chunk before it).
    pos = 8
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        if data[pos + 4:pos + 8] == b"IHDR":
            return struct.unpack(">II", data[pos + 8:pos + 16])
        pos += 12 + length
    return 0, 0


def _icon_stem(base):
    """'AppIcon60x60@3x.png' / 'icon1@2x~ipad.png' -> 'appicon60x60' / 'icon1'."""
    stem = base.lower()
    if stem.endswith(".png"):
        stem = stem[:-4]
    stem = re.sub(r"(@\dx)?(~ipad|~iphone)?$", "", stem)
    return stem


def extract_icon(zf, app, slug, info):
    """Save the primary AppIcon PNG from the .app into icons/<slug>.png.

    The primary icon is identified from Info.plist (CFBundlePrimaryIcon);
    alternate icons (CFBundleAlternateIcons) must never be picked — e.g.
    YouTube ships loose alternate icons (icon1…icon7) larger than its
    primary logo file, and picking the largest *icon*.png grabbed a
    retro-TV alternate instead of the YouTube logo.
    """
    primary, alternate = set(), set()
    for key in ("CFBundleIcons", "CFBundleIcons~ipad"):
        icons = info.get(key) or {}
        prim = icons.get("CFBundlePrimaryIcon") or {}
        for name in prim.get("CFBundleIconFiles") or []:
            primary.add(name.lower())
        if prim.get("CFBundleIconName"):
            primary.add(str(prim["CFBundleIconName"]).lower())
        for alt in (icons.get("CFBundleAlternateIcons") or {}).values():
            for name in (alt or {}).get("CFBundleIconFiles") or []:
                alternate.add(name.lower())
    for name in info.get("CFBundleIconFiles") or []:
        primary.add(name.lower())
    if info.get("CFBundleIconName"):
        primary.add(str(info["CFBundleIconName"]).lower())

    best_primary = best_other = None
    best_primary_area = best_other_area = 0
    for n in zf.namelist():
        if not (n.startswith(f"Payload/{app}/") and n.lower().endswith(".png")):
            continue
        if n.count("/") > 2:
            continue
        base = n.rsplit("/", 1)[-1]
        stem = _icon_stem(base)
        is_primary = stem in primary or (
            stem not in alternate and any(stem.startswith(p) for p in primary))
        if not is_primary and ("icon" not in base.lower() or stem in alternate):
            continue
        data = zf.read(n)
        w, h = _png_size(data)
        if w != h or w == 0:
            continue
        if is_primary and w * h > best_primary_area:
            best_primary, best_primary_area = data, w * h
        elif not is_primary and w * h > best_other_area:
            best_other, best_other_area = data, w * h
    best = best_primary or best_other
    if best is None:
        return None
    out = ROOT / "icons" / f"{slug}.png"
    out.parent.mkdir(exist_ok=True)
    if not out.exists() or out.read_bytes() != best:
        out.write_bytes(best)
    return f"https://raw.githubusercontent.com/hndsonc/ios-altstore-source/main/icons/{slug}.png"


def ensure_hosted_release(cfg, version, ipa_name, data):
    """Re-host an unwrapped IPA as a release asset in this repo.

    For upstreams that only publish a .zip wrapping the IPA, which
    AltStore cannot install. The IPA bytes are uploaded untouched.
    Returns the public download URL. Without a token (local run) the
    URL is returned as-is; the Actions run creates/uploads it.
    """
    tag = f"{cfg['host_tag_prefix']}{version}"
    url = (f"https://github.com/hndsonc/ios-altstore-source/releases/download/"
           f"{tag}/{ipa_name}")
    if not TOKEN:
        return url
    api = "https://api.github.com/repos/hndsonc/ios-altstore-source"
    try:
        with http(f"{api}/releases/tags/{tag}") as r:
            rel = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        body = json.dumps({
            "tag_name": tag,
            "name": f"{cfg['name']} {version} (re-hosted IPA)",
            "body": (f"Untouched IPA unwrapped from the upstream "
                     f"{cfg['repo']} release zip, re-hosted so AltStore/"
                     f"SideStore can install it directly."),
        }).encode()
        with http(f"{api}/releases", method="POST", data=body,
                  headers={"Content-Type": "application/json"}) as r:
            rel = json.load(r)
    if any(a["name"] == ipa_name for a in rel.get("assets", [])):
        return url
    upload = rel["upload_url"].split("{")[0] + f"?name={ipa_name}"
    with http(upload, method="POST", data=data,
              headers={"Content-Type": "application/octet-stream"}) as r:
        json.load(r)
    print(f"{cfg['name']}: hosted {ipa_name} at {url}")
    return url


def build_entry(cfg):
    rel = latest_release(cfg)
    notes = rel["body"].strip()
    if len(notes) > 1500:
        notes = notes[:1500].rstrip() + "…"
    versions = []
    bundle = privacy = entitlements = icon = None
    for asset in rel["assets"]:
        with http(asset["url"]) as r:
            data = r.read()
        if len(data) != asset["size"]:
            raise RuntimeError(f"{cfg['repo']}: size mismatch {len(data)} != {asset['size']}")
        ipa_name = asset["name"]
        if cfg.get("unwrap_zip"):
            zf_in = zipfile.ZipFile(io.BytesIO(data))
            inner = [n for n in zf_in.namelist() if n.lower().endswith(".ipa")]
            if len(inner) != 1:
                raise RuntimeError(f"{cfg['repo']}: expected 1 IPA in zip, got {inner}")
            ipa_name = inner[0].rsplit("/", 1)[-1]
            data = zf_in.read(inner[0])
        sha = hashlib.sha256(data).hexdigest()
        zf, app, info, priv, ent = parse_ipa(data)
        version = str(info.get("CFBundleShortVersionString") or rel["tag"].lstrip("v"))
        download_url = asset["url"]
        if cfg.get("host_tag_prefix"):
            download_url = ensure_hosted_release(cfg, version, ipa_name, data)
        build = str(info.get("CFBundleVersion") or version)
        min_os = str(info.get("MinimumOSVersion") or "16.0")
        if bundle is None:
            bundle = info.get("CFBundleIdentifier")
            privacy, entitlements = priv, ent
            # Prefer the real primary icon extracted from the IPA
            # (committed to icons/); fall back to the configured upstream
            # icon URL. Apps flagged prefer_configured_icon skip
            # extraction (e.g. transparent-glyph primary icons).
            if cfg.get("prefer_configured_icon"):
                icon = cfg["icon"]
            else:
                icon = extract_icon(zf, app, cfg["slug"], info) or cfg["icon"]
        if not bundle:
            raise RuntimeError(f"{cfg['repo']}: no bundle id in IPA")
        versions.append({
            "version": version,
            "buildVersion": build,
            "date": asset["updated_at"],
            "localizedDescription": notes or f"{cfg['name']} {version}（上游 {rel['tag']}）。",
            "downloadURL": download_url,
            "size": len(data),
            "sha256": sha,
            "minOSVersion": min_os,
        })
        print(f"{cfg['name']}: {version} (build {build}, iOS {min_os}+, {len(data)} bytes)")
    first = versions[0]
    version, date = first["version"], first["date"]
    notes = first["localizedDescription"]
    asset = rel["assets"][0]
    entry = {
        "name": cfg["name"],
        "bundleIdentifier": bundle,
        "developerName": cfg["developer"],
        "subtitle": cfg["subtitle"],
        "localizedDescription": cfg["description"] + f"\n\n上游仓库：https://github.com/{cfg['repo']}",
        "iconURL": icon,
        "tintColor": cfg["tint"],
        "category": cfg["category"],
        "screenshots": cfg["screenshots"],
        "versions": versions,
        "appPermissions": {"entitlements": entitlements, "privacy": privacy},
        # Legacy fields for older AltStore versions.
        "version": version,
        "versionDate": date,
        "versionDescription": notes,
        "downloadURL": first["downloadURL"],
        "size": first["size"],
    }
    news = {
        "title": f"{cfg['name']} {version}",
        "identifier": f"{cfg['slug']}-{version}",
        "caption": cfg["subtitle"],
        "date": date,
        "tintColor": cfg["tint"],
        "appID": bundle,
        "url": rel["html_url"],
        "notify": False,
    }
    return entry, news


def main():
    apps_path = ROOT / "apps.json"
    previous = {}
    if apps_path.exists():
        try:
            old = json.loads(apps_path.read_text())
            previous = {a["bundleIdentifier"]: a for a in old.get("apps", [])}
        except Exception:
            previous = {}
    entries, news, rows = [], [], []
    for cfg in APPS:
        try:
            entry, item = build_entry(cfg)
        except Exception as e:
            print(f"::warning::{cfg['name']} ({cfg['repo']}): {e}", file=sys.stderr)
            # Keep the previous entry if we can identify it by name.
            kept = next((a for a in previous.values() if a.get("name") == cfg["name"]), None)
            if kept is None:
                rows.append((cfg, None))
                continue
            entry, item = kept, None
            print(f"{cfg['name']}: kept previous entry", file=sys.stderr)
        entries.append(entry)
        if item:
            news.append(item)
        rows.append((cfg, entry))
    news.sort(key=lambda n: n["date"], reverse=True)
    source = {
        "name": "HandSonic Source",
        "identifier": "io.github.sheyliu.ios-altstore-source",
        "subtitle": "常用开源 iOS 软件合集，每周自动同步上游更新",
        "description": "收录 Facet、GestaltX、WCLab、BattLab、Orca、Eros-FE、BiliSail、BiliFast、cilicili、轻哩 LiLite 等开源 iOS 软件。IPA 均直接链接各上游 GitHub Release，未作修改；每周一自动同步最新版。",
        "iconURL": "https://raw.githubusercontent.com/hndsonc/ios-altstore-source/main/icons/source.png",
        "tintColor": "0a84ff",
        "website": "https://github.com/hndsonc/ios-altstore-source",
        "sourceURL": SOURCE_URL,
        "apps": entries,
        "news": news[:10],
    }
    apps_path.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n")
    write_readme(rows)
    print(f"Wrote apps.json with {len(entries)} apps")


def write_readme(rows):
    # GitHub strips custom-scheme hrefs (altstore://, sidestore://,
    # livecontainer://) from rendered READMEs, so route through an https
    # protocol redirector, same approach as NeoFreeBird/app.
    redirector = "https://intradeus.github.io/http-protocol-redirector?r="
    encoded = urllib.request.quote(SOURCE_URL, safe="")
    buttons = (
        '<div align="center">\n'
        f'  <a href="{redirector}altstore://source?url={SOURCE_URL}">'
        '<img src="badges/add_to_altstore.png" alt="Add to AltStore" height="40"></a>\n'
        '  &nbsp;\n'
        f'  <a href="{redirector}sidestore://source?url={SOURCE_URL}">'
        '<img src="badges/add_to_sidestore.png" alt="Add to SideStore" height="40"></a>\n'
        '  &nbsp;\n'
        f'  <a href="{redirector}livecontainer://source?url={encoded}">'
        '<img src="badges/add_to_livecontainer.png" alt="Add to LiveContainer" height="40"></a>\n'
        '</div>'
    )
    lines = [
        "# HandSonic Source",
        "",
        buttons,
        "",
        "或把下面链接手动添加到 AltStore / SideStore / LiveContainer 的「源」里：",
        "",
        "```text",
        SOURCE_URL,
        "```",
        "",
        "IPA 均直接链接各上游 GitHub Release，未作修改。GitHub Actions 每周一 10:00（Asia/Singapore）自动同步上游最新版，也可在 Actions 页手动触发。",
        "",
        "| 软件 | 版本 | 最低 iOS | 上游仓库 |",
        "|---|---|---|---|",
    ]
    for cfg, entry in rows:
        if entry:
            v = entry["versions"][0]
            lines.append(f"| {cfg['name']} | {v['version']} | {v['minOSVersion']} | [{cfg['repo']}](https://github.com/{cfg['repo']}) |")
        else:
            lines.append(f"| {cfg['name']} | 上游暂无 IPA，未收录 | - | [{cfg['repo']}](https://github.com/{cfg['repo']}) |")
    lines += ["", "本源为非官方整理，各软件版权归其原作者所有。", ""]
    (ROOT / "README.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
