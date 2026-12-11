import time
from typing import Tuple

from adb.scrcpy_adb import ScrcpyADB
import math


class GameControl:
    # 原脚本按 1280x720 横屏画面写死坐标，这里按实际画面等比缩放
    BASE_WIDTH = 1280
    BASE_HEIGHT = 720

    def __init__(self, adb: ScrcpyADB):
        self.adb = adb

    def _scale(self) -> Tuple[float, float]:
        screen = self.adb.last_screen
        if screen is None:
            return 1.0, 1.0
        height, width = screen.shape[:2]
        return width / self.BASE_WIDTH, height / self.BASE_HEIGHT

    def calc_mov_point(self, angle: float) -> Tuple[int, int]:
        rx, ry = (205, 520)
        r = 100
        sx, sy = self._scale()

        x = rx + r * math.cos(angle * math.pi / 180)
        y = ry - r * math.sin(angle * math.pi / 180)
        return int(x * sx), int(y * sy)

    def move(self, angle: float, t: float):
        # 计算轮盘x, y坐标
        x, y = self.calc_mov_point(angle)
        self.adb.touch_start(x, y)
        time.sleep(t)
        self.adb.touch_end(x, y)

    def attack(self, t: float = 0.01):
        sx, sy = self._scale()
        x, y = int(1142 * sx), int(649 * sy)
        self.adb.touch_start(x, y)
        time.sleep(t)
        self.adb.touch_end(x, y)


if __name__ == '__main__':
    ctl = GameControl(ScrcpyADB())
    ctl.move(180, 3)
    time.sleep(0.3)
    ctl.attack()
    time.sleep(0.3)
    ctl.move(270, 5)
    time.sleep(0.3)
    ctl.attack(3)


