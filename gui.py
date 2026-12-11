"""dnfm-auto 控制窗口：开始/停止按钮 + 实时日志 + 状态行。
点“停止”立即终止脚本进程（不等待当前轮跑完）。"""
import os
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import scrolledtext

HERE = os.path.dirname(os.path.abspath(__file__))
# 优先用 .venv（安装脚本建的），本机历史环境叫 .venv311，两个都认
PY = os.path.join(HERE, ".venv", "bin", "python")
if not os.path.exists(PY):
    PY = os.path.join(HERE, ".venv311", "bin", "python")
SCRIPT = os.path.join(HERE, "collect_all_mail.py")


class App:
    def __init__(self, root):
        self.root = root
        self.proc = None
        self.reader = None
        self.logq = queue.Queue()

        root.title("dnfm-auto 控制台")
        root.geometry("640x420")
        root.resizable(True, True)

        # 状态行
        self.status = tk.StringVar(value="就绪（未运行）")
        tk.Label(root, textvariable=self.status, anchor="w",
                 font=("Helvetica", 12, "bold")).pack(fill="x", padx=10, pady=6)

        # 日志区
        self.log_box = scrolledtext.ScrolledText(root, state="disabled", height=18,
                                                  font=("Menlo", 11))
        self.log_box.pack(fill="both", expand=True, padx=10, pady=4)

        # 按钮区：macOS 下 Button 的 bg/fg 不可靠，白字配系统浅色底会看不见，
        # 用系统默认配色 + disabledforeground 即可，文字始终清晰。
        btn_frame = tk.Frame(root)
        btn_frame.pack(fill="x", padx=10, pady=8)
        self.start_btn = tk.Button(btn_frame, text="开始", width=12,
                                   command=self.start)
        self.start_btn.pack(side="left", padx=4)
        self.stop_btn = tk.Button(btn_frame, text="停止", width=12,
                                  command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=4)
        tk.Button(btn_frame, text="清空日志", width=12,
                  command=self.clear_log).pack(side="left", padx=4)

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        # 主线程定时把队列里的日志写进控件，避免跨线程操作 Tk
        self.root.after(100, self._drain_log)

    def _log(self, text):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _drain_log(self):
        while True:
            try:
                text = self.logq.get_nowait()
            except queue.Empty:
                break
            self._log(text)
        self.root.after(100, self._drain_log)

    def clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def start(self):
        if self.proc and self.proc.poll() is None:
            return
        if not os.path.exists(PY):
            self._log("错误：找不到运行环境，请先双击 安装.command\n")
            self.status.set("错误：未安装依赖")
            return
        self.clear_log()
        self.status.set("运行中...")
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        try:
            self.proc = subprocess.Popen(
                [PY, "-u", SCRIPT],
                cwd=HERE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except Exception as e:
            self._log("启动失败：%r\n" % (e,))
            self.status.set("启动失败")
            self.start_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            return
        self.reader = threading.Thread(target=self._read_output, daemon=True)
        self.reader.start()
        self.root.after(200, self._check_proc)

    def _read_output(self):
        """后台线程只读管道并塞队列，不碰 Tk 控件。"""
        for line in iter(self.proc.stdout.readline, ""):
            self.logq.put(line)

    def _check_proc(self):
        """轮询进程：正常结束就恢复按钮状态。"""
        if self.proc is None:
            return
        rc = self.proc.poll()
        if rc is None:
            self.root.after(200, self._check_proc)
            return
        # 进程已结束，先把队列里剩余输出排干净再写退出提示
        self._drain_log()
        self._log("---- 脚本已退出（code=%s）----\n" % rc)
        self.status.set("已停止（code=%s）" % rc)
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")

    def stop(self):
        """立即终止脚本进程。"""
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.status.set("正在停止...")
            self._log("---- 已发送停止指令 ----\n")

    def on_close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
