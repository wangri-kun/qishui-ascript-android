# -*- coding: utf-8 -*-
"""
汽水音乐安卓自动化脚本 — 用户配置文件
===================================
所有可调参数的【默认值】统一维护在 defaults.py（工厂默认，单一真源，请勿改）。
本文件用于【覆盖默认值】：把对应行的 _D["KEY"] 改成你想要的字面量即可。
修改后重新上传/同步工程即可生效。

抗版本更新设计：
  - 广告入口优先由无障碍控件树 / OCR 动态发现（ENTRY_*），坐标预设只作兜底
  - 所有界面识别文案集中在 defaults.py 下半部分；汽水音乐改文案时在下方覆盖对应 KEYWORD
  - 额度耗尽同时按「会员推销 + 入口消失」判断，不依赖单一字面量
"""

import importlib.util
import os


def _load_defaults():
    """加载同目录 defaults.py 的工厂默认配置。"""
    dpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "defaults.py")
    spec = importlib.util.spec_from_file_location("qishui_config_defaults", dpath)
    if not spec or not spec.loader:
        raise RuntimeError("无法加载 defaults.py，请确认工程文件完整")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.DEFAULTS


_D = _load_defaults()

# ============== 目标应用 ==============
APP_NAME = _D["APP_NAME"]
APP_PACKAGE = _D["APP_PACKAGE"]          # 安卓版汽水音乐包名（iOS 为 com.soda.music）

# ============== 循环与超时控制 ==============
MAX_LOOP_COUNT = _D["MAX_LOOP_COUNT"]                    # 最大循环次数（防死循环）
TARGET_CLAIM_COUNT = _D["TARGET_CLAIM_COUNT"]            # 目标领取次数（0 = 不限次数）
LOOP_INTERVAL = _D["LOOP_INTERVAL"]                      # 每轮结束后的间隔秒数
MAX_IDLE_ROUNDS = _D["MAX_IDLE_ROUNDS"]                  # 连续多少轮未成功就退出
FIRST_ROUND_TIMEOUT = _D["FIRST_ROUND_TIMEOUT"]          # 首轮等待广告结束超时（秒）
AD_COUNTDOWN_TIMEOUT = _D["AD_COUNTDOWN_TIMEOUT"]        # 单轮广告默认等待超时（秒）
MAX_AD_TIMEOUT = _D["MAX_AD_TIMEOUT"]                    # 动态倒计时顺延上限（秒）
COUNTDOWN_STALL_TIMEOUT = _D["COUNTDOWN_STALL_TIMEOUT"]  # 倒计时停滞多少秒判定卡死（0=关闭）

# ============== 引擎与无人值守 ==============
SELECTOR_MODE = _D["SELECTOR_MODE"]      # 无障碍检索模式：2=FILTERED_SIMPLE / 9=Root / 6=HID
KEEP_SCREEN_ON = _D["KEEP_SCREEN_ON"]    # 保持屏幕常亮，防息屏中断
AUTO_RESTART_APP = _D["AUTO_RESTART_APP"]  # 连续失败达 3 的倍数轮次时自动重启 App
ENABLE_COLD_RESTART_FALLBACK = _D["ENABLE_COLD_RESTART_FALLBACK"]  # Root/Shizuku 下 am force-stop
SHOW_SUMMARY_TOAST = _D["SHOW_SUMMARY_TOAST"]  # 结束时 Toast 展示统计摘要
LOG_FILE = _D["LOG_FILE"]                # 可选日志落盘路径（空字符串 = 不落盘）
OCR_ENGINE = _D["OCR_ENGINE"]            # OCR 引擎：paddle（更准）/ mlkit（更快）
CLICK_JITTER_PX = _D["CLICK_JITTER_PX"]  # 防机械点击随机抖动半径（像素；0=关闭）

# ============== 广告入口坐标预设（动态发现失败时的兜底） ==============
# 不同版本/机型「免」/「免费听」入口位置可能不同，预设明细见 defaults.py：
#   default_top_right / huawei_play_side / redmi_note_14_pro_plus
MIAN_PRESETS = _D["MIAN_PRESETS"]
MIAN_PRESET = _D["MIAN_PRESET"]          # 默认选用的预设名
MIAN_X_RATIO = _D["MIAN_X_RATIO"]        # 手动微调相对比例（None=用预设；填 0~1 小数覆盖）
MIAN_Y_RATIO = _D["MIAN_Y_RATIO"]
MIAN_FALLBACK_RATIOS = _D["MIAN_FALLBACK_RATIOS"]  # 主坐标失效后的备选比例列表
AUTO_TRY_MIAN_FALLBACK = _D["AUTO_TRY_MIAN_FALLBACK"]  # 开启多位置自动回退探测
AUTO_CLICK_MIAN = _D["AUTO_CLICK_MIAN"]  # True=全自动 / False=半自动（首轮手动点一次）

# ============== 动态入口发现（抗 App 改版的核心） ==============
DYNAMIC_ENTRY_ENABLED = _D["DYNAMIC_ENTRY_ENABLED"]
ENTRY_SEARCH_REGIONS = _D["ENTRY_SEARCH_REGIONS"]      # 搜索区域（相对比例）：播放页右下角 → 首页右上角
ENTRY_FULLSCREEN_FALLBACK = _D["ENTRY_FULLSCREEN_FALLBACK"]
ENTRY_KEYWORDS = _D["ENTRY_KEYWORDS"]                  # 入口文字关键词（按优先级）
ENTRY_EXCLUDE_KEYWORDS = _D["ENTRY_EXCLUDE_KEYWORDS"]  # 命中即不算入口
ENTRY_EXCLUDE_REGEXES = _D["ENTRY_EXCLUDE_REGEXES"]

# ============== 界面识别关键词（外置，改文案无需动核心代码） ==============
HOME_TOP_ANCHORS = _D["HOME_TOP_ANCHORS"]
HOME_BOTTOM_TABS = _D["HOME_BOTTOM_TABS"]
HOME_ANCHOR_KEYWORDS = _D["HOME_ANCHOR_KEYWORDS"]
SPLASH_SKIP_KEYWORDS = _D["SPLASH_SKIP_KEYWORDS"]
POPUP_KEYWORDS = _D["POPUP_KEYWORDS"]
CLOSE_KEYWORDS = _D["CLOSE_KEYWORDS"]
COUNTDOWN_KEYWORDS = _D["COUNTDOWN_KEYWORDS"]
CONTINUE_WATCHING_KEYWORDS = _D["CONTINUE_WATCHING_KEYWORDS"]
RETENTION_REGEXES = _D["RETENTION_REGEXES"]
QUOTA_EXHAUSTED_KEYWORDS = _D["QUOTA_EXHAUSTED_KEYWORDS"]
QUOTA_PROMO_REGEXES = _D["QUOTA_PROMO_REGEXES"]
QUOTA_PROMO_HINTS = _D["QUOTA_PROMO_HINTS"]
DOWNLOAD_POPUP_HINTS = _D["DOWNLOAD_POPUP_HINTS"]
DOWNLOAD_POPUP_EXIT_KEYWORDS = _D["DOWNLOAD_POPUP_EXIT_KEYWORDS"]
APP_VERSION_ALERT = _D["APP_VERSION_ALERT"]
