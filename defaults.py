# -*- coding: utf-8 -*-
"""
汽水音乐安卓自动化脚本 — 工厂默认配置（单一真源）
=============================================
所有可调参数的默认值集中维护于此，__init__.py 与 config.py 都从这里读取，
避免默认值在多个文件重复维护导致漂移。

⚠️ 请勿直接修改本文件：要改配置请编辑同目录 config.py（覆盖对应项即可）。
"""

DEFAULTS = {
    "APP_NAME": "汽水音乐",
    "APP_PACKAGE": "com.luna.music",
    "MAX_LOOP_COUNT": 100,
    "TARGET_CLAIM_COUNT": 0,
    "LOOP_INTERVAL": 3,
    "MAX_IDLE_ROUNDS": 10,
    "FIRST_ROUND_TIMEOUT": 70,
    "AD_COUNTDOWN_TIMEOUT": 65,
    "MAX_AD_TIMEOUT": 150,
    "COUNTDOWN_STALL_TIMEOUT": 15,
    "SELECTOR_MODE": 2,
    "KEEP_SCREEN_ON": True,
    "AUTO_RESTART_APP": True,
    "ENABLE_COLD_RESTART_FALLBACK": False,
    "SHOW_SUMMARY_TOAST": True,
    "OCR_ENGINE": "paddle",
    "CLICK_JITTER_PX": 4,
    "MIAN_PRESETS": {
        "default_top_right": (0.937, 0.063),
        "huawei_play_side": (0.790, 0.814),
        "redmi_note_14_pro_plus": (0.798, 0.836),
    },
    "MIAN_PRESET": "redmi_note_14_pro_plus",
    "MIAN_X_RATIO": None,
    "MIAN_Y_RATIO": None,
    "MIAN_FALLBACK_RATIOS": ((0.798, 0.836), (0.937, 0.063), (0.790, 0.814)),
    "AUTO_TRY_MIAN_FALLBACK": True,
    "AUTO_CLICK_MIAN": True,
    # 动态入口发现（抗 App 改版）
    "DYNAMIC_ENTRY_ENABLED": True,
    "ENTRY_SEARCH_REGIONS": ((0.55, 0.65, 1.00, 0.96), (0.70, 0.00, 1.00, 0.22)),
    "ENTRY_FULLSCREEN_FALLBACK": True,
    "ENTRY_KEYWORDS": ("免费听歌", "免费听", "看广告免费", "免字", "免"),
    "ENTRY_EXCLUDE_KEYWORDS": (
        "开通会员", "立即开通", "SVIP", "立即购买", "立即下载",
        "看视频领取", "领取更多时长", "续费会员", "会员享专属",
    ),
    "ENTRY_EXCLUDE_REGEXES": (r"免费听\s*\d+\s*天", r"免费听\s*\d+\s*日"),
    # 外置界面识别文案
    "HOME_TOP_ANCHORS": ("模式探索", "模式选择"),
    "HOME_BOTTOM_TABS": ("发现", "音乐", "我的"),
    "HOME_ANCHOR_KEYWORDS": ("模式选择", "模式探索", "发现", "音乐"),
    "SPLASH_SKIP_KEYWORDS": ("跳过广告", "跳过"),
    "POPUP_KEYWORDS": (
        "续费会员", "会员享专属", "开通会员", "立即开通",
        "看视频领取", "领取更多时长", "看视频得",
    ),
    "CLOSE_KEYWORDS": (
        "关闭", "以后再说", "暂不", "稍后", "我知道了", "取消", "×", "✕", "✖",
        "放弃下载", "取消下载", "暂不下载", "不下载",
    ),
    "COUNTDOWN_KEYWORDS": (
        "秒后可领取", "秒后领取", "秒后关闭", "秒后获得",
        "s后可领取", "s后领取", "S后可领取", "S后领取",
    ),
    "CONTINUE_WATCHING_KEYWORDS": ("继续观看", "继续看视频", "继续看广告"),
    "RETENTION_REGEXES": (r"再看\s*\d+\s*秒", r"第\s*\d+\s*日免费听"),
    "QUOTA_EXHAUSTED_KEYWORDS": (
        "今日已领完", "今日次数已用完", "今日已达上限",
        "明日再来", "明天再来", "次数已用完",
    ),
    "QUOTA_PROMO_REGEXES": (r"免费听\s*\d+\s*天", r"免费听\s*\d+\s*日"),
    "QUOTA_PROMO_HINTS": ("开通会员", "SVIP", "会员专享", "立即开通"),
    "DOWNLOAD_POPUP_HINTS": ("立即下载", "下载安装", "去下载"),
    "DOWNLOAD_POPUP_EXIT_KEYWORDS": ("放弃下载", "取消下载", "暂不下载", "不下载"),
    "APP_VERSION_ALERT": True,
    "LOG_FILE": "",
}
