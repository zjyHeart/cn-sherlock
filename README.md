# cn-sherlock

面向中国大陆社交与技术平台的开源 **品牌/ID 查重与个人隐私自查工具**（混合检索引擎版）。

## 为什么做 cn-sherlock？

原版 [Sherlock](https://github.com/sherlock-project/sherlock) 依赖「拼接公开主页 URL」来检测用户名，但在中国大陆互联网环境下存在三大水土不服：
1. **URL 机制不同**：小红书、抖音、B站、微博等主流平台大多使用纯数字 UID 或随机哈希，而非用户名直连。
2. **中文重名普遍**：需要结合头像、简介与关键词做二次人工核验，而非只看一个 HTTP 200。
3. **登录墙严格**：未登录直连往往被重定向或触发风控。

`cn-sherlock` 采用 **双轨混合检索引擎 + 本地离线交互报告页** 解决上述问题：
- **轨道 A（公开直连探测）**：针对 Gitee、V2EX、CSDN、博客园、SegmentFault、知乎/豆瓣个性域名、PyPI 等开放站点，通过 YAML 规则异步直连探测，并提取页面标题、简介与头像。
- **轨道 B（搜索引擎聚合 + 官方直达复核）**：针对小红书、微博、B站、抖音、微信公众号、快手、掘金等强登录墙或纯数字 UID 平台，通过搜索引擎公开索引聚合候选账号，同时提供官方站内搜索直达链接——**完全免登录，不绕过任何登录墙或验证码**。
- **中文重名消歧评分**：支持 `-k/--keyword` 传入辅助特征词（如城市、行业、个人简介关键词），在结果中高亮命中项。
- **零依赖离线 HTML 报告页**：一键生成单文件交互式网页报告，支持按状态（已占用 / 疑似重名 / 需人工确认 / 未发现）与轨道筛选，支持逐项勾选「已核验」。

## 快速开始

建议使用 `uv` 或 Python 3.10+ 虚拟环境安装：

```bash
cd cn-sherlock
uv venv
uv pip install -e ".[dev]"
uv run --no-sync cnsherlock
```

在终端直接运行 `cnsherlock` 打开菜单。默认模式会直连支持该名称的平台。选择“仅生成本地复核清单”可离线生成搜索轨道的官方链接，选择第三项会额外将查询词发给 Bing。

菜单生成的报告保存在 `reports/`，文件名使用时间戳。扫描时按 Ctrl+C 会保存已完成的结果，报告标有“已中断”，退出码为 130。

报告支持切换卡片、表格和深色模式。关闭前点击“导出核验进度”，保存包含勾选状态和备注的 JSON。下次打开同一份 HTML，点击“导入进度”恢复记录。

### 本机网页和独立程序

运行 `cnsherlock web` 打开浏览器，按 Ctrl+C 退出。网页仅监听 127.0.0.1，默认离线生成复核清单。勾选保存后，首页可以重新打开或逐条移除报告。历史保存在配置文件同目录的 history.sqlite3 中。核验进度需单独导出。

报告页可下载原始 HTML、导出只含状态计数的脱敏文本，或通过浏览器打印将当前筛选结果和备注保存为 PDF。

从 GitHub Actions 的 Tests 构建下载对应平台的压缩包，解压 ZIP 和其中的 desktop.tar.gz，启动 cnsherlock 即可打开网页。独立程序也支持 CLI 子命令。

运行 `cnsherlock doctor` 检查环境。可在 ~/.cnsherlock/config.yaml 中配置 report_dir（自动报告目录，相对配置文件解析）、timeout（秒）和 port（0 表示自动分配），或用 CNSHERLOCK_CONFIG 指定配置路径。

### 常用命令

```bash
# 1. 查看支持的所有平台与探测轨道
cnsherlock sites

# 2. 对某个英文 ID / 品牌名进行双轨查重，并生成离线 HTML 报告
cnsherlock check mybrand --html reports/mybrand.html --open

# 3. 针对中文昵称，附带辅助消歧关键词，导出 HTML + Markdown 报告
cnsherlock check "极客公园" -k 科技 -k 媒体 --html reports/geekpark.html --md reports/geekpark.md

# 4. 仅运行轨道 A（极速直连探测）
cnsherlock check torvalds --track direct

# 5. 关闭在线搜索（仅直连 + 生成主流平台官方核验清单）
cnsherlock check "测试品牌" --no-live-search --html reports/brand.html

# 6. 校验内置或自定义 YAML 规则文件
cnsherlock validate
```

## 自定义扩展站点规则

你可以通过 `--rules my_sites.yaml` 加载自定义规则文件，或直接向 `src/cnsherlock/rules/` 提交 PR：

```yaml
sites:
  - id: my_forum
    name: 示例社区
    category: 开发者社区
    track: direct
    supports_chinese: false
    url_template: "https://example.com/u/{query}"
    manual_search_url: "https://example.com/search?q={query_quoted}"
    error_type: status_code
    not_found_indicators:
      - "用户不存在"
```

## 合规与免责声明

- 本项目**仅查询公开可访问信息**，不内置任何绕过登录墙、破解验证码或未授权访问逻辑。
- 默认开启温和并发与限流，请勿将其用于高频扫描或恶意爬取。
- 仅限用于**个人隐私自查、品牌/ID 查重及合法授权的安全研究**。
