# lc-altstore-rjy

iOS梦幻软件源 (rjy.tutt.top / rjy.325827.xyz) → LiveContainer 可解析的 AltStore schema。

## LiveContainer 里添加这个源

```
https://gh-proxy.com/https://raw.githubusercontent.com/Bp10086/lc-altstore-rjy/main/apps-livecontainer.json
```

镜像备用前缀（哪个通就用哪个）：`gh-proxy.com` / `ghproxy.net`。

## 数据说明（2026-12-18 实测）

| 项 | 数量 |
|---|---|
| 源内条目总数 (type 各色) | 19,476 |
| 已解锁且带 .ipa 下载链接 | 123 |
| 实测可下载 (`PK\x03\x04` / octet-stream) | **2** |
| 失效（alist `storage not init` JSON 错误） | 72 |
| 失效（`c.iosxrr.com` 404） | 49 |

存活的两条：`WQ Files 0.9.51`、`全能签 7.2.2`。其余 121 条是上游网盘（天翼云盘 via alist）和 `c.iosxrr.com` 自己挂了，不是源格式的问题。

## 为什么原链接在 LiveContainer 无效

1. `rjy.tutt.top/appstore` 返回 `{"appstore":"<4MB 加密 blob>"}`，不是 JSON —— LiveContainer 直接解码失败。
2. 明文侧 `rjy.325827.3.xyz/appstore` 需带浏览器 UA，是全能签 schema（`downloadURL`/`iconURL`/`lock`/`name`/`size`/`tintColor`/`type`/`version`/`versionDate`/`versionDescription`），**没有 `bundleIdentifier` 和 `versions`** —— LiveContainer 要求根带 `name`、每个 app 带 `name`+`bundleIdentifier`、每个版本带 `version`+`downloadURL`，缺了就丢条目或报 `lc.sources.error.missingDownload`。
3. 锁定条目（`lock:"1"`，约 19,300 条）`downloadURL` 为空，转换后必然无版本可装。

## 刷新

```bash
python3 refresh_source.py                 # 在线拉明文侧 + 逐条探测
python3 refresh_source.py --offline /tmp/spa.html   # 用本地缓存离线转换
python3 refresh_source.py --probe 0        # 只转格式不探测
```

产物：`apps-livecontainer.json`（只含实测可下的）、`apps-livecontainer-full.json`（全部 123 条已解锁 IPA）、`refresh_report.json`（逐条探测结果）。
