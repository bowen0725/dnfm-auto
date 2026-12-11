"""领取全角色邮件：当前角色领邮件 -> 挑战进度选下一个角色 -> 循环，到'创建角色'停。

设计原则：不用固定延时赌页面加载，每一步都轮询等目标页面的特征出现再往下走。
这样既能适配加载快慢，也不会在过渡帧上读到错误状态而误点。

用法：
    .venv311/bin/python collect_all_mail.py            # 一直跑到'创建角色'自动停
    .venv311/bin/python collect_all_mail.py --rounds 1 # 只跑1轮（调试用）
"""
import argparse
import time

import cv2
import numpy as np

from adb.scrcpy_adb import ScrcpyADB

# 原图 1920x1080 的关键坐标
MAILBOX = (1490, 580)          # 大厅右侧邮件箱
MAIL_BACK = (40, 40)           # 邮箱左上角返回箭头
CLAIM_ALL = (1090, 1005)       # 邮箱底部"领取全部物品"
CLOSE_POPUP = (1570, 490)      # 右侧女性NPC脸部，关弹窗用（无弹窗点此无副作用）
SELECT_CHAR = (73, 157)        # 大厅左上角"选角"
START_GAME = (1650, 950)       # 挑战进度页右下角"开始游戏"

POLL = 0.3                     # 轮询间隔
CLICK_GAP = 0.5                # 两次点击之间的最小间隔，避免连点被游戏吞掉
ROW_X = 600                    # 点角色行的横向位置

# 神秘商店
ADVENTURE = (1690, 980)        # 大厅右下角"冒险"
SECRET_SHOP = (1663, 833)      # 冒险弹出菜单里的"神秘商店"
SHOP_BACK = (38, 33)           # 神秘商店左上角返回
REFRESH_BTN = (1050, 990)      # 神秘商店底部"立即刷新"（0/5时实测位置）
ORANGE_MIN_AREA = 5000         # 橙色按钮最小面积（真按钮2万+，装饰色块<1500）


# ---------- 通用工具 ----------

def _rgb(screen):
    """BGR 顺序的 numpy 数组转 RGB。"""
    return np.asarray(screen)[:, :, ::-1].astype(int)


def wait_until(adb, predicate, timeout, what, stable=1):
    """轮询直到 predicate(screen) 连续 stable 帧为真，返回该帧；超时报错。
    stable=2 可过滤入场动画的过渡帧误判。"""
    deadline = time.time() + timeout
    hit = 0
    while time.time() < deadline:
        screen = adb.last_screen
        if screen is not None and screen.mean() > 15 and predicate(screen):
            hit += 1
            if hit >= stable:
                return screen.copy()
        else:
            hit = 0
        time.sleep(POLL)
    raise TimeoutError("等待%s超时" % what)


def tap(adb, xy, gap=CLICK_GAP):
    adb.tap(*xy)
    time.sleep(gap)   # 连点之间留间隔，否则第二次点击可能被吞


def wait_lobby(adb, log, timeout, what, check_dialog=False):
    """等回大厅。check_dialog=True 时若出现'提示'弹窗先点确认再继续等。
    弹窗只在首次切角色后出现，且带半透明遮罩，is_lobby 在弹窗上为 False。
    其余场景默认不检测弹窗——商店页也有中央橙按钮，误点会触发购买。"""
    deadline = time.time() + timeout
    hit = 0
    while time.time() < deadline:
        screen = adb.last_screen
        if screen is not None and screen.mean() > 15:
            if check_dialog:
                btn = hint_dialog_button(screen)
                if btn:
                    log("  发现提示弹窗，点确认 %s" % (btn,))
                    tap(adb, btn)
                    hit = 0
                    continue
            if is_lobby(screen):
                hit += 1
                if hit >= 2:            # 连续2帧才确认，过滤过渡帧
                    return screen.copy()
            else:
                hit = 0
        time.sleep(POLL)
    raise TimeoutError("等待%s超时" % what)


# ---------- 页面判据 ----------

def is_lobby(screen):
    """大厅：选角区 ROI≈80 且邮件箱区 ROI≈139（加载帧/挑战页/邮箱页都不满足）。"""
    sel = screen[130:185, 20:135].mean()
    mail = screen[520:640, 1430:1550].mean()
    return 70 < sel < 95 and 125 < mail < 155


def is_mail_page(screen):
    """邮箱页：底部按钮区明显亮于全图。"""
    return screen[1000:1060, 950:1200].mean() - screen.mean() > 12


def is_challenge(screen):
    """挑战进度页：画面较暗 + 绿色'在线'标签在列表区 + >=2个角色行。"""
    return (screen.mean() < 80
            and online_tag_y(screen) is not None
            and len(role_row_centers(screen)) >= 2)


def start_enabled(screen):
    """'开始游戏'按钮是否已变橙色（可选中状态）。灰色时橙色像素比例为0。"""
    arr = _rgb(screen)
    roi = arr[915:985, 1560:1740]
    orange = ((roi[:, :, 0] > 150)
              & (roi[:, :, 0] - roi[:, :, 2] > 60)
              & (roi[:, :, 1] > 90))
    return orange.mean() > 0.05


def hint_dialog_button(screen):
    """切角色后随机弹出的'提示'框的中央'确认'按钮中心；没有返回 None。
    特征：屏幕正中(0.35w<cx<0.65w, 0.55h<cy<0.8h)唯一的橙色大按钮。
    大厅无橙按钮、挑战页'开始游戏'和商店购买按钮都在右下，均不命中。"""
    if screen.mean() > 100:      # 大厅：底部有'深渊奖励领取'横幅按钮，绝不能点
        return None
    for cx, cy, w, h, area in orange_buttons(screen):
        if 0.35 < cx / screen.shape[1] < 0.65 and 0.55 < cy / screen.shape[0] < 0.8:
            return (cx, cy)
    return None


def confirm_button(screen):
    """领取弹窗中央区域的'确认'按钮（两个/三个橙按钮取 x 最大的=右侧确认，
    左边是'取消'/'立即使用'/'穿戴'）。没有橙按钮、或在大厅（底部有奖励横幅）返回 None。"""
    if screen.mean() > 100:      # 大厅：底部'深渊奖励领取'横幅按钮在(1101,827)，误点会弹奖励框卡住流程
        return None
    h, w = screen.shape[:2]
    cands = [(cx, cy) for cx, cy, bw, bh, area in orange_buttons(screen)
             if 0.3 < cx / w < 0.75 and 0.55 < cy / h < 0.85]
    return max(cands) if cands else None   # x 最大 = 右侧确认


# ---------- 神秘商店检测 ----------

def is_secret_shop(screen):
    """神秘商店页：标题区中等亮度 + 底部刷新区偏亮 + 右下角较暗。"""
    arr = _rgb(screen)
    title = arr[15:55, 30:210].mean()
    bottom = arr[960:1040, 330:1250].mean()
    right = arr[960:1040, 1420:1880].mean()
    return 60 < title < 100 and bottom > 70 and right < 60


def orange_buttons(screen, min_area=ORANGE_MIN_AREA):
    """全屏找橙色大按钮，返回[(cx,cy,w,h,area),...]按面积降序。
    真按钮面积2万+，装饰色块<1500，用面积阈值区分。"""
    arr = _rgb(screen)
    mask = ((arr[:, :, 0] > 150) & (arr[:, :, 1] > 70) & (arr[:, :, 1] < 190)
            & (arr[:, :, 2] < 95) & (arr[:, :, 0] - arr[:, :, 2] > 85)).astype(np.uint8) * 255
    n, _, stats, cents = cv2.connectedComponentsWithStats(mask, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area > min_area and w > 100 and h > 30 and 1.2 < w / h < 8:
            out.append((int(cents[i][0]), int(cy := cents[i][1]), int(w), int(h), int(area)))
    return sorted(out, key=lambda z: -z[4])


def has_free_strike(screen):
    """立即刷新按钮上"1000"是否有红色删除线（有=本次免费可刷）。"""
    arr = _rgb(screen)
    roi = arr[965:1010, 955:1010]
    red = ((roi[:, :, 0] > 130) & (roi[:, :, 0] - roi[:, :, 1] > 50)
           & (roi[:, :, 0] - roi[:, :, 2] > 45))
    return red.mean() > 0.002


def is_zero_refresh(screen):
    """每日免费刷新是否为 0/5：数字'0'呈封闭环（外轮廓内嵌内轮廓）。"""
    arr = np.asarray(screen)
    g = cv2.cvtColor(arr[950:1010, 525:595], cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(g, 170, 255, cv2.THRESH_BINARY)
    contours, hier = cv2.findContours(th, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    if hier is None:
        return False
    for i, c in enumerate(contours):
        x, y, w, h = cv2.boundingRect(c)
        if not (10 <= w <= 25 and 15 <= h <= 35):
            continue
        area = cv2.contourArea(c)
        # 找它的直接子轮廓（内环）
        child = hier[0][i][2]
        if child < 0:
            continue
        inner = cv2.contourArea(contours[child])
        ix, iy, iw, ih = cv2.boundingRect(contours[child])
        # 数字0内环高约21、面积比0.61；数字4右上封闭三角内环高仅12、比0.35。
        # 旧判据下界0.35会把4/5误判成0/5，导致只刷一次就返回。收紧到内环高>=18且比>=0.5。
        if ih >= 18 and inner > 0 and 0.5 < inner / area < 0.85:
            return True
    return False


def can_free_refresh(screen):
    """还能免费刷新：有红色删除线 且 不是0/5。"""
    return has_free_strike(screen) and not is_zero_refresh(screen)


def is_buy_dialog(screen):
    """'购买物品'弹窗：屏幕中央偏上有标题，中下部有橙色购买按钮。"""
    bs = orange_buttons(screen)
    # 弹窗按钮在屏幕中部(y 600-850)，商品页购买按钮在右下(y>900)
    return any(580 < cy < 870 for cx, cy, w, h, a in bs)


def is_done_dialog(screen):
    """'完成购买'弹窗：顶部金色'完成购买'标题很亮。"""
    arr = _rgb(screen)
    top = arr[60:160, 650:1250]
    gold = ((top[:, :, 0] > 180) & (top[:, :, 1] > 130) & (top[:, :, 2] < 120))
    return gold.mean() > 0.03


# ---------- 挑战页动态识别 ----------

def online_tag_y(screen):
    """绿色'在线'标签中心 y；找不到返回 None。"""
    arr = _rgb(screen)
    mask = (arr[:, :, 1] > 140) & (arr[:, :, 0] < 120) & (arr[:, :, 2] < 120)
    ys, _ = np.where(mask[:, 140:270])
    return float(np.median(ys)) if len(ys) >= 50 else None


def role_row_centers(screen):
    """所有真实角色行的中心 y（每行疲劳值'0/100'红字块）。'创建角色'行无红字，自动排除。"""
    arr = _rgb(screen)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    red = (r > 150) & (g < 110) & (b < 110)
    col = red[:, 600:720].sum(axis=1)
    centers = []
    in_block = False
    for y in range(120, 900):
        if col[y] >= 3 and not in_block:
            in_block = True
            start = y
        elif col[y] < 3 and in_block:
            in_block = False
            if y - start >= 5:
                centers.append((start + y - 1) / 2)
    if in_block and 900 - start >= 5:
        centers.append((start + 899) / 2)
    return centers


def next_role_xy(screen):
    """'在线'角色的下一行坐标；若在线已是最后一个真实角色（下一个是创建角色）返回 None。"""
    oy = online_tag_y(screen)
    centers = role_row_centers(screen)
    if oy is None or not centers:
        return None
    # 在线标签位于其角色行上方约25~45px
    cands = [(c - oy, i) for i, c in enumerate(centers) if 0 < c - oy < 75]
    if not cands:
        return None
    idx = min(cands)[1]
    if idx + 1 >= len(centers):
        return None
    return (ROW_X, int(centers[idx + 1]))


# ---------- 流程 ----------

def back_to_lobby(adb, log, where):
    """点返回箭头，若没回大厅就补点（防吞点击）；最多3次。"""
    for i in range(3):
        tap(adb, MAIL_BACK)
        try:
            return wait_lobby(adb, log, 6, where)
        except TimeoutError:
            log("  返回未生效，补点返回箭头（第%d次）" % (i + 1))
    raise TimeoutError("点返回箭头3次仍未回到大厅")


def _wait_confirm(adb, timeout):
    """等领取确认框出现，返回确认按钮坐标；超时返回 None。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        screen = adb.last_screen
        if screen is not None and screen.mean() > 15:
            btn = confirm_button(screen)
            if btn:
                return btn
        time.sleep(POLL)
    return None


def claim_mail_for_current(adb, log):
    """当前角色：进邮箱 -> 领取全部 -> 点脸部关弹窗 -> 返回大厅。"""
    wait_lobby(adb, log, 20, "大厅")
    # 进邮箱：刚回大厅时点邮件箱可能被入场动画吞掉，补点兜底（同 back_to_lobby 思路）
    for i in range(3):
        tap(adb, MAILBOX)
        try:
            wait_until(adb, is_mail_page, 6, "邮箱页面", stable=2)
            break
        except TimeoutError:
            if is_mail_page(adb.last_screen):
                break
            log("  进邮箱未生效，补点邮件箱（第%d次）" % (i + 1))
    else:
        raise TimeoutError("点邮件箱3次仍未进邮箱")
    # 点"领取全部物品"（邮箱页已稳定，点一次即可，不像页面切换那样会被吞）：
    # 能领时连弹两层确认框（"一键领取…确定吗？" -> "获得道具"），
    # 每层右侧(x大)是"确认"，要点右侧才真领取。没弹框=无物品/领不了，直接关气泡走。
    tap(adb, CLAIM_ALL)
    for layer in range(2):
        btn = _wait_confirm(adb, 5)
        if not btn:
            break                      # 无确认框 = 无物品/领不了
        log("  领取确认框第%d层，点右侧确认 %s" % (layer + 1, btn))
        tap(adb, btn)
        time.sleep(0.8)                # 等下一层弹窗出现
    tap(adb, CLOSE_POPUP)              # 关气泡（无弹窗时点此无副作用）
    back_to_lobby(adb, log, "领完邮件返回大厅")


def shop_back(adb, log):
    """神秘商店点返回箭头回大厅，没生效就补点，最多3次（防吞点击）。"""
    for i in range(3):
        tap(adb, SHOP_BACK)
        try:
            return wait_lobby(adb, log, 8, "神秘商店返回大厅")
        except TimeoutError:
            log("  商店返回未生效，补点返回箭头（第%d次）" % (i + 1))
    raise TimeoutError("商店点返回3次仍未回大厅")


def shop_visit(adb, log):
    """大厅 -> 冒险 -> 神秘商店 -> 反复购买/刷新 -> 返回大厅。"""
    wait_lobby(adb, log, 20, "大厅(进商店前)")
    tap(adb, ADVENTURE)
    # 等冒险菜单出现"神秘商店"按钮：菜单区出现橙色小图标，固定等0.5秒后点
    time.sleep(0.5)
    tap(adb, SECRET_SHOP)
    wait_until(adb, is_secret_shop, 30, "神秘商店页面", stable=2)
    log("  进入神秘商店")

    for it in range(30):  # 防止死循环，最多30次购买/刷新
        # 每轮先清残留弹窗，避免在弹窗上误判商品/刷新状态
        if shop_dialog_confirm(adb, log):
            continue
        screen = adb.last_screen
        if screen is None:
            time.sleep(POLL)
            continue
        buttons = orange_buttons(screen)
        h, w = screen.shape[:2]

        # 有橙色大按钮 = 右侧有收藏商品，点购买
        if buttons:
            bx, by = buttons[0][0], buttons[0][1]
            # 商品页购买按钮在屏幕右下(x>0.6w)，弹窗按钮在中间
            if bx > w * 0.6:
                log("  发现收藏商品，点购买 (%d,%d)" % (bx, by))
                tap(adb, (bx, by))
                # 等"购买物品"弹窗并点右侧确认；再等"完成购买"弹窗点确认。
                # 每层弹窗取最右橙按钮（左侧是取消），超时不崩只跳过，下轮复核。
                if not wait_orange_center(adb, log, after="购买物品"):
                    continue
                wait_orange_center(adb, log, after="完成购买")
                time.sleep(1)
                continue

        # 无商品：判断能否免费刷新
        if can_free_refresh(screen):
            log("  无商品，点立即刷新")
            tap(adb, REFRESH_BTN)
            time.sleep(2)   # 等刷新动画结束
            continue
        else:
            # 购买弹窗刚关掉的过渡帧可能读不到删除线，被误判成"次数用完"。
            # 返回前再连续看几帧，只要有一帧仍可免费刷就继续，避免1/5提前返回。
            still_free = False
            for _ in range(8):            # 最多再等约4秒
                time.sleep(POLL)
                s2 = adb.last_screen
                if s2 is not None and s2.mean() > 15 and can_free_refresh(s2):
                    still_free = True
                    break
            if still_free:
                log("  复核：仍可免费刷新，继续")
                continue
            log("  免费刷新已用完且无商品，返回大厅")
            shop_back(adb, log)
            return True

    log("  神秘商店操作达上限，返回大厅")
    shop_back(adb, log)
    return True


def wait_orange_center(adb, log, after=""):
    """等中央区域出现橙色弹窗按钮，取最右那个（=确认，左边是取消/立即使用）。
    点掉返回 True；超时只记日志、不抛异常，避免整轮崩掉。"""
    deadline = time.time() + 12
    while time.time() < deadline:
        screen = adb.last_screen
        if screen is not None and screen.mean() > 15:
            h, w = screen.shape[:2]
            cands = [(cx, cy) for cx, cy, bw, bh, area in orange_buttons(screen)
                     if 0.3 < cx / w < 0.7 and 0.4 < cy / h < 0.9]
            if cands:
                btn = max(cands)       # x 最大 = 右侧确认
                log("  %s弹窗，点右侧确认 %s" % (after, btn))
                tap(adb, btn)
                time.sleep(0.8)
                return True
        time.sleep(POLL)
    log("  等%s后的弹窗按钮超时，跳过" % after)
    return False


def shop_dialog_confirm(adb, log):
    """商店里若残留弹窗（暗画面 + 中央橙按钮），点最右确认，返回 True；否则 False。
    弹窗没关干净会污染商品/刷新判据（之前 1/5 提前返回就是这个原因），循环开头先清掉。"""
    screen = adb.last_screen
    if screen is None or not (15 < screen.mean() < 100):
        return False
    h, w = screen.shape[:2]
    cands = [(cx, cy) for cx, cy, bw, bh, area in orange_buttons(screen)
             if 0.3 < cx / w < 0.7 and 0.4 < cy / h < 0.9]
    if not cands:
        return False
    btn = max(cands)                   # 取最右 = 确认
    log("  商店残留弹窗，点右侧确认 %s" % (btn,))
    tap(adb, btn)
    time.sleep(0.8)
    return True


def switch_to_next(adb, log):
    """选角 -> 挑战进度 -> 点下一行 -> 等开始游戏变橙 -> 点它 -> 等回大厅。
    返回 False 表示下一个是'创建角色'，应停止脚本。"""
    wait_lobby(adb, log, 20, "大厅")
    tap(adb, SELECT_CHAR)
    wait_until(adb, is_challenge, 30, "挑战进度页")

    # is_challenge 在入场动画早期就命中（之前选角色行被吞已证实），
    # 那一帧列表还没画全，next_role_xy 会误判成"下一个是创建角色"。
    # 先等列表稳定，再连续复核几帧，都取不到下一行才真的停。
    nxt = None
    for _ in range(10):
        time.sleep(0.4)
        s = adb.last_screen
        if s is not None and s.mean() > 15 and is_challenge(s):
            nxt = next_role_xy(s)
            if nxt is not None:
                break
    if nxt is None:
        log("  '在线'角色的下一个是'创建角色'，停止脚本")
        return False
    screen = adb.last_screen

    log("  点击下一个角色：%s" % (nxt,))
    # 进挑战页后第一下点击可能落在入场动画上被吞，补点兜底（同 back_to_lobby 思路）
    for k in range(3):
        tap(adb, nxt)
        try:
            wait_until(adb, start_enabled, 5, "'开始游戏'按钮变橙")
            break
        except TimeoutError:
            log("  选角未生效，补点角色行（第%d次）" % (k + 1))
    else:
        raise TimeoutError("点角色行3次后'开始游戏'仍未变橙")
    tap(adb, START_GAME)
    wait_lobby(adb, log, 40, "切换角色后回到大厅", check_dialog=True)
    return True


def recover_to_lobby(adb, log):
    """异常后尽力退回大厅，避免下次启动卡在等大厅；失败只记日志不抛。"""
    log("  异常恢复：尝试退回大厅")
    for i in range(6):
        try:
            s = adb.last_screen
            if s is None or s.mean() < 15:
                time.sleep(POLL)
                continue
            if is_lobby(s):
                log("  异常恢复：已在大厅")
                return True
            if is_challenge(s):                    # 挑战页：开始游戏变橙就点它回大厅
                if start_enabled(s):
                    log("  异常恢复：挑战页点开始游戏")
                    tap(adb, START_GAME)
                    time.sleep(2)
                    continue
            if shop_dialog_confirm(adb, log):      # 暗弹窗：点右侧确认
                continue
            log("  异常恢复：点返回箭头")
            tap(adb, MAIL_BACK)                    # 邮箱/商店左上角返回，坐标相近
            time.sleep(1.5)
        except Exception as e:
            log("  异常恢复第%d步出错：%r" % (i + 1, e))
            time.sleep(POLL)
    log("  异常恢复：未能确认回到大厅，请手动检查画面")
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=99,
                        help="最多处理轮数，默认99（实际到'创建角色'自动停）")
    parser.add_argument("--shop-only", action="store_true", help="只测神秘商店流程")
    parser.add_argument("--no-shop", action="store_true", help="跳过神秘商店（原流程）")
    args = parser.parse_args()

    adb = ScrcpyADB()
    log = print
    try:
        wait_lobby(adb, log, 30, "启动大厅")

        if args.shop_only:
            shop_visit(adb, log)
            log("神秘商店测试完成")
            return

        for r in range(args.rounds):
            log("[第 %d 轮]" % (r + 1))
            claim_mail_for_current(adb, log)
            if not args.no_shop:
                shop_visit(adb, log)
            if not switch_to_next(adb, log):
                break
        log("脚本结束")
    except Exception as e:
        log("脚本异常终止：%r" % (e,))
        recover_to_lobby(adb, log)
    finally:
        adb.client.stop()


if __name__ == "__main__":
    main()
