# -*- coding: utf-8 -*-
"""
汽水音乐安卓自动化脚本 — 用户配置文件
===================================
将可调参数独立存放，方便拉取代码更新时不与核心逻辑冲突。
修改后重新上传/同步工程即可生效。

抗版本更新设计：
  - 广告入口优先由无障碍控件树 / OCR 动态发现（ENTRY_*），坐标预设只作兜底
  - 所有界面识别文案集中在本文件下半部分，汽水音乐改文案时只需改这里
  - 额度耗尽同时按「会员推销 + 入口消失」判断，不依赖单一字面量
"""

# ============== 目标应用 ==============
APP_NAME = "汽水音乐"
APP_PACKAGE = "com.luna.music"          # 安卓版汽水音乐包名（iOS 为 com.soda.music）

# ============== 循环与超时控制 ==============
MAX_LOOP_COUNT = 100                    # 最大循环次数（防死循环）
TARGET_CLAIM_COUNT = 0                  # 目标领取次数（0 = 不限次数，领满或空跑达上限自动退出）
LOOP_INTERVAL = 3                       # 每轮结束后的间隔秒数
MAX_IDLE_ROUNDS = 10                    # 连续多少轮未成功就退出（兜底防空耗）
FIRST_ROUND_TIMEOUT = 70                # 首轮等待广告结束超时（秒，给手动模式或加载留足时间）
AD_COUNTDOWN_TIMEOUT = 65               # 单轮广告默认等待超时（秒，覆盖 30s~60s 长视频广告）
MAX_AD_TIMEOUT = 150                    # 动态倒计时顺延上限（秒，覆盖多广告串联）
COUNTDOWN_STALL_TIMEOUT = 15            # 倒计时数字连续停滞多少秒判定卡死并提前结束本轮（0=关闭）

# ============== 引擎与无人值守 ==============
# 无障碍控件检索模式：2 = FILTERED_SIMPLE（无障碍默认），9 = Root 模式，6 = HID 模式
SELECTOR_MODE = 2
KEEP_SCREEN_ON = True                   # 保持屏幕常亮，防息屏中断
AUTO_RESTART_APP = True                 # 连续失败达到 3 的倍数轮次时自动重启 App 恢复
ENABLE_COLD_RESTART_FALLBACK = False    # 重启恢复时是否尝试通过 shell 执行 am force-stop（仅 Root/Shizuku 设备建议开启）
SHOW_SUMMARY_TOAST = True               # 脚本结束时尝试通过系统 Toast 展示统计摘要

# OCR 引擎：paddle（百度 PP-OCR V5，更准） / mlkit（谷歌，更快）
OCR_ENGINE = "paddle"

# 防机械点击像素随机抖动半径（像素；设为 0 则禁用抖动，始终严格留在屏幕及目标区域内）
CLICK_JITTER_PX = 4

# ============== 广告入口坐标预设（动态发现失败时的兜底） ==============
# 不同版本/机型「免」/「免费听」入口位置可能不同：
#   - default_top_right        : 旧版首页右上角 (0.937, 0.063)
#   - huawei_play_side         : 部分华为/鸿蒙版播放页右侧 (0.790, 0.814)（Issue #1 @mengsen182）
#   - redmi_note_14_pro_plus   : 红米 Note 14 Pro+ 播放页右下角「免费听」(0.798, 0.836)
MIAN_PRESETS = {
    "default_top_right": (0.937, 0.063),
    "huawei_play_side": (0.790, 0.814),
    "redmi_note_14_pro_plus": (0.798, 0.836),
}

# 默认选用的预设名称（动态发现生效后会自动晋升为本次运行主入口）
MIAN_PRESET = "redmi_note_14_pro_plus"

# 手动微调相对比例（保持为 None 时自动读取上面 MIAN_PRESET 对应的值；填 0~1 小数则优先覆盖预设）
MIAN_X_RATIO = None
MIAN_Y_RATIO = None

# 若主坐标点击后仍停在首页，依次自动尝试的备选坐标比例列表（生效后本轮运行会自动切换为主入口）
MIAN_FALLBACK_RATIOS = (
    (0.798, 0.836),
    (0.937, 0.063),
    (0.790, 0.814),
)
AUTO_TRY_MIAN_FALLBACK = True           # 开启多位置自动回退探测

# 是否自动点击广告入口：
#   True  = 全自动模式（推荐）
#   False = 半自动模式（首轮手动点一次，后续由脚本自动接管）
AUTO_CLICK_MIAN = True

# ============== 动态入口发现（抗 App 改版的核心） ==============
# 开启后先按无障碍控件树 text/desc 查找，再用一次全屏 OCR 在指定区域内找入口文字；
# 命中则直接点文字中心，完全不依赖固定坐标；找不到才回退上面的 MIAN_PRESETS。
DYNAMIC_ENTRY_ENABLED = True

# 搜索区域（相对比例 [x1, y1, x2, y2]），按优先级排列：播放页右下角 → 首页右上角
ENTRY_SEARCH_REGIONS = (
    (0.55, 0.65, 1.00, 0.96),
    (0.70, 0.00, 1.00, 0.22),
)
ENTRY_FULLSCREEN_FALLBACK = True        # 指定区域找不到时，允许在首页全屏按 ENTRY_KEYWORDS 搜索

# 入口文字关键词（按优先级排列；「免」仅匹配独立单字/「免字」，避免误点「免费听30天」）
ENTRY_KEYWORDS = ("免费听歌", "免费听", "看广告免费", "免字", "免")

# 命中这些词或正则时一律不算入口（会员推销、额度用尽、下载按钮等）
ENTRY_EXCLUDE_KEYWORDS = (
    "开通会员", "立即开通", "SVIP", "立即购买", "立即下载",
    "看视频领取", "领取更多时长", "续费会员", "会员享专属",
)
ENTRY_EXCLUDE_REGEXES = (r"免费听\s*\d+\s*天", r"免费听\s*\d+\s*日")

# ============== 界面识别关键词（外置，改文案无需动核心代码） ==============
# 首页特征锚点（顶部探索标签 + 底部导航精确标签）
HOME_TOP_ANCHORS = ("模式探索", "模式选择")
HOME_BOTTOM_TABS = ("发现", "音乐", "我的")
HOME_ANCHOR_KEYWORDS = ("模式选择", "模式探索", "发现", "音乐")

# 开屏跳过关键词
SPLASH_SKIP_KEYWORDS = ("跳过广告", "跳过")

# 普通弹窗黑名单与安全关闭按钮
POPUP_KEYWORDS = (
    "续费会员", "会员享专属", "开通会员", "立即开通",
    "看视频领取", "领取更多时长", "看视频得",
)
CLOSE_KEYWORDS = (
    "关闭", "以后再说", "暂不", "稍后", "我知道了", "取消", "×", "✕", "✖",
    "放弃下载", "取消下载", "暂不下载", "不下载",
)

# 广告倒计时文案与继续观看挽留提示
COUNTDOWN_KEYWORDS = (
    "秒后可领取", "秒后领取", "秒后关闭", "秒后获得",
    "s后可领取", "s后领取", "S后可领取", "S后领取",
)
CONTINUE_WATCHING_KEYWORDS = ("继续观看", "继续看视频", "继续看广告")
RETENTION_REGEXES = (r"再看\s*\d+\s*秒", r"第\s*\d+\s*日免费听")

# 当日额度领满特征（无条件的硬特征）
QUOTA_EXHAUSTED_KEYWORDS = (
    "今日已领完", "今日次数已用完", "今日已达上限",
    "明日再来", "明天再来", "次数已用完",
)
# 会员推销式额度耗尽（仅在首页生效，避免广告创意里的「免费听30天」误判）：
# 命中正则或推销词 + 动态入口消失时，判定当日额度领完
QUOTA_PROMO_REGEXES = (r"免费听\s*\d+\s*天", r"免费听\s*\d+\s*日")
QUOTA_PROMO_HINTS = ("开通会员", "SVIP", "会员专享", "立即开通")

# 下载安装弹窗（点「放弃下载」，绝不误点「立即下载」）
DOWNLOAD_POPUP_HINTS = ("立即下载", "下载安装", "去下载")
DOWNLOAD_POPUP_EXIT_KEYWORDS = ("放弃下载", "取消下载", "暂不下载", "不下载")

# ============== 版本自检与 UI 漂移告警 ==============
APP_VERSION_ALERT = True                # 启动时尝试读取 App 版本；连续空跑时提示可能 UI 改版并输出 OCR 样本
