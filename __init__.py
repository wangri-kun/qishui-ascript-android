# -*- coding: utf-8 -*-
"""
汽水音乐 安卓自动化脚本 — 自动看广告获取免费听歌权益
=====================================================
改造自 iOS 版（原作者 wei6718189），适配 AScript 安卓引擎。

与 iOS 版的主要差异：
  1. 模块从 ascript.ios.* 换成 ascript.android.*
  2. 安卓有完整控件树，优先用 Selector 精确查找，OCR 兜底
  3. 包名改为安卓版汽水音乐 com.luna.music
  4. 点击走无障碍通道，不会被 App 检测（iOS 的 WDA 点击容易被拦截）

功能流程：
   启动 App → 跳开屏广告 → 清弹窗 → 校验首页 → 动态发现广告入口（「免」/「免费听」）
   → 控件树/OCR 未命中时回退坐标预设 → 进广告
   → 等倒计时结束（支持 60s+ 长广告/防直播诱导/防跳转劫持/防短剧误判）
   → 点「领取成功」→ 点「领取奖励」→ 自动进下一轮 → 循环（领满自动退出）
"""

import importlib.util
import os
import random
import re
import sys
import time
import traceback

# ============== 基础模块导入 ==============
from ascript.android import action, system  # type: ignore
from ascript.android.system import Device  # type: ignore
from ascript.android.screen import Ocr  # type: ignore
from ascript.android.node import Selector  # type: ignore


# ============== 全局配置（优先加载 config.py，缺省时使用 defaults.py 工厂默认值） ==============

def _load_defaults():
    """从同目录 defaults.py 加载工厂默认配置（单一真源）；缺失/损坏时快速报错而非静默降级。"""
    dpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "defaults.py")
    if not os.path.isfile(dpath):
        raise RuntimeError("缺少 defaults.py（工厂默认配置），请重新同步完整工程")
    spec = importlib.util.spec_from_file_location("qishui_defaults", dpath)
    if not spec or not spec.loader:
        raise RuntimeError("无法加载 defaults.py（工厂默认配置）")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    defaults = getattr(mod, "DEFAULTS", None)
    if not isinstance(defaults, dict) or not defaults:
        raise RuntimeError("defaults.py 中缺少有效的 DEFAULTS 字典")
    return defaults


_DEFAULT_CONFIG = _load_defaults()


def _is_valid_number(val):
    """判断是否为有效数值（排除 bool）。"""
    return not isinstance(val, bool) and isinstance(val, (int, float))


def _parse_rect_delayed(val):
    """_validate_config 阶段 _parse_rect 尚未定义，提供轻量 4 元比例序列解析。"""
    if isinstance(val, (list, tuple)) and len(val) == 4:
        try:
            nums = [float(v) for v in val]
            if all(_is_valid_number(v) for v in nums):
                return nums
        except (TypeError, ValueError):
            pass
    return None


def _validate_config(resolved):
    """校验合并后的配置项，修正越界/非法值并收集可读告警。"""
    warnings = []
    default_ratio = _DEFAULT_CONFIG["MIAN_PRESETS"]["default_top_right"]

    # 分别校验 X/Y，仅回退非法分量，保留另一项合法值（避免"一错全重置"）
    rx = resolved.get("MIAN_X_RATIO")
    ry = resolved.get("MIAN_Y_RATIO")
    if not (_is_valid_number(rx) and 0.0 < float(rx) < 1.0):
        warnings.append(f"MIAN_X_RATIO={rx!r} 必须为 (0, 1) 区间比例坐标，已回退 {default_ratio[0]}")
        resolved["MIAN_X_RATIO"] = float(default_ratio[0])
    else:
        resolved["MIAN_X_RATIO"] = float(rx)
    if not (_is_valid_number(ry) and 0.0 < float(ry) < 1.0):
        warnings.append(f"MIAN_Y_RATIO={ry!r} 必须为 (0, 1) 区间比例坐标，已回退 {default_ratio[1]}")
        resolved["MIAN_Y_RATIO"] = float(default_ratio[1])
    else:
        resolved["MIAN_Y_RATIO"] = float(ry)

    for key in (
        "MAX_LOOP_COUNT",
        "MAX_IDLE_ROUNDS",
        "FIRST_ROUND_TIMEOUT",
        "AD_COUNTDOWN_TIMEOUT",
        "MAX_AD_TIMEOUT",
    ):
        val = resolved.get(key)
        if not _is_valid_number(val) or val <= 0:
            default_val = _DEFAULT_CONFIG[key]
            warnings.append(f"{key}={val!r} 非法或 <= 0，已回退默认值 {default_val}")
            resolved[key] = default_val

    for key in (
        "TARGET_CLAIM_COUNT",
        "LOOP_INTERVAL",
        "COUNTDOWN_STALL_TIMEOUT",
        "CLICK_JITTER_PX",
    ):
        val = resolved.get(key)
        if not _is_valid_number(val) or val < 0:
            warnings.append(f"{key}={val!r} 非法或 < 0，已钳位为 0")
            resolved[key] = 0

    # SELECTOR_MODE 必须为非负整数（2=FILTERED_SIMPLE / 9=Root / 6=HID）
    sm = resolved.get("SELECTOR_MODE")
    if not _is_valid_number(sm) or int(sm) < 0:
        warnings.append(f"SELECTOR_MODE={sm!r} 非法，已回退默认 {_DEFAULT_CONFIG['SELECTOR_MODE']}")
        resolved["SELECTOR_MODE"] = _DEFAULT_CONFIG["SELECTOR_MODE"]
    else:
        resolved["SELECTOR_MODE"] = int(sm)

    # OCR_ENGINE 仅支持 paddle / mlkit
    if resolved.get("OCR_ENGINE") not in ("paddle", "mlkit"):
        warnings.append(f"OCR_ENGINE={resolved.get('OCR_ENGINE')!r} 仅支持 paddle/mlkit，已回退 paddle")
        resolved["OCR_ENGINE"] = "paddle"

    # 布尔开关必须为真实 bool（避免字符串 "False" 被当作真值）
    for key in (
        "KEEP_SCREEN_ON", "AUTO_RESTART_APP", "ENABLE_COLD_RESTART_FALLBACK",
        "SHOW_SUMMARY_TOAST", "AUTO_TRY_MIAN_FALLBACK", "AUTO_CLICK_MIAN",
        "DYNAMIC_ENTRY_ENABLED", "ENTRY_FULLSCREEN_FALLBACK", "APP_VERSION_ALERT",
    ):
        val = resolved.get(key)
        if not isinstance(val, bool):
            warnings.append(f"{key}={val!r} 非布尔值，已回退默认 {_DEFAULT_CONFIG[key]}")
            resolved[key] = _DEFAULT_CONFIG[key]

    if resolved["MAX_AD_TIMEOUT"] < resolved["AD_COUNTDOWN_TIMEOUT"]:
        warnings.append(
            f"MAX_AD_TIMEOUT={resolved['MAX_AD_TIMEOUT']!r} 小于 "
            f"AD_COUNTDOWN_TIMEOUT={resolved['AD_COUNTDOWN_TIMEOUT']!r}，已自动上调"
        )
        resolved["MAX_AD_TIMEOUT"] = resolved["AD_COUNTDOWN_TIMEOUT"]

    regions = resolved.get("ENTRY_SEARCH_REGIONS")
    valid_regions = []
    if isinstance(regions, (list, tuple)):
        for region in regions:
            parsed = _parse_rect_delayed(region)
            if parsed is not None and all(0.0 <= v <= 1.0 for v in parsed) and parsed[0] < parsed[2] and parsed[1] < parsed[3]:
                valid_regions.append(tuple(parsed))
    if not valid_regions:
        warnings.append("ENTRY_SEARCH_REGIONS 非法，已回退默认搜索区域")
        resolved["ENTRY_SEARCH_REGIONS"] = _DEFAULT_CONFIG["ENTRY_SEARCH_REGIONS"]
    else:
        resolved["ENTRY_SEARCH_REGIONS"] = tuple(valid_regions)

    return resolved, warnings


def _resolve_mian_ratio(presets, preset_name, x_override, y_override):
    """解析「免」字坐标：手动比例优先，其次取预设；预设名或坐标值非法时回退默认坐标并返回告警。"""
    default_ratio = _DEFAULT_CONFIG["MIAN_PRESETS"]["default_top_right"]
    warnings = []

    if preset_name in presets:
        preset_ratio = presets[preset_name]
    else:
        preset_ratio = default_ratio
        warnings.append(
            f"MIAN_PRESET={preset_name!r} 不在 MIAN_PRESETS 中，已回退 {default_ratio}；"
            f"可选预设: {sorted(presets)}"
        )

    try:
        px, py = float(preset_ratio[0]), float(preset_ratio[1])
    except (TypeError, ValueError, IndexError):
        px, py = float(default_ratio[0]), float(default_ratio[1])
        if not warnings:
            warnings.append(f"MIAN_PRESETS[{preset_name!r}] 坐标非法，已回退 {default_ratio}")

    def _coerce(override, fallback, axis):
        """把覆盖值安全转为 float：非数字时回退预设分量并告警，绝不抛异常。"""
        if override is None:
            return fallback
        try:
            return float(override)
        except (TypeError, ValueError):
            warnings.append(f"MIAN_{axis}_RATIO={override!r} 无法转为数字，已回退 {fallback}")
            return fallback

    x_ratio = _coerce(x_override, px, "X")
    y_ratio = _coerce(y_override, py, "Y")
    return x_ratio, y_ratio, ("；".join(warnings) if warnings else None)


def _load_user_config():
    """加载同目录 config.py，兼容 AScript 包运行与单元测试直接加载两种场景。"""
    cfg_mod = None
    if __package__:
        try:
            from . import config as _pkg_cfg  # type: ignore
            cfg_mod = _pkg_cfg
        except Exception:
            cfg_mod = None
    if cfg_mod is None:
        cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.py")
        if os.path.isfile(cfg_path):
            try:
                spec = importlib.util.spec_from_file_location("qishui_user_config", cfg_path)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    cfg_mod = mod
            except Exception as e:
                print(f"[config] 加载 config.py 失败，已回退内置默认配置: {e}", file=sys.stderr)
                cfg_mod = None

    resolved = {}
    for key, default_val in _DEFAULT_CONFIG.items():
        if cfg_mod is not None and hasattr(cfg_mod, key):
            resolved[key] = getattr(cfg_mod, key)
        else:
            resolved[key] = default_val

    presets = resolved["MIAN_PRESETS"] or _DEFAULT_CONFIG["MIAN_PRESETS"]
    x_ratio, y_ratio, preset_warning = _resolve_mian_ratio(
        presets,
        resolved["MIAN_PRESET"],
        resolved["MIAN_X_RATIO"],
        resolved["MIAN_Y_RATIO"],
    )
    if preset_warning:
        # 模块加载阶段 log() 还未定义，直接写 stderr，避免配置写错后静默用默认坐标
        print(f"[config] {preset_warning}", file=sys.stderr)
    resolved["MIAN_X_RATIO"] = x_ratio
    resolved["MIAN_Y_RATIO"] = y_ratio
    resolved, config_warnings = _validate_config(resolved)
    for warn in config_warnings:
        print(f"[config] {warn}", file=sys.stderr)
    return resolved


_CFG = _load_user_config()

APP_NAME = _CFG["APP_NAME"]
APP_PACKAGE = _CFG["APP_PACKAGE"]

MAX_LOOP_COUNT = _CFG["MAX_LOOP_COUNT"]
TARGET_CLAIM_COUNT = _CFG["TARGET_CLAIM_COUNT"]
LOOP_INTERVAL = _CFG["LOOP_INTERVAL"]
MAX_IDLE_ROUNDS = _CFG["MAX_IDLE_ROUNDS"]
FIRST_ROUND_TIMEOUT = _CFG["FIRST_ROUND_TIMEOUT"]
AD_COUNTDOWN_TIMEOUT = _CFG["AD_COUNTDOWN_TIMEOUT"]
MAX_AD_TIMEOUT = _CFG["MAX_AD_TIMEOUT"]
COUNTDOWN_STALL_TIMEOUT = _CFG["COUNTDOWN_STALL_TIMEOUT"]

SELECTOR_MODE = _CFG["SELECTOR_MODE"]
KEEP_SCREEN_ON = _CFG["KEEP_SCREEN_ON"]
AUTO_RESTART_APP = _CFG["AUTO_RESTART_APP"]
ENABLE_COLD_RESTART_FALLBACK = _CFG["ENABLE_COLD_RESTART_FALLBACK"]
SHOW_SUMMARY_TOAST = _CFG["SHOW_SUMMARY_TOAST"]
OCR_ENGINE = _CFG["OCR_ENGINE"]
LOG_FILE = _CFG["LOG_FILE"]
CLICK_JITTER_PX = _CFG["CLICK_JITTER_PX"]

MIAN_PRESETS = _CFG["MIAN_PRESETS"]
MIAN_PRESET = _CFG["MIAN_PRESET"]
MIAN_X_RATIO = _CFG["MIAN_X_RATIO"]
MIAN_Y_RATIO = _CFG["MIAN_Y_RATIO"]
MIAN_FALLBACK_RATIOS = _CFG["MIAN_FALLBACK_RATIOS"]
AUTO_TRY_MIAN_FALLBACK = _CFG["AUTO_TRY_MIAN_FALLBACK"]
AUTO_CLICK_MIAN = _CFG["AUTO_CLICK_MIAN"]

# 动态入口发现与外置关键词（config.py 可直接覆盖，改文案无需动核心代码）
DYNAMIC_ENTRY_ENABLED = _CFG["DYNAMIC_ENTRY_ENABLED"]
ENTRY_SEARCH_REGIONS = _CFG["ENTRY_SEARCH_REGIONS"]
ENTRY_FULLSCREEN_FALLBACK = _CFG["ENTRY_FULLSCREEN_FALLBACK"]
ENTRY_KEYWORDS = _CFG["ENTRY_KEYWORDS"]
ENTRY_EXCLUDE_KEYWORDS = _CFG["ENTRY_EXCLUDE_KEYWORDS"]
ENTRY_EXCLUDE_REGEXES = _CFG["ENTRY_EXCLUDE_REGEXES"]
HOME_TOP_ANCHORS = _CFG["HOME_TOP_ANCHORS"]
HOME_BOTTOM_TABS = _CFG["HOME_BOTTOM_TABS"]
HOME_ANCHOR_KEYWORDS = _CFG["HOME_ANCHOR_KEYWORDS"]
SPLASH_SKIP_KEYWORDS = _CFG["SPLASH_SKIP_KEYWORDS"]
POPUP_KEYWORDS = _CFG["POPUP_KEYWORDS"]
CLOSE_KEYWORDS = _CFG["CLOSE_KEYWORDS"]
COUNTDOWN_KEYWORDS = _CFG["COUNTDOWN_KEYWORDS"]
CONTINUE_WATCHING_KEYWORDS = _CFG["CONTINUE_WATCHING_KEYWORDS"]
RETENTION_REGEXES = _CFG["RETENTION_REGEXES"]
QUOTA_EXHAUSTED_KEYWORDS = _CFG["QUOTA_EXHAUSTED_KEYWORDS"]
QUOTA_PROMO_REGEXES = _CFG["QUOTA_PROMO_REGEXES"]
QUOTA_PROMO_HINTS = _CFG["QUOTA_PROMO_HINTS"]
DOWNLOAD_POPUP_HINTS = _CFG["DOWNLOAD_POPUP_HINTS"]
DOWNLOAD_POPUP_EXIT_KEYWORDS = _CFG["DOWNLOAD_POPUP_EXIT_KEYWORDS"]
APP_VERSION_ALERT = _CFG["APP_VERSION_ALERT"]

# 运行时全局
SCREEN_W = 1080
SCREEN_H = 2400


# ============== 场景特征常量 ==============

# 系统合法权限弹窗包名（前台防劫持时放行，不强杀）
SAFE_SYSTEM_PACKAGES = (
    "com.android.permissioncontroller",
    "com.google.android.permissioncontroller",
    "com.android.packageinstaller",
    "android",
)

# 首页锚点、弹窗与倒计时关键词见上方 _CFG 赋值（可在 config.py 中直接改）
_COUNTDOWN_RE = re.compile(r"(\d+)\s*[秒sS]后")
_RETENTION_RES = tuple(re.compile(p) for p in RETENTION_REGEXES)
_QUOTA_PROMO_RES = tuple(re.compile(p) for p in QUOTA_PROMO_REGEXES)
_ENTRY_EXCLUDE_RES = tuple(re.compile(p) for p in ENTRY_EXCLUDE_REGEXES)

# 直播间互动弹窗与已在直播间内特征（严格排除"是否继续"，防误点短剧"坚持退出"）
LIVE_PROMPT_HINTS = (
    "继续互动", "继续观看直播", "进入直播间",
    "秒后进入直播", "自动进入直播", "即将进入直播",
    "秒后进入", "自动进入",
)
LIVE_EXIT_BUTTONS = (
    "退出互动", "退出直播间", "不感兴趣", "退出", "取消", "关闭",
)
LIVE_ROOM_HINTS = (
    "更多直播", "说点什么", "在线观众", "直播间人数",
)

# App 内广告落地页（会员推销页等）特征：仅在无倒计时且无继续观看时关闭
AD_LANDING_HINTS = (
    "立即购买", "SVIP", "汽水音乐会员",
)

# 奖励领取第二步确认按钮
CLAIM_STEP2_KEYWORDS = (
    "领取奖励", "立即领取", "开心收下", "再看一个", "继续领奖励",
)


# ============== 工具函数 ==============

def log(msg: str):
    """统一日志打印（兼容 Windows 等非 UTF-8 控制台编码，永不抛出编码异常）"""
    ts = time.strftime("%H:%M:%S", time.localtime())
    line = f"[{ts}] {msg}"
    if LOG_FILE:
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as fp:
                fp.write(line + "\n")
        except Exception:
            pass
    try:
        print(line)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(line.encode(enc, errors="replace").decode(enc, errors="replace"))


def _parse_rect(obj):
    """
    将多种边界格式统一解析为 [left, top, right, bottom]，无效或退化矩形返回 None。
    兼容：
      - AScript Rect 对象 (.x1, .y1, .x2, .y2)
      - Android Rect 对象 (.left, .top, .right, .bottom)
      - dict ({left,top,right,bottom} / {l,t,r,b} / {x1,y1,x2,y2})
      - 4 元 list / tuple
    """
    if obj is None:
        return None
    l = t = r = b = None
    try:
        if isinstance(obj, dict):
            if all(k in obj for k in ("left", "top", "right", "bottom")):
                l, t, r, b = obj["left"], obj["top"], obj["right"], obj["bottom"]
            elif all(k in obj for k in ("l", "t", "r", "b")):
                l, t, r, b = obj["l"], obj["t"], obj["r"], obj["b"]
            elif all(k in obj for k in ("x1", "y1", "x2", "y2")):
                l, t, r, b = obj["x1"], obj["y1"], obj["x2"], obj["y2"]
        elif isinstance(obj, (list, tuple)) and len(obj) == 4:
            l, t, r, b = obj[0], obj[1], obj[2], obj[3]
        else:
            x1 = getattr(obj, "x1", None)
            y1 = getattr(obj, "y1", None)
            x2 = getattr(obj, "x2", None)
            y2 = getattr(obj, "y2", None)
            if x1 is not None and y1 is not None and x2 is not None and y2 is not None:
                l, t, r, b = x1, y1, x2, y2
            else:
                left = getattr(obj, "left", None)
                top = getattr(obj, "top", None)
                right = getattr(obj, "right", None)
                bottom = getattr(obj, "bottom", None)
                if left is not None and top is not None and right is not None and bottom is not None:
                    l, t, r, b = left, top, right, bottom
        if l is None or t is None or r is None or b is None:
            return None
        li, ti, ri, bi = int(l), int(t), int(r), int(b)
        if ri <= li or bi <= ti:
            return None
        return [li, ti, ri, bi]
    except Exception:
        return None


def _in_rect(cx: int, cy: int, rect) -> bool:
    """判断坐标是否落在指定区域 rect=[x1, y1, x2, y2] 内"""
    if not rect or len(rect) != 4:
        return True
    return rect[0] <= cx <= rect[2] and rect[1] <= cy <= rect[3]


def _extract_ocr_item(item):
    """
    统一提取 Ocr.find() / Ocr.find_all() 返回项为 (text, cx, cy)。
    同时兼容 dict 与 OcrText 对象，并在缺少 center_x/center_y 时通过 rect/bounds 回退计算中心点。
    """
    if item is None:
        return None
    try:
        if isinstance(item, dict):
            txt = item.get("text", "") or ""
            cx = item.get("center_x", 0) or 0
            cy = item.get("center_y", 0) or 0
            raw_rect = item.get("rect") if item.get("rect") is not None else item.get("bounds")
        else:
            txt = getattr(item, "text", "") or ""
            cx = getattr(item, "center_x", 0) or 0
            cy = getattr(item, "center_y", 0) or 0
            raw_rect = getattr(item, "rect", None)
            if raw_rect is None:
                raw_rect = getattr(item, "bounds", None)
        txt = str(txt)
        if not txt.strip():
            return None
        cx_i, cy_i = int(cx), int(cy)
        if cx_i <= 0 or cy_i <= 0:
            parsed = _parse_rect(raw_rect)
            if parsed:
                cx_i = (parsed[0] + parsed[2]) // 2
                cy_i = (parsed[1] + parsed[3]) // 2
        if cx_i <= 0 or cy_i <= 0:
            return None
        return (txt, cx_i, cy_i)
    except Exception:
        return None


def get_screen_size():
    """获取屏幕尺寸，读取 Device.display() 并提供安全默认值兜底（失败时重试一次并显式告警）"""
    for attempt in (1, 2):
        try:
            d = Device.display()
            w = int(getattr(d, "widthPixels", 0) or 0)
            h = int(getattr(d, "heightPixels", 0) or 0)
            if w > 0 and h > 0:
                return w, h
        except Exception as e:
            log(f"  Device.display() 取值失败（第 {attempt} 次）: {e}")
        if attempt == 1:
            time.sleep(0.2)
    log(f"  ⚠️ 未能读取真实屏幕尺寸，回退默认 {SCREEN_W}x{SCREEN_H}，坐标可能偏移，请检查 AScript 授权/悬浮窗")
    return SCREEN_W, SCREEN_H


def safe_click(x, y, desc="", sleep_after=0.6, jitter=None, bound_rect=None) -> bool:
    """安全点击：边界校验 + 边缘钳位 + 可选防机械点击微抖动 + 日志 + 异常捕获"""
    try:
        ix = int(x)
        iy = int(y)
        if ix < 0 or iy < 0 or ix > SCREEN_W or iy > SCREEN_H:
            log(f"  ⚠️ 拦截越界点击 [{desc}] -> ({ix}, {iy})，屏幕范围 {SCREEN_W}x{SCREEN_H}")
            return False
        if ix == SCREEN_W and SCREEN_W > 0:
            ix = SCREEN_W - 1
        if iy == SCREEN_H and SCREEN_H > 0:
            iy = SCREEN_H - 1

        j = CLICK_JITTER_PX if jitter is None else int(jitter)
        if j > 0 and SCREEN_W > 1 and SCREEN_H > 1:
            ix += random.randint(-j, j)
            iy += random.randint(-j, j)
            if bound_rect and len(bound_rect) == 4:
                ix = max(int(bound_rect[0]), min(int(bound_rect[2]), ix))
                iy = max(int(bound_rect[1]), min(int(bound_rect[3]), iy))
            ix = max(0, min(SCREEN_W - 1, ix))
            iy = max(0, min(SCREEN_H - 1, iy))

        log(f"点击 [{desc}] -> ({ix}, {iy})")
        action.click(ix, iy)
        if sleep_after > 0:
            time.sleep(sleep_after)
        return True
    except Exception as e:
        log(f"点击失败 [{desc}]: {e}")
        return False


def _node_bounds(node):
    """从控件节点上取边界 [l, t, r, b]，兼容 AScript Rect(x1/y1/x2/y2) 与 Android Rect"""
    if node is None:
        return None
    for attr in ("bounds", "rect", "frame", "getBounds"):
        try:
            b = getattr(node, attr, None)
            if b is None:
                continue
            if callable(b):
                b = b()
            parsed = _parse_rect(b)
            if parsed:
                return parsed
        except Exception:
            continue
    return None


def _make_selector():
    """构造绑定 SELECTOR_MODE 的 Selector（兼容不接受 mode 参数的精简 Mock）"""
    try:
        return Selector(mode=SELECTOR_MODE)
    except TypeError:
        return Selector()


def _selector_find(text, rect=None, by="text"):
    """
    仅使用无障碍控件树按 text/desc 查找节点（15ms 级），并严格过滤 rect 范围。
    返回 dict 或 None。
    """
    try:
        sel = _make_selector()
        builder = getattr(sel, by, None)
        if not callable(builder):
            return None
        query = builder(text)
        nodes = None
        find_all_fn = getattr(query, "find_all", None)
        if callable(find_all_fn):
            nodes = find_all_fn()
        if nodes is None:
            find_fn = getattr(query, "find", None)
            if callable(find_fn):
                single = find_fn()
                nodes = [single] if single is not None else []
        if not nodes:
            return None
        for node in nodes:
            b = _node_bounds(node)
            if not b:
                continue
            cx = (b[0] + b[2]) // 2
            cy = (b[1] + b[3]) // 2
            if _in_rect(cx, cy, rect):
                return {
                    "text": text,
                    "center_x": cx,
                    "center_y": cy,
                    "rect": b,
                    "confidence": 1.0,
                    "source": "selector",
                    "node": node,
                }
    except Exception:
        pass
    return None


def ocr_find(text, rect=None, confidence=0.1):
    """
    查找文字，返回 dict 或 None。
    1) 先试控件树 Selector（严格遵守 rect 过滤）
    2) 再试 OCR 带 rect 参数（仅当该调用抛异常或后端忽略 rect 返回区外坐标时才回退全屏 OCR，避免双倍耗时）
    """
    sel_hit = _selector_find(text, rect=rect, by="text")
    if sel_hit:
        return sel_hit

    need_full_fallback = rect is None
    if rect:
        try:
            r = Ocr.find(text, rect=rect, confidence=confidence)
            parsed = _extract_ocr_item(r)
            if parsed:
                txt, cx, cy = parsed
                if _in_rect(cx, cy, rect):
                    return {"text": txt, "center_x": cx, "center_y": cy,
                            "confidence": confidence, "source": "ocr"}
                # 后端忽略了 rect 返回了区外坐标 → 触发全屏兜底以寻找区外/区内候选
                need_full_fallback = True
            elif r is not None:
                need_full_fallback = True
        except Exception:
            need_full_fallback = True

    if not need_full_fallback:
        return None

    try:
        r = Ocr.find(text, confidence=confidence)
        parsed = _extract_ocr_item(r)
        if parsed:
            txt, cx, cy = parsed
            if _in_rect(cx, cy, rect):
                return {"text": txt, "center_x": cx, "center_y": cy,
                        "confidence": confidence, "source": "ocr"}
    except Exception as e:
        log(f"  OCR 查找 '{text}' 异常: {e}")
    return None


def ocr_exists(text, rect=None, confidence=0.1) -> bool:
    """判断文字是否存在"""
    return ocr_find(text, rect=rect, confidence=confidence) is not None


def scan_screen_texts():
    """
    一次全屏 OCR，返回 [(text, cx, cy), ...]。
    比反复调用 Ocr.find 快一个数量级（单次 paddle ~0.8s / mlkit ~0.4s）。
    自动兼容 dict 与 OcrText 两种返回结构。
    """
    return [(it["text"], it["center_x"], it["center_y"]) for it in scan_screen_ocr_items()]


def _item_rect(item):
    """从单条 OCR 结果提取原始矩形（若有），供限位抖动使用。"""
    if isinstance(item, dict):
        raw = item.get("rect") if item.get("rect") is not None else item.get("bounds")
    else:
        raw = getattr(item, "rect", None)
        if raw is None:
            raw = getattr(item, "bounds", None)
    return _parse_rect(raw)


def scan_screen_ocr_items():
    """一次全屏 OCR，返回 [{'text','center_x','center_y','rect'}, ...]，保留矩形信息。"""
    try:
        items = Ocr.find_all()
        if not items:
            return []
        out = []
        for it in items:
            parsed = _extract_ocr_item(it)
            if parsed:
                txt, cx, cy = parsed
                out.append({"text": txt, "center_x": cx, "center_y": cy, "rect": _item_rect(it)})
        return out
    except Exception as e:
        log(f"  全屏 OCR 异常: {e}")
        return []


def _find_in_texts(texts, keywords, rect=None, exclude=None):
    """在 scan_screen_texts() 结果中按优先级在内存里匹配关键词（零额外 OCR 开销）"""
    if not texts:
        return None
    for kw in keywords:
        for t, x, y in texts:
            if kw not in t:
                continue
            if exclude and any(ex in t for ex in exclude):
                continue
            if not _in_rect(x, y, rect):
                continue
            return (t, x, y)
    return None


def _normalize_entry_text(text):
    """归一化 OCR 文本：去空格、全角数字/字母转半角，降低版式变化影响。"""
    s = str(text or "").strip()
    if not s:
        return ""
    trans = str.maketrans({
        "　": "", " ": "", "\t": "", "\n": "", "\r": "",
        "０": "0", "１": "1", "２": "2", "３": "3", "４": "4",
        "５": "5", "６": "6", "７": "7", "８": "8", "９": "9",
    })
    return s.translate(trans)


def _match_entry_text(text, keywords=None, exclude_keywords=None, exclude_regexes=None):
    """
    判断一段 OCR 文本是否为广告入口文案。
    - 先排除会员推销/额度用尽/下载类文案（「免费听30天」等不会误当入口）
    - 再用 ENTRY_KEYWORDS 按优先级匹配；独立「免」字只认极短文本，避免误点
    """
    norm = _normalize_entry_text(text)
    if not norm:
        return False
    for ex in (ENTRY_EXCLUDE_KEYWORDS if exclude_keywords is None else exclude_keywords):
        if ex in norm:
            return False
    for pat in (_ENTRY_EXCLUDE_RES if exclude_regexes is None else exclude_regexes):
        if pat.search(norm):
            return False
    for kw in (ENTRY_KEYWORDS if keywords is None else keywords):
        kwn = _normalize_entry_text(kw)
        if kwn == "免":
            if norm in ("免", "免字"):
                return True
        elif kwn and kwn in norm:
            return True
    return False


def _entry_region_rects():
    """把 ENTRY_SEARCH_REGIONS 的相对比例转成像素矩形。"""
    rects = []
    for region in ENTRY_SEARCH_REGIONS:
        if not region or len(region) != 4:
            continue
        x1, y1, x2, y2 = [float(v) for v in region]
        rects.append([
            int(SCREEN_W * x1), int(SCREEN_H * y1),
            int(SCREEN_W * x2), int(SCREEN_H * y2),
        ])
    return rects


def discover_ad_entry(texts=None, ocr_items=None, stats=None):
    """
    动态发现广告入口（抗 App 改版的核心）：
      1) 无障碍控件树 text/desc 按 ENTRY_KEYWORDS 在 ENTRY_SEARCH_REGIONS 内查找（毫秒级）
      2) 一次全屏 OCR（复用 scan_screen_ocr_items），按关键词优先级与区域优先级命中
      3) 允许 ENTRY_FULLSCREEN_FALLBACK 时放宽到全屏（仍受 ENTRY_EXCLUDE_* 排除）
    返回 {'text','center_x','center_y','rect','source','ratio'} 或 None。
    """
    if not DYNAMIC_ENTRY_ENABLED:
        return None
    rects = _entry_region_rects()

    # 1) 控件树优先（text 与 desc 都试）
    for rect in rects:
        for by in ("text", "desc"):
            for kw in ENTRY_KEYWORDS:
                if _normalize_entry_text(kw) == "免" and by == "desc":
                    continue  # 独字 desc 过于宽泛，容易误点
                hit = _selector_find(kw, rect=rect, by=by)
                if hit and _match_entry_text(hit.get("text", kw)):
                    cx, cy = hit["center_x"], hit["center_y"]
                    if _in_rect(cx, cy, rect):
                        return {
                            "text": hit.get("text", kw), "center_x": cx, "center_y": cy,
                            "rect": hit.get("rect"), "source": "selector",
                            "ratio": (cx / float(SCREEN_W), cy / float(SCREEN_H)),
                        }

    # 2) OCR 单次全屏扫描，内存匹配
    if ocr_items is None:
        ocr_items = scan_screen_ocr_items() if texts is None else [
            {"text": t, "center_x": x, "center_y": y, "rect": None} for t, x, y in texts
        ]
    if not ocr_items:
        return None
    ordered = sorted(ocr_items, key=lambda it: next(
        (i for i, kw in enumerate(ENTRY_KEYWORDS) if _normalize_entry_text(kw) in _normalize_entry_text(it["text"])),
        len(ENTRY_KEYWORDS),
    ))
    for rect in rects:
        for it in ordered:
            if not _match_entry_text(it["text"]):
                continue
            if not _in_rect(it["center_x"], it["center_y"], rect):
                continue
            return {
                "text": it["text"], "center_x": it["center_x"], "center_y": it["center_y"],
                "rect": it.get("rect"), "source": "ocr",
                "ratio": (it["center_x"] / float(SCREEN_W), it["center_y"] / float(SCREEN_H)),
            }

    if ENTRY_FULLSCREEN_FALLBACK:
        for it in ordered:
            if not _match_entry_text(it["text"]):
                continue
            cx, cy = it["center_x"], it["center_y"]
            if 0 <= cx <= SCREEN_W and 0 <= cy <= SCREEN_H:
                return {
                    "text": it["text"], "center_x": cx, "center_y": cy,
                    "rect": it.get("rect"), "source": "ocr-fullscreen",
                    "ratio": (cx / float(SCREEN_W), cy / float(SCREEN_H)),
                }
    return None


def is_quota_exhausted(texts, require_home=False):
    """
    通用额度耗尽判断：
      1) 无条件硬特征（「今日已领完」等）
      2) 首页上的会员推销式特征（「免费听30天」/「免费听7天」或 SVIP/开通会员 + 入口消失）
      require_home=True 时只走第 2 类；避免广告创意里的推销文案误判
    """
    if not texts:
        return False
    joined = " | ".join(t for t, _, _ in texts)
    if not require_home and any(kw in joined for kw in QUOTA_EXHAUSTED_KEYWORDS):
        return True
    on_home = is_on_home_page(texts)
    if not on_home:
        return False
    # 首页入口区域内出现「免费听30天 / 免费听7天」等会员推销式文案，且动态发现不认为它是可点入口
    rects = _entry_region_rects()
    promo_hit = any(
        rx.search(_normalize_entry_text(t)) and any(_in_rect(x, y, rect) for rect in rects)
        for t, x, y in texts
        for rx in _QUOTA_PROMO_RES
    )
    if not promo_hit:
        return False
    return discover_ad_entry(texts=texts) is None


def _handle_download_popup(texts):
    """广告中的下载安装弹窗：点「放弃下载/取消下载」，绝不点「立即下载」。"""
    joined = " | ".join(t for t, _, _ in texts)
    if not any(h in joined for h in DOWNLOAD_POPUP_HINTS):
        return False
    hit = _find_in_texts(texts, DOWNLOAD_POPUP_EXIT_KEYWORDS)
    if hit:
        t, x, y = hit
        log(f"  ⚠️  下载安装弹窗 → 点击 '{t}' @ ({x}, {y})")
        return safe_click(x, y, f"放弃下载({t})", sleep_after=1.5)
    return False


def get_app_version():
    """尽力读取汽水音乐版本名，供改版漂移排查（不支持 shell 时返回空串）。"""
    if not APP_VERSION_ALERT:
        return ""
    try:
        shell_fn = getattr(system, "shell", None)
        if callable(shell_fn):
            out = shell_fn(f"dumpsys package {APP_PACKAGE} | grep versionName")
            if isinstance(out, str) and out.strip():
                return out.strip().splitlines()[0].strip()
    except Exception:
        pass
    return ""


def _log_ui_drift_hint(texts, reason):
    """连续空跑时输出可操作排查提示与 OCR 样本，避免无声卡死。"""
    log(f"  ⚠️  UI 漂移告警：{reason}")
    log("     若汽水音乐已更新，请检查 config.py 的 ENTRY_KEYWORDS / ENTRY_SEARCH_REGIONS / QUOTA_* 配置，")
    log("     或重新校准 MIAN_PRESETS；也可在 AScript 日志中查看实际 OCR 文本。")
    sample = " | ".join(t for t, _, _ in (texts or [])[:12])
    if sample:
        log(f"     最近 OCR 样本: {sample}")


def init_regions():
    """初始化屏幕尺寸"""
    global SCREEN_W, SCREEN_H
    SCREEN_W, SCREEN_H = get_screen_size()
    log(f"屏幕尺寸: {SCREEN_W} x {SCREEN_H}")


def get_foreground_app() -> str:
    """安全获取当前前台应用包名"""
    try:
        return str(system.get_foreground_app() or "").strip()
    except Exception:
        return ""


def ensure_in_app() -> bool:
    """
    前台防劫持检查：防止点击广告跳转至应用商店 / 浏览器 / 第三方落地页。
    若检测到离开汽水音乐（且非系统授权弹窗），立即拉回 App 并返回 True（表示执行了拉回动作）。
    """
    fg = get_foreground_app()
    if not fg:
        return False
    if APP_PACKAGE in fg:
        return False
    if any(pkg in fg for pkg in SAFE_SYSTEM_PACKAGES):
        return False
    log(f"  ⚠️ 检测到前台跳转劫持（当前应用: {fg}），正在切回汽水音乐...")
    try:
        system.open(APP_PACKAGE)
        time.sleep(2.0)
        return True
    except Exception as e:
        log(f"  拉回汽水音乐失败: {e}")
        return False


# ============== 阶段一：启动 App ==============

def launch_app() -> bool:
    """启动汽水音乐 App（安卓用 system.open 传包名）"""
    log("=" * 50)
    log("阶段一：启动汽水音乐 App")
    try:
        system.open(APP_PACKAGE)
        log("App 启动指令已发送")
        time.sleep(2.5)
        fg = get_foreground_app()
        if fg:
            log(f"当前前台应用: {fg}")
        return True
    except Exception as e:
        log(f"启动 App 异常: {e}")
        return False


def click_mian_button(x_ratio=None, y_ratio=None, label="免字按钮") -> bool:
    """
    按屏幕比例坐标点击广告入口（动态发现失败时的兜底路径）。
    默认使用 MIAN_X_RATIO / MIAN_Y_RATIO；函数名与默认 label 保持不变以兼容既有测试。
    """
    rx = MIAN_X_RATIO if x_ratio is None else float(x_ratio)
    ry = MIAN_Y_RATIO if y_ratio is None else float(y_ratio)
    x = int(SCREEN_W * rx)
    y = int(SCREEN_H * ry)
    log(f"点击'{label}'（比例坐标 {rx:.3f}, {ry:.3f}）-> ({x}, {y})")
    return safe_click(x, y, label)


def enter_ad_from_home(verify=True) -> bool:
    """
    从首页进入广告（三级策略，抗 App 改版）：
      1) 动态发现：无障碍控件树 / OCR 找「免费听」「免」等入口文字，命中即点文字中心，
         生效后自动晋升为本次运行主入口（比例坐标）
      2) 主坐标预设：MIAN_X_RATIO / MIAN_Y_RATIO
      3) 多位置回退：MIAN_FALLBACK_RATIOS（如华为播放页右侧、红米右下角）
    """
    global MIAN_X_RATIO, MIAN_Y_RATIO
    if DYNAMIC_ENTRY_ENABLED:
        entry = discover_ad_entry()
        if entry:
            rx, ry = entry["ratio"]
            log(
                f"  🔍 动态发现广告入口 '{entry['text']}'（{entry['source']}）"
                f"@ ({entry['center_x']}, {entry['center_y']}) 比例 ({rx:.3f}, {ry:.3f})"
            )
            if safe_click(entry["center_x"], entry["center_y"], f"动态入口({entry['text']})", bound_rect=entry.get("rect")):
                if not verify or not AUTO_TRY_MIAN_FALLBACK:
                    return True
                time.sleep(1.8)
                if not is_on_home_page():
                    MIAN_X_RATIO, MIAN_Y_RATIO = rx, ry
                    log(f"  💡 动态入口已生效！已自动切换主入口为 ({rx:.3f}, {ry:.3f})")
                    return True
                log("  ⚠️  动态入口点击后仍停留在首页，回退坐标预设")
        else:
            log("  🔍 未动态发现广告入口文字，回退坐标预设")

    if not click_mian_button():
        return False
    if not verify or not AUTO_TRY_MIAN_FALLBACK or not MIAN_FALLBACK_RATIOS:
        return True

    time.sleep(1.8)
    if not is_on_home_page():
        return True

    for idx, pair in enumerate(MIAN_FALLBACK_RATIOS, start=1):
        if not pair or len(pair) != 2:
            continue
        fx, fy = float(pair[0]), float(pair[1])
        if abs(fx - float(MIAN_X_RATIO)) <= 0.02 and abs(fy - float(MIAN_Y_RATIO)) <= 0.02:
            continue
        log(f"  ⚠️ 主入口点击后仍在首页，尝试备选入口 #{idx} ({fx:.3f}, {fy:.3f})")
        click_mian_button(x_ratio=fx, y_ratio=fy, label=f"备选免字入口#{idx}")
        time.sleep(1.8)
        if not is_on_home_page():
            MIAN_X_RATIO, MIAN_Y_RATIO = fx, fy
            log(f"  💡 备选入口 ({fx:.3f}, {fy:.3f}) 已生效！已自动切换为本次运行主入口，建议同步更新 config.py。")
            return True
    return False


# ============== 阶段二：开屏广告 & 弹窗清理 ==============

def skip_splash_ad(timeout=5) -> bool:
    """
    跳过开屏广告（右上角区域轮询）。
    优先用控件树快速命中，单次全屏 OCR 兜底；若已出现首页锚点则立即提前结束，避免白等。
    """
    log("阶段二：检测并跳过开屏广告")
    rect_skip = [int(SCREEN_W * 0.60), 0, SCREEN_W, int(SCREEN_H * 0.22)]
    deadline = time.time() + timeout
    scan = 0
    while time.time() < deadline:
        scan += 1
        # 1) 控件树优先检测右上角跳过控件（毫秒级）
        for kw in SPLASH_SKIP_KEYWORDS:
            sel_hit = _selector_find(kw, rect=rect_skip, by="text") or _selector_find(kw, rect=rect_skip, by="desc")
            if sel_hit:
                log(f"  [扫描#{scan} Selector] 命中开屏跳过: '{sel_hit.get('text')}'")
                safe_click(
                    sel_hit["center_x"],
                    sel_hit["center_y"],
                    "跳过开屏广告",
                    bound_rect=sel_hit.get("rect"),
                )
                return True

        # 2) 单次全屏 OCR：同时检测开屏跳过与首页就绪（已进首页则直接短路退出）
        texts = scan_screen_texts()
        hit = _find_in_texts(texts, SPLASH_SKIP_KEYWORDS, rect=rect_skip)
        if hit:
            t, cx, cy = hit
            log(f"  [扫描#{scan} OCR] 命中开屏跳过: '{t}'")
            safe_click(cx, cy, "跳过开屏广告")
            return True
        if is_on_home_page(texts):
            log(f"  [扫描#{scan}] 已直接进入首页，无需等待开屏超时")
            return False
        time.sleep(0.3)
    log(f"  扫描结束（{scan} 次），未检测到开屏广告")
    return False


def dismiss_popups(max_rounds=3) -> int:
    """
    清理各类弹窗（会员续费 / 看视频领时长 等）。
    每轮只做一次 scan_screen_texts() 全屏扫描，在内存中同时检查弹窗与关闭按钮，效率提升约 14 倍。
    """
    log("阶段二B：清理弹窗")
    closed = 0
    for _ in range(max_rounds):
        texts = scan_screen_texts()
        if not texts:
            break
        hit_kw = None
        for kw in POPUP_KEYWORDS:
            if any(kw in t for t, _, _ in texts):
                hit_kw = kw
                break
        if not hit_kw:
            break
        log(f"  检测到弹窗关键词: '{hit_kw}'")

        close_hit = _find_in_texts(texts, CLOSE_KEYWORDS)
        if close_hit:
            ck, cx, cy = close_hit
            if safe_click(cx, cy, f"关闭弹窗({ck})"):
                closed += 1
                time.sleep(1.0)
                continue

        # OCR 未识别出文字关闭按钮时，尝试无障碍 desc 图标按钮（如 × 图标）
        desc_hit = _selector_find("关闭", by="desc") or _selector_find("取消", by="desc")
        if desc_hit:
            if safe_click(
                desc_hit["center_x"],
                desc_hit["center_y"],
                "关闭弹窗(控件desc)",
                bound_rect=desc_hit.get("rect"),
            ):
                closed += 1
                time.sleep(1.0)
                continue

        log("  未找到关闭按钮，按返回键兜底关闭弹窗")
        try:
            action.Key.back()
            closed += 1
        except Exception as e:
            log(f"  返回键关闭弹窗异常: {e}")
            break
        time.sleep(1.0)
    log(f"  弹窗清理完成，共处理 {closed} 个")
    return closed


# ============== 首页状态判断与恢复 ==============

def is_on_home_page(texts=None) -> bool:
    """
    判断当前是否停留在汽水音乐首页（支持复用已有 scan_screen_texts 结果）。
    严防广告正文里的「发现好物」「汽水音乐」误判：
      - 顶部栏 (y < 25%) 匹配 HOME_TOP_ANCHORS（如「模式探索」）
      - 底部导航栏 (y > 84%) 精确匹配短标签 HOME_BOTTOM_TABS（如「发现」「音乐」「我的」）
    """
    top_rect = [0, 0, SCREEN_W, int(SCREEN_H * 0.25)]
    bottom_rect = [0, int(SCREEN_H * 0.84), SCREEN_W, SCREEN_H]

    for kw in HOME_TOP_ANCHORS:
        if _selector_find(kw, rect=top_rect, by="text"):
            return True
    for kw in ("发现", "音乐"):
        if _selector_find(kw, rect=bottom_rect, by="text"):
            return True

    if texts is None:
        texts = scan_screen_texts()
    if _find_in_texts(texts, HOME_TOP_ANCHORS, rect=top_rect) is not None:
        return True
    for t, x, y in (texts or []):
        if t.strip() in HOME_BOTTOM_TABS and _in_rect(x, y, bottom_rect):
            return True
    return False


def ensure_home_page(max_rounds=3) -> bool:
    """确保停在汽水音乐首页：先拦截外跳劫持，再尝试清弹窗与返回键退出"""
    ensure_in_app()
    for i in range(max_rounds):
        texts = scan_screen_texts()
        if is_on_home_page(texts):
            log("  已在首页")
            return True
        if any(kw in t for t, _, _ in texts for kw in POPUP_KEYWORDS):
            if dismiss_popups(max_rounds=1) > 0:
                continue
        log(f"  未在首页，按返回键（{i + 1}/{max_rounds}）")
        try:
            action.Key.back()
        except Exception as e:
            log(f"  返回键异常: {e}")
            break
        time.sleep(1.5)
    return is_on_home_page()


# ============== 阶段四：等待广告倒计时结束 ==============

def _is_short_drama_retention(joined: str) -> bool:
    """
    识别"短剧/视频广告中途挽留弹窗"（例如"再看05秒继续解锁 / 继续观看 / 坚持退出"），
    防止被直播拦截逻辑误触发而点中"坚持退出"导致放弃奖励。
    """
    has_continue = any(kw in joined for kw in CONTINUE_WATCHING_KEYWORDS)
    has_retention_pattern = any(rx.search(joined) for rx in _RETENTION_RES)
    if has_continue and "直播" not in joined and "互动" not in joined:
        return True
    if "坚持退出" in joined and (has_continue or has_retention_pattern or "再看" in joined or "免费听" in joined):
        return True
    return False


def _is_live_prompt(joined: str) -> bool:
    """判断是否为进直播间前的互动挽留弹窗"""
    if not any(kw in joined for kw in LIVE_PROMPT_HINTS):
        return False
    return not _is_short_drama_retention(joined)


def handle_live_prompt(texts) -> bool:
    """
    处理"继续互动 / 退出"弹窗（进直播间之前的拦截点）。
    只点退出类按钮，绝不点击含"继续 / 进入 / 坚持 / 放弃"的按钮。
    """
    hit = _find_in_texts(texts, LIVE_EXIT_BUTTONS, exclude=("继续", "进入", "坚持", "放弃"))
    if hit:
        t, x, y = hit
        log(f"    ⚠️  直播互动弹窗 → 点击退出 '{t}' @ ({x}, {y})")
        safe_click(x, y, f"退出直播广告({t})", sleep_after=1.5)
        return True

    log("    未找到退出按钮，按返回键兜底")
    try:
        action.Key.back()
        time.sleep(1.2)
        return True
    except Exception as e:
        log(f"    返回键异常: {e}")
    return False


def _close_top_overlay(texts, top_y_ratio, desc_prefix, label, include_exit=True) -> bool:
    """
    通用顶部浮层关闭（直播间 / 广告落地页共用）：
      1) 无障碍顶部关闭/退出 desc 控件（含 bound_rect 限位抖动）
      2) 顶部 OCR 文字/符号（排除含「坚持 / 放弃」的挽留陷阱）
      3) 右上角单个 X/x
      4) 返回键兜底
    """
    top_rect = [0, 0, SCREEN_W, int(SCREEN_H * top_y_ratio)]
    for desc in ("关闭", "退出"):
        sel_hit = _selector_find(desc, rect=top_rect, by="desc")
        if sel_hit:
            log(f"  ⚠️  {label} → 点击顶部控件[{desc}] @ ({sel_hit['center_x']}, {sel_hit['center_y']})")
            safe_click(
                sel_hit["center_x"],
                sel_hit["center_y"],
                f"{desc_prefix}(desc:{desc})",
                sleep_after=1.5,
                bound_rect=sel_hit.get("rect"),
            )
            return True

    ocr_kws = ("关闭", "退出", "×", "✕", "✖") if include_exit else ("关闭", "×", "✕", "✖")
    hit = _find_in_texts(texts, ocr_kws, rect=top_rect, exclude=("坚持", "放弃"))
    if hit:
        t, x, y = hit
        log(f"  ⚠️  {label} → 点击顶部 '{t}' @ ({x}, {y})")
        safe_click(x, y, f"{desc_prefix}({t})", sleep_after=1.5)
        return True

    top_right_rect = [int(SCREEN_W * 0.78), 0, SCREEN_W, int(SCREEN_H * min(top_y_ratio, 0.20))]
    for t, x, y in (texts or []):
        if t.strip() in ("X", "x") and _in_rect(x, y, top_right_rect):
            log(f"  ⚠️  {label} → 点击右上角 '{t}' @ ({x}, {y})")
            safe_click(x, y, f"{desc_prefix}(X)", sleep_after=1.5)
            return True

    log(f"  {label}未识别到关闭按钮，按返回键兜底")
    try:
        action.Key.back()
        time.sleep(1.5)
        return True
    except Exception as e:
        log(f"  返回键{desc_prefix}异常: {e}")
    return False


def handle_live_room(texts) -> bool:
    """
    处理已进入直播间的情况：直播间不算广告时长，必须立即退出。
    优先级：1) 顶部关闭/退出无障碍控件 → 2) 顶部关闭文字/符号 → 3) 右上角 X → 4) 返回键兜底。
    """
    return _close_top_overlay(texts, top_y_ratio=0.20, desc_prefix="关闭直播间", label="已在直播间")


def check_and_click_continue_watching(texts=None) -> bool:
    """
    检测并点击屏幕中间的"继续观看 / 继续看视频 / 继续看广告"。
    注意：
      - 严格限定中间区域（y: 25%~68%），绝不点底部的广告下载按钮
      - 排除包含"直播 / 互动"的按钮（点了会进直播间）
    """
    if texts is None:
        texts = scan_screen_texts()
    center_rect = [0, int(SCREEN_H * 0.25), SCREEN_W, int(SCREEN_H * 0.68)]
    for t, x, y in texts:
        if not any(kw in t for kw in CONTINUE_WATCHING_KEYWORDS):
            continue
        if "直播" in t or "互动" in t:
            log(f"  跳过 '{t}'（直播相关，点了会进直播间）")
            continue
        if not _in_rect(x, y, center_rect):
            continue
        log(f"  命中中间区'{t}' → 点击恢复广告")
        if safe_click(x, y, "继续观看(中间区)", sleep_after=2.5):
            return True
    return False


def _find_progress_unlock_button(texts):
    """
    识别领奖进度弹窗里的「解锁第N天畅听 / 立即解锁 第3天畅听」按钮（华为等版本常见变体）。
    严格排除倒计时/挽留标题（「再看28秒继续解锁」）与负面按钮（「坚持退出 / 放弃」），限定下半屏 y >= 45%。
    """
    if not texts:
        return None
    joined = " | ".join(t for t, _, _ in texts)
    if not any(h in joined for h in ("畅听", "再看", "解锁")):
        return None
    min_y = int(SCREEN_H * 0.45)
    for t, x, y in texts:
        if "解锁" not in t:
            continue
        if y < min_y:
            continue
        if "秒" in t or "继续解锁" in t or "坚持" in t or "放弃" in t:
            continue
        return (t, x, y)
    return None


def _is_ad_landing_page(joined: str) -> bool:
    """
    判断是否为 App 内部广告落地页（会员推销页等）。
    安全前提：当前没有进行中的倒计时（不含「秒后/s后」），且没有「继续观看」挽留按钮。
    """
    if not joined:
        return False
    if "秒后" in joined or "s后" in joined.lower() or any(kw in joined for kw in CONTINUE_WATCHING_KEYWORDS):
        return False
    joined_upper = joined.upper()
    return any(hint.upper() in joined_upper for hint in AD_LANDING_HINTS)


def handle_ad_landing_page(texts, desc_prefix="关闭落地页") -> bool:
    """
    关闭 App 内广告落地页：
      1) 无障碍顶部关闭/退出 desc 控件（y < 22%）
      2) 顶部 OCR 文字/符号（关闭 / 退出 / × / ✕ / ✖）
      3) 右上角单个 X/x
      4) 返回键兜底
    """
    return _close_top_overlay(texts, top_y_ratio=0.22, desc_prefix=desc_prefix, label="广告落地页")


def wait_ad_countdown(timeout=AD_COUNTDOWN_TIMEOUT, stats=None):
    """
    等待广告倒计时结束，顶部区域出现"领取成功"。
    返回 (status, pos)：
      - ("ready", (cx, cy))         -> 顶部出现"领取成功"（携带坐标供阶段五直接点击）
      - ("quota_exhausted", None)   -> 检测到当日额度已领完
      - ("on_home", None)           -> 全自动模式下连续检测到停留在首页，提前结束等待重试
      - ("timeout", None)           -> 超时或倒计时卡死未检测到广告结束
    """
    log("阶段四：等待广告倒计时结束")
    start_ts = time.time()
    deadline = start_ts + timeout
    hard_deadline = start_ts + max(timeout, MAX_AD_TIMEOUT)
    checks = 0
    last_sec = -1
    last_sec_change_ts = start_ts
    consecutive_live_exits = 0
    consecutive_home = 0

    top_reward_rect = [0, 0, SCREEN_W, int(SCREEN_H * 0.25)]
    top_countdown_rect = [0, 0, SCREEN_W, int(SCREEN_H * 0.18)]

    while time.time() < deadline:
        checks += 1

        # 每 3 轮检测一次前台应用，防止广告误触跳去应用商店/浏览器
        if checks % 3 == 0:
            if ensure_in_app():
                if stats is not None:
                    stats["hijacks"] = stats.get("hijacks", 0) + 1
                consecutive_live_exits = 0
                consecutive_home = 0
                continue

        texts = scan_screen_texts()
        if not texts:
            consecutive_home = 0
            time.sleep(0.5)
            continue

        # 1) 最高优先：顶部状态栏出现"领取成功"（限定顶部 y<25%，屏蔽广告底部假文案）
        reward_hit = _find_in_texts(texts, ("领取成功",), rect=top_reward_rect)
        if reward_hit:
            _, rx, ry = reward_hit
            log(f"  检测到顶部'领取成功' @ ({rx}, {ry})（轮询 {checks} 次）")
            return ("ready", (rx, ry))

        joined = " | ".join(t for t, _, _ in texts)

        # 2) 当日额度已用完，提前优雅退出
        if is_quota_exhausted(texts):
            log("  ⚠️  检测到当日广告额度已领完，准备退出")
            return ("quota_exhausted", None)

        # 2B) 下载安装弹窗 → 点「放弃下载」，避免误装广告 App
        if _handle_download_popup(texts):
            last_sec_change_ts = time.time()
            consecutive_home = 0
            continue

        # 3) 领奖进度弹窗挡住画面（如「解锁第4天畅听」），点击按钮继续
        unlock_hit = _find_progress_unlock_button(texts)
        if unlock_hit:
            ut, ux, uy = unlock_hit
            log(f"  ⚠️  识别到领奖进度弹窗 → 点击 '{ut}' @ ({ux}, {uy})")
            if safe_click(ux, uy, f"进度弹窗({ut})", sleep_after=2.0):
                if stats is not None:
                    stats["progress_unlocks"] = stats.get("progress_unlocks", 0) + 1
                last_sec_change_ts = time.time()
                consecutive_home = 0
                continue

        # 4) App 内部广告落地页挡住画面（无倒计时且无继续观看时安全关闭）
        if _is_ad_landing_page(joined):
            if stats is not None:
                stats["landing_closed"] = stats.get("landing_closed", 0) + 1
            if handle_ad_landing_page(texts, desc_prefix="等待阶段-关闭落地页"):
                last_sec_change_ts = time.time()
                consecutive_home = 0
                continue

        # 5) 直播互动弹窗（先排除短剧挽留弹窗）
        if _is_live_prompt(joined):
            log(f"  ⚠️  识别到直播互动弹窗（轮询 {checks} 次）")
            if stats is not None:
                stats["live_prompts"] = stats.get("live_prompts", 0) + 1
            if handle_live_prompt(texts):
                consecutive_home = 0
                continue

        # 6) 已在直播间（连续 3 次退出仍卡在直播间时强制切回汽水音乐）
        if any(kw in joined for kw in LIVE_ROOM_HINTS):
            consecutive_live_exits += 1
            consecutive_home = 0
            log(f"  ⚠️  识别到直播间界面（第 {consecutive_live_exits} 次 / 轮询 {checks} 次）")
            if stats is not None:
                stats["live_rooms"] = stats.get("live_rooms", 0) + 1
            if consecutive_live_exits >= 3:
                log("  ⚠️  连续 3 次退出直播间未生效，直接拉回汽水音乐")
                try:
                    system.open(APP_PACKAGE)
                    time.sleep(2.5)
                except Exception as e:
                    log(f"  拉回 App 异常: {e}")
                consecutive_live_exits = 0
                continue
            if handle_live_room(texts):
                continue

        # 7) 完整解析多位倒计时数字并动态顺延等待窗口；若连续停滞超阈值则提前放弃本轮
        countdown_item = None
        for t, x, y in texts:
            if not _in_rect(x, y, top_countdown_rect):
                continue
            if any(ck in t for ck in COUNTDOWN_KEYWORDS):
                countdown_item = t
                break
            if ("秒后" in t or "s后" in t.lower()) and "进入" not in t and countdown_item is None:
                countdown_item = t
        if countdown_item:
            m = _COUNTDOWN_RE.search(countdown_item)
            if m:
                sec = int(m.group(1))
                now = time.time()
                consecutive_home = 0
                if sec != last_sec:
                    log(f"  广告倒计时中... {countdown_item}")
                    last_sec = sec
                    last_sec_change_ts = now
                    deadline = min(hard_deadline, max(deadline, now + sec + 15))
                    consecutive_live_exits = 0
                elif COUNTDOWN_STALL_TIMEOUT > 0 and (now - last_sec_change_ts) >= COUNTDOWN_STALL_TIMEOUT:
                    log(f"  ⚠️  倒计时停滞在 {sec}s 已超 {COUNTDOWN_STALL_TIMEOUT}s，提前结束本轮等待")
                    return ("timeout", None)

        # 8) 短剧/视频中途挽留或意外暂停 → 点击"继续观看"
        if check_and_click_continue_watching(texts):
            consecutive_live_exits = 0
            consecutive_home = 0
            last_sec_change_ts = time.time()
            continue

        # 9) 全自动模式下若连续两次确认停在首页且未进过倒计时，避免空等满 65s
        if AUTO_CLICK_MIAN and last_sec == -1 and is_on_home_page(texts):
            consecutive_home += 1
            if consecutive_home >= 2:
                log("  ⚠️  连续检测到仍停留在首页（广告入口点击可能未触发广告），提前结束等待并重试")
                return ("on_home", None)
        else:
            consecutive_home = 0

        time.sleep(0.6)

    log(f"  等待超时（{int(time.time() - start_ts)}s），顶部'领取成功'未出现")
    return ("timeout", None)


# ============== 阶段五：领取奖励 ==============

def claim_reward(reward_pos=None) -> str:
    """
    两步领取（实测汽水音乐安卓版流程）：
      步骤1：点击顶部「领取成功」（优先复用阶段四坐标，省去重复找字）
      步骤2：弹窗出现「领取奖励」→ 点击进入下一轮；或已直接回首页自动到账
    返回值："claimed" | "quota_exhausted" | "failed"
    """
    log("阶段五：领取奖励")
    top_reward_rect = [0, 0, SCREEN_W, int(SCREEN_H * 0.25)]
    step2_rect = [0, int(SCREEN_H * 0.20), SCREEN_W, int(SCREEN_H * 0.85)]

    # 步骤1：点顶部「领取成功」
    ok1 = False
    if reward_pos and len(reward_pos) == 2 and reward_pos[1] < SCREEN_H * 0.25:
        ok1 = safe_click(reward_pos[0], reward_pos[1], "步骤1-领取成功")
    if not ok1:
        r = ocr_find("领取成功", rect=top_reward_rect)
        if r:
            ok1 = safe_click(r["center_x"], r["center_y"], "步骤1-领取成功")
    if not ok1:
        log("  步骤1失败：顶部未找到'领取成功'")
        return "failed"

    time.sleep(1.5)

    # 步骤2：最多轮询 3 次（每次仅 1 次全屏 OCR），兼顾弹出延迟、自动到账、前台劫持与额度用尽
    for attempt in range(3):
        if ensure_in_app():
            time.sleep(0.8)
            continue

        texts = scan_screen_texts()
        joined = " | ".join(t for t, _, _ in texts)

        if is_quota_exhausted(texts):
            log("  ⚠️  弹窗提示当日额度已领完")
            close_hit = _find_in_texts(texts, CLOSE_KEYWORDS)
            if close_hit:
                safe_click(close_hit[1], close_hit[2], f"关闭额度提示({close_hit[0]})")
            return "quota_exhausted"

        step2_hit = (
            _find_in_texts(texts, CLAIM_STEP2_KEYWORDS, rect=step2_rect)
            or _find_in_texts(texts, CLAIM_STEP2_KEYWORDS)
            or _find_progress_unlock_button(texts)
        )
        if step2_hit:
            kw, kx, ky = step2_hit
            if safe_click(kx, ky, f"步骤2-{kw}"):
                log("  ✅ 两步领取完成，自动进入下一轮")
                return "claimed"

        if is_on_home_page(texts):
            log("  ✅ 已回到首页（奖励已自动到账）")
            return "claimed"

        if _is_ad_landing_page(joined):
            log("  检测到步骤1后跳入广告落地页 → 安全关闭以防阻塞下一轮")
            handle_ad_landing_page(texts, desc_prefix="步骤2-关闭落地页")
            return "claimed"

        # 若首次尝试后顶部仍卡在"领取成功"，说明步骤 1 未触发有效点击，重试一次
        if attempt == 0:
            still_top = _find_in_texts(texts, ("领取成功",), rect=top_reward_rect)
            if still_top:
                log("  步骤1点击未生效，重试点一次'领取成功'")
                safe_click(still_top[1], still_top[2], "步骤1重试-领取成功")
        time.sleep(0.8)

    if ensure_in_app():
        log("  ⚠️  步骤1后发生前台跳转劫持，判定本轮领取失败（不误计为已到账）")
        return "failed"

    final_texts = scan_screen_texts()
    if _find_in_texts(final_texts, ("领取成功",), rect=top_reward_rect):
        log("  步骤1后仍停留在'领取成功'且未见奖励弹窗，判定本轮失败")
        return "failed"

    log("  步骤2未命中'领取奖励'按钮，但顶部状态已消除（视为已到账）")
    return "claimed"


# ============== 主流程 ==============

def restart_app(stats=None) -> bool:
    """
    重启汽水音乐 App 恢复异常状态：
      1) 先按 Home 键退回桌面打断卡死 Activity
      2) 若开启 ENABLE_COLD_RESTART_FALLBACK 则尝试 am force-stop（Root/Shizuku 可用）
      3) 重新拉起包名并清理开屏与弹窗
    """
    log("  尝试重启 App 恢复状态")
    try:
        try:
            action.Key.home()
            time.sleep(0.8)
        except Exception:
            pass
        if ENABLE_COLD_RESTART_FALLBACK:
            shell_fn = getattr(system, "shell", None)
            if callable(shell_fn):
                try:
                    shell_fn(f"am force-stop {APP_PACKAGE}")
                    time.sleep(0.8)
                except Exception:
                    pass
        system.open(APP_PACKAGE)
        if stats is not None:
            stats["restarts"] = stats.get("restarts", 0) + 1
        time.sleep(3.5)
        skip_splash_ad(timeout=4)
        dismiss_popups(max_rounds=2)
        return True
    except Exception as e:
        log(f"  重启异常: {e}")
        return False


def notify_summary(msg: str):
    """脚本退出时尝试调用 AScript Toast 提示汇总（不支持时静默忽略）"""
    if not SHOW_SUMMARY_TOAST:
        return
    toast_fn = getattr(system, "toast", None)
    if callable(toast_fn):
        try:
            toast_fn(msg)
        except Exception:
            pass


def _new_stats():
    """初始化单次运行统计字典"""
    return {
        "claimed": 0,
        "live_prompts": 0,
        "live_rooms": 0,
        "hijacks": 0,
        "restarts": 0,
        "progress_unlocks": 0,
        "landing_closed": 0,
    }


def run_ad_loop(stats=None) -> int:
    """核心广告领取循环"""
    if stats is None:
        stats = _new_stats()

    log("\n" + "#" * 60)
    log("🎯 进入核心广告领取循环")
    log("#" * 60)
    if AUTO_CLICK_MIAN:
        log("   🤖 全自动模式运行中，脚本将自动接管每轮广告与奖励领取")
    else:
        log("   ⚠️  半自动模式：请在手机上手动点一次广告入口（右上角「免」或播放页右下角「免费听」），后续由脚本接管")

    success_count = 0
    round_idx = 0
    idle_count = 0

    while round_idx < MAX_LOOP_COUNT:
        round_idx += 1
        log(f"\n---- 第 {round_idx} 轮 ----")
        ensure_awake()

        # 每轮开始前先查一次主页额度状态：出现「免费听30天」等会员推销式入口立即体面退出
        if AUTO_CLICK_MIAN and is_quota_exhausted(scan_screen_texts()):
            log("  🎉 首页已出现会员推销式额度用尽入口，今日广告奖励额度已领完，体面退出")
            break

        wait_sec = FIRST_ROUND_TIMEOUT if round_idx == 1 else AD_COUNTDOWN_TIMEOUT
        status, reward_pos = wait_ad_countdown(timeout=wait_sec, stats=stats)

        if status == "quota_exhausted":
            log("  🎉 今日广告奖励额度已全部领完，体面退出")
            break

        if status != "ready":
            idle_count += 1
            reason = "仍停留在首页" if status == "on_home" else "未检测到广告结束"
            log(f"  本轮{reason}（连续 {idle_count}/{MAX_IDLE_ROUNDS}）")
            if idle_count >= MAX_IDLE_ROUNDS:
                log(f"  ⚠️  连续 {MAX_IDLE_ROUNDS} 轮无广告，可能当日额度已用完，退出")
                _log_ui_drift_hint(scan_screen_texts(), f"连续 {MAX_IDLE_ROUNDS} 轮未进入广告")
                break

            if status != "on_home":
                # 先拦截可能已跳转至外部应用的界面
                if ensure_in_app():
                    stats["hijacks"] = stats.get("hijacks", 0) + 1

            # 连续失败达到 3 的倍数：重启 App 清理异常状态并重新过开屏/弹窗
            if AUTO_RESTART_APP and idle_count % 3 == 0:
                restart_app(stats=stats)
                on_home = ensure_home_page(max_rounds=3)
            elif status == "on_home":
                on_home = True
            else:
                on_home = ensure_home_page(max_rounds=3)

            if AUTO_CLICK_MIAN:
                dismiss_popups(max_rounds=1)
                if on_home or is_on_home_page():
                    log("  已确认处于首页 → 尝试重新点击广告入口进入广告")
                    enter_ad_from_home(verify=True)
                    time.sleep(2.5)
                else:
                    log("  ⚠️  未确认处于首页，跳过点击广告入口以防误触")
            time.sleep(1.0 if status == "on_home" else 2.0)
            continue

        res = claim_reward(reward_pos=reward_pos)
        if res == "claimed":
            success_count += 1
            stats["claimed"] = success_count
            idle_count = 0
            log(f"  ✅ 第 {round_idx} 轮成功，累计 {success_count} 次")
            if TARGET_CLAIM_COUNT > 0 and success_count >= TARGET_CLAIM_COUNT:
                log(f"  🎯 已达到目标领取次数 {TARGET_CLAIM_COUNT} 次，安全退出")
                break
        elif res == "quota_exhausted":
            log("  🎉 今日广告奖励额度已全部领完，体面退出")
            break
        else:
            idle_count += 1
            log(f"  ⚠️  第 {round_idx} 轮领取失败（连续 {idle_count}/{MAX_IDLE_ROUNDS}）")
            if idle_count >= MAX_IDLE_ROUNDS:
                log(f"  ⚠️  连续 {MAX_IDLE_ROUNDS} 轮失败，退出")
                _log_ui_drift_hint(scan_screen_texts(), f"连续 {MAX_IDLE_ROUNDS} 轮领取失败")
                break

        time.sleep(LOOP_INTERVAL)

    return success_count


def setup_unattended():
    """无人值守设置：屏幕常亮 + 唤醒"""
    if not KEEP_SCREEN_ON:
        return
    try:
        Device.keep_screen_on()
        log("已开启屏幕常亮（防止息屏中断）")
    except Exception as e:
        log(f"屏幕常亮设置失败: {e}")
    try:
        Device.wake_up()
    except Exception:
        pass


def ensure_awake():
    """每轮开始前确保屏幕亮着"""
    try:
        Device.wake_up()
    except Exception:
        pass


def main():
    """脚本入口"""
    start_time = time.time()
    stats = _new_stats()
    log("🎵 汽水音乐自动看广告脚本（安卓版）启动")
    log(
        f"   包名: {APP_PACKAGE} | OCR引擎: {OCR_ENGINE} | 预设: {MIAN_PRESET} "
        f"({MIAN_X_RATIO:.3f}, {MIAN_Y_RATIO:.3f}) | 动态发现入口: {DYNAMIC_ENTRY_ENABLED} | 自动点入口: {AUTO_CLICK_MIAN}"
    )
    try:
        init_regions()
        if OCR_ENGINE in ("paddle", "mlkit"):
            try:
                Ocr.set_engine(OCR_ENGINE)
                log(f"OCR 引擎已设置为 {OCR_ENGINE}")
            except Exception as e:
                log(f"设置 OCR 引擎失败（用默认）: {e}")
        else:
            log(f"  ⚠️ 未知 OCR_ENGINE={OCR_ENGINE!r}，保持默认引擎")

        setup_unattended()
        app_ver = get_app_version()
        if app_ver:
            log(f"汽水音乐版本: {app_ver}（若日后 UI 改版，可对照此版本排查）")

        if not launch_app():
            log("❌ 无法启动汽水音乐，脚本终止")
            return

        skip_splash_ad(timeout=6)
        dismiss_popups(max_rounds=3)

        if not ensure_home_page(max_rounds=3):
            log("  未能回到首页，重新启动 App 再试")
            restart_app(stats=stats)

        if AUTO_CLICK_MIAN:
            if is_on_home_page():
                log("\n自动模式（前置校验通过）：脚本将动态发现并点击广告入口（「免」/「免费听」）")
                enter_ad_from_home(verify=True)
                time.sleep(3.5)
            else:
                log("\n⚠️  未检测到首页特征，暂不自动点击广告入口，直接进入状态监听轮次")
        else:
            log("\n" + "=" * 50)
            log("✅ 准备工作完成，现在请你操作手机：")
            log("   1. 确保汽水音乐停在首页")
            log("   2. 手动点广告入口（右上角「免」，或播放页右下角「免费听」文字按钮）")
            log("   3. 进入广告后不用管，脚本自动接管")
            log("=" * 50)

        run_ad_loop(stats=stats)

    except KeyboardInterrupt:
        log("⏹ 收到手动中断信号，脚本安全停止")
    except Exception as e:
        log(f"❌ 脚本异常: {e}")
        traceback.print_exc()
    finally:
        elapsed = int(time.time() - start_time)
        mins, secs = divmod(elapsed, 60)
        summary = (
            f"运行统计 | 耗时: {mins}分{secs}秒 | 成功领取: {stats['claimed']} 次 | "
            f"进度解锁: {stats['progress_unlocks']} 次 | 关闭落地页: {stats['landing_closed']} 次 | "
            f"拦截直播弹窗: {stats['live_prompts']} 次 | 退出直播间: {stats['live_rooms']} 次 | "
            f"防劫持拉回: {stats['hijacks']} 次 | App重启: {stats['restarts']} 次"
        )
        log("=" * 60)
        log(f"✅ {summary}")
        notify_summary(f"汽水音乐脚本结束：本次共领取 {stats['claimed']} 次奖励")
        log("脚本退出")


# ============== 入口：AScript 工程约定顶层直接执行 ==============
if os.environ.get("QISHUI_TEST_MODE") != "1":
    main()
