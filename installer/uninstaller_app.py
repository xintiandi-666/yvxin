"""Yvxin Agent 卸载程序：清理程序文件、快捷方式、注册表与本地数据。"""  # 控制卸载确认、清理选项和完成提示

# 卸载器先确认清理范围；自身退出后由延迟清理进程处理仍被占用的程序文件。

import os  # 引入系统环境和路径相关工具
import subprocess  # 引入启动外部程序的工具
import sys  # 读取启动参数和返回界面退出码
from pathlib import Path  # 处理安装位置和快捷方式路径

from PyQt5.QtCore import Qt  # 文字对齐和图标缩放要用到的选项
from PyQt5.QtGui import QIcon, QPixmap  # 读取窗口图标和顶栏图片
from PyQt5.QtWidgets import (QApplication, QCheckBox, QFrame, QHBoxLayout,  # 应用对象、复选框、分组框和横向布局
                             QLabel, QMessageBox, QProgressBar, QPushButton,  # 显示文字、消息、进度和操作按钮
                             QStackedWidget, QVBoxLayout, QWidget)  # 在上下布局里切换确认页和完成页

import common  # 复用安装时的路径查找和清理逻辑

INSTALL_DIR = None  # 在 main 中定位实际安装目录  # 还没检查安装记录时先留空

# 卸载窗口顶部用红色渐变和白字，下面用白色卡片列出要清理的内容。
# Muted 是补充说明，Warn 用浅黄色提醒用户。完成页用绿色对勾和粗体标题。
# Danger 标出主要操作，鼠标指向时颜色变深，按钮禁用时变浅。
# 进度条已完成的部分用红色，复选框与旁边的文字隔开 8 像素。
QSS = """
* { font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; color: #1f2937; }
#Root { background: #f7f7fb; }
#Header { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #b91c1c, stop:1 #ef4444); }
#Header QLabel { color: #ffffff; }
#Title { font-size: 23px; font-weight: 700; }
#Sub { font-size: 12.5px; color: #ffe1e1; }
#Card { background: #ffffff; border: 1px solid #e5e7eb; border-radius: 12px; }
#Muted { color: #6b7280; font-size: 12px; }
#Warn { background: #fffbeb; color: #92400e; border: 1px solid #fde68a;
        border-radius: 8px; padding: 10px 12px; font-size: 12px; }
#Item { font-size: 13px; }
#SuccessTitle { font-size: 22px; font-weight: 700; }
#Check { background: #ecfdf5; color: #059669; border-radius: 34px;
         font-size: 34px; font-weight: 700; }
QPushButton { background: #ffffff; border: 1px solid #dfe3ea; border-radius: 8px;
              padding: 8px 18px; }
QPushButton:hover { border-color: #ef4444; color: #ef4444; }
QPushButton#Danger { background: #dc2626; color: #ffffff; border: 0; font-weight: 600; }
QPushButton#Danger:hover { background: #b91c1c; }
QPushButton#Danger:disabled { background: #f3b4b4; }
QProgressBar { border: 0; border-radius: 4px; background: #eceef4; height: 7px; }
QProgressBar::chunk { background: #dc2626; border-radius: 4px; }
QCheckBox { spacing: 8px; }
"""  # 上面这一组样式供卸载窗口使用


def _dir_size(path: Path) -> str:  # 估算安装目录占用了多少空间
    total = 0  # 从零开始累计字节数
    try:  # 部分文件可能暂时无法读取
        for item in path.rglob("*"):  # 递归查看目录里的文件和子目录
            if item.is_file():  # 只统计实际文件
                total += item.stat().st_size  # 加上这个文件的字节数
    except OSError:  # 遇到文件系统错误时
        pass  # 保留已经统计出的大小
    if total >= 1024 * 1024 * 1024:  # 达到一吉字节时换用较大的单位
        return f"{total / 1024 / 1024 / 1024:.1f} GB"  # 按 GB 显示，保留一位小数
    return f"{total / 1024 / 1024:.1f} MB"  # 其余情况按 MB 显示


class UninstallWindow(QWidget):  # 卸载程序的主窗口
    def __init__(self):  # 准备窗口外观和页面
        super().__init__()  # 先初始化基础窗口
        self.setWindowTitle(f"卸载 {common.APP_NAME}")  # 把应用名写到卸载窗口标题里
        self.setWindowIcon(QIcon(str(common.resource("app_icon.ico"))))  # 沿用程序图标
        self.setFixedSize(720, 560)  # 将窗口固定为 720 × 560 像素
        self.setObjectName("Root")  # 用根窗口的背景样式
        self.setStyleSheet(QSS)  # 把上面的样式应用到窗口
        self._build_ui()  # 创建卸载界面

    def _build_ui(self):  # 组装顶栏和可以切换的两个页面
        root = QVBoxLayout(self)  # 整个窗口从上到下排列
        root.setContentsMargins(0, 0, 0, 0)  # 顶栏和内容贴着窗口边缘
        root.setSpacing(0)  # 两个区域之间不留缝隙

        root.addWidget(self._header())  # 先放固定的卸载标题栏

        self.stack = QStackedWidget()  # 用同一个位置显示不同页面
        self.stack.addWidget(self._confirm_page())  # 先让用户确认清理范围
        self.stack.addWidget(self._done_page())  # 完成后切到这一页
        root.addWidget(self.stack, 1)  # 顶栏以下的空间都留给当前页面

    def _header(self):  # 创建带图标和说明的页头
        header = QWidget()  # 给顶栏单独准备一个容器
        header.setObjectName("Header")  # 使用红色渐变背景
        header.setFixedHeight(104)  # 固定顶栏高度
        layout = QHBoxLayout(header)  # 图标和文字左右排列
        layout.setContentsMargins(28, 18, 28, 18)  # 左右留 28 像素，上下留 18 像素
        layout.setSpacing(16)  # 图标和标题间隔 16 像素

        icon = QLabel()  # 准备显示图标的标签
        pix = QPixmap(str(common.resource("app_icon.ico")))  # 从程序资源里读取图标
        if not pix.isNull():  # 图标加载成功才处理
            icon.setPixmap(pix.scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))  # 保持比例，平滑缩放到 56 像素以内
        layout.addWidget(icon)  # 把图标放在顶栏左侧

        text = QVBoxLayout()  # 标题和说明分两行显示
        text.setSpacing(3)  # 两行文字相隔 3 像素
        title = QLabel("卸载 Yvxin Agent")  # 用标题说明将卸载哪个程序
        title.setObjectName("Title")  # 标题使用大号粗体
        sub = QLabel("清理程序文件、登录状态与本地数据")  # 简述可能清理的内容
        sub.setObjectName("Sub")  # 用较小的浅色字显示说明
        text.addWidget(title)  # 先放主标题
        text.addWidget(sub)  # 下一行放清理说明
        layout.addLayout(text)  # 文字放到图标右边
        layout.addStretch(1)  # 多余的宽度留在右侧
        return header  # 把顶栏交给主窗口

    def _confirm_page(self):  # 创建卸载前的确认页
        page = QWidget()  # 用单独的页面放清单和选项
        layout = QVBoxLayout(page)  # 从上往下排列各项内容
        layout.setContentsMargins(28, 20, 28, 20)  # 左右留 28 像素，上下留 20 像素
        layout.setSpacing(13)  # 相邻区域间隔 13 像素

        card = QFrame()  # 用框把清理内容放在一起
        card.setObjectName("Card")  # 清单使用白底圆角样式
        card_layout = QVBoxLayout(card)  # 每类内容占一行
        card_layout.setContentsMargins(20, 16, 20, 16)  # 给清单四周留空
        card_layout.setSpacing(10)  # 每行之间隔 10 像素
        heading = QLabel("将要删除的内容")  # 用标题提醒用户核对删除范围
        heading.setStyleSheet("font-weight:600;font-size:14px;")  # 加粗标题并略微放大字号
        card_layout.addWidget(heading)  # 把标题放在清单上方

        rows = [  # 先列出要展示的三类内容
            ("程序目录", f"{INSTALL_DIR}  ({_dir_size(INSTALL_DIR)})"),  # 显示安装目录及估算大小
            ("快捷方式", "桌面与开始菜单中的 Yvxin Agent"),  # 提示将清理两个位置的快捷方式
            ("注册表", "登录令牌、设备 ID、系统卸载项"),  # 列出要清理的注册表信息
        ]  # 每项都由名称和具体说明组成
        for name, value in rows:  # 依次取出名称和说明
            row = QHBoxLayout()  # 把标记、名称和说明排在一行
            mark = QLabel("•")  # 用圆点标出每一项
            mark.setStyleSheet("color:#dc2626;font-weight:700;")  # 将圆点加粗并标红
            label = QLabel(name)  # 显示这一类内容的名字
            label.setFixedWidth(70)  # 让下面几行的说明文字左边对齐
            value_label = QLabel(value)  # 显示路径或清理范围
            value_label.setObjectName("Muted")  # 具体说明用灰色小字
            value_label.setWordWrap(True)  # 长路径可以自动换行
            row.addWidget(mark)  # 开头放小圆点
            row.addWidget(label)  # 接着放分类名
            row.addWidget(value_label, 1)  # 余下的空间都给具体说明
            card_layout.addLayout(row)  # 把这一行加到清单中

        self.clean_data = QCheckBox("同时删除本地对话记录、API Key、设置与日志（推荐）")  # 让用户选择是否一并删除本地数据
        self.clean_data.setChecked(True)  # 默认勾选清理本地数据
        card_layout.addWidget(self.clean_data)  # 把这个选项放在清单末尾
        layout.addWidget(card)  # 将清单卡片放到确认页

        warn = QLabel(  # 准备卸载后的使用提示
            "卸载后，如需再次使用请重新下载安装。\n"  # 说明再次使用需要重装
            "账号数据保留在服务器，重新安装并登录即可恢复授权状态。"  # 说明服务器上的账号数据仍然保留
        )  # 两行文字放到同一条提醒里
        warn.setObjectName("Warn")  # 用浅黄色背景突出提醒
        layout.addWidget(warn)  # 在清单下面显示提醒

        self.status = QLabel("")  # 还没开始卸载时不显示状态文字
        self.status.setObjectName("Muted")  # 用灰色显示当前状态
        layout.addWidget(self.status)  # 在进度条上面显示操作说明
        self.progress = QProgressBar()  # 创建卸载进度条
        self.progress.setRange(0, 100)  # 用百分比表示进度
        self.progress.setValue(0)  # 开始前进度为零
        self.progress.setFixedHeight(7)  # 固定进度条高度
        layout.addWidget(self.progress)  # 将进度条加入页面
        layout.addStretch(1)  # 把按钮推到页面底部

        footer = QHBoxLayout()  # 底部版权和按钮排成一行
        hint = QLabel("© 2026 广州市 | 南沙区 | huangyvxin个人版权所有")  # 展示版权说明
        hint.setObjectName("Muted")  # 用小号灰字显示
        footer.addWidget(hint)  # 版权放在左侧
        footer.addStretch(1)  # 让按钮靠右排列
        self.cancel_btn = QPushButton("取消")  # 允许用户退出确认页
        self.cancel_btn.clicked.connect(self.close)  # 点击取消就关掉窗口
        self.uninstall_btn = QPushButton("确认卸载")  # 提供确认卸载的入口
        self.uninstall_btn.setObjectName("Danger")  # 用红色提醒这是删除操作
        self.uninstall_btn.setMinimumWidth(120)  # 给确认文字留出宽度
        self.uninstall_btn.setMinimumHeight(36)  # 保证按钮至少有 36 像素高
        self.uninstall_btn.clicked.connect(self._uninstall)  # 点击后再核实一遍是否卸载
        footer.addWidget(self.cancel_btn)  # 先放取消按钮
        footer.addWidget(self.uninstall_btn)  # 确认卸载放在最右边
        layout.addLayout(footer)  # 把底部操作栏放入页面
        return page  # 返回准备好的确认页

    def _done_page(self):  # 创建卸载收尾页
        page = QWidget()  # 为完成提示单独建一页
        layout = QVBoxLayout(page)  # 完成提示和按钮上下排列
        layout.setContentsMargins(60, 30, 60, 30)  # 给页面两边多留点空白
        layout.setSpacing(14)  # 各项提示间隔 14 像素
        layout.addStretch(1)  # 在对勾上方留出可伸缩的空白

        check = QLabel("✓")  # 用对勾提示操作完成
        check.setObjectName("Check")  # 使用绿色圆形背景
        check.setFixedSize(68, 68)  # 给对勾留一块正方形区域
        check.setAlignment(Qt.AlignCenter)  # 把对勾放在圆形正中
        layout.addWidget(check, 0, Qt.AlignHCenter)  # 让圆形标记在页面水平居中

        title = QLabel("卸载完成")  # 显示完成标题
        title.setObjectName("SuccessTitle")  # 标题用大号粗体
        title.setAlignment(Qt.AlignCenter)  # 标题文字居中
        layout.addWidget(title)  # 把标题放到对勾下面

        note = QLabel("快捷方式和注册表信息已清理。\n"  # 说明快捷方式和注册表清理情况
                      "请点击关闭，随后自动清理程序文件和卸载器。")  # 提醒关闭窗口后才会清理程序文件
        note.setObjectName("Muted")  # 补充说明用浅灰字
        note.setAlignment(Qt.AlignCenter)  # 两行提示居中显示
        layout.addWidget(note)  # 把说明放到标题下方
        layout.addStretch(1)  # 留出空白把关闭按钮推到底部

        close = QPushButton("关闭")  # 提供退出卸载器的按钮
        close.setObjectName("Danger")  # 沿用卸载器的红色按钮样式
        close.setMinimumWidth(140)  # 让按钮有足够的点击宽度
        close.clicked.connect(QApplication.quit)  # 退出应用后，后台脚本就可以继续清理
        layout.addWidget(close, 0, Qt.AlignHCenter)  # 把关闭按钮放在底部中间
        return page  # 返回完成页

    # ------------------------------------------------------------------
    # 先清理注册项和快捷方式，再安排退出后的文件清理。
    def _uninstall(self):  # 开始处理用户确认的卸载操作
        if common.client_running():  # 检查客户端是否仍在运行
            if QMessageBox.question(  # 准备询问能不能结束进程
                self, "程序正在运行",  # 弹窗标题说明程序还在运行
                "检测到 Yvxin Agent 仍在运行。\n\n是否自动结束进程并继续卸载？"  # 请求用户同意先关闭客户端
            ) != QMessageBox.Yes:  # 用户没有同意时
                return  # 停在确认页，暂不卸载
            if not common.stop_client():  # 尝试关闭客户端并确认是否成功
                QMessageBox.critical(self, "无法结束进程",  # 显示结束进程失败的提示
                                     "请手动退出 Yvxin Agent 后重试。")  # 提醒用户手动关闭后再试
                return  # 进程还在运行就停止卸载
        if QMessageBox.question(  # 清理前再请用户确认一次
            self, "确认卸载", "确定要卸载 Yvxin Agent 吗？此操作不可撤销。"  # 明确提醒卸载无法撤销
        ) != QMessageBox.Yes:  # 没有点击确认时
            return  # 直接回到当前页面

        self.uninstall_btn.setEnabled(False)  # 避免重复执行卸载
        self.cancel_btn.setEnabled(False)  # 清理过程中禁用取消按钮

        self.status.setText("正在删除快捷方式…")  # 显示正在处理快捷方式
        self.progress.setValue(20)  # 进度推进到 20%
        QApplication.processEvents()  # 让窗口先刷新状态
        for link in (  # 分别处理两个快捷方式
            common.desktop_dir() / f"{common.APP_NAME}.lnk",  # 找到当前用户的桌面入口
            common.start_menu_dir() / f"{common.APP_NAME}.lnk",  # 找到开始菜单里的程序入口
        ):  # 两个位置用同一套清理方式
            try:  # 尝试删除当前的快捷方式
                link.unlink()  # 只删除链接文件本身
            except OSError:  # 文件可能已经不存在或暂时删不掉
                pass  # 继续处理剩余项目

        self.status.setText("正在清理注册表…")  # 提示接下来处理系统记录
        self.progress.setValue(45)  # 进度推进到 45%
        QApplication.processEvents()  # 立即刷新提示和进度条
        try:  # 尝试移除用户的应用记录
            import winreg  # 这里用 Windows 注册表接口
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, common.APP_KEY)  # 删除当前用户下本程序的配置项
        except OSError:  # 注册表项不存在或无法删除时
            pass  # 继续安排程序文件清理

        self.status.setText("关闭卸载器后将清理程序目录…")  # 提醒程序文件会在退出后删除
        self.progress.setValue(85)  # 进度推进到 85%
        QApplication.processEvents()  # 先把退出提示显示出来
        try:  # 安排窗口关闭后的清理工作
            common.schedule_self_delete(INSTALL_DIR, self.clean_data.isChecked())  # 把安装路径和清理本地数据的选择交给后台脚本
        except Exception as exc:  # 安排清理时出现了问题
            QMessageBox.critical(self, "卸载失败", str(exc))  # 弹出具体的失败原因
            self.uninstall_btn.setEnabled(True)  # 允许用户再次尝试卸载
            self.cancel_btn.setEnabled(True)  # 也允许用户取消退出
            return  # 保留当前页面，不显示成功
        common.remove_uninstall_entry()  # 从系统的应用列表移除卸载入口
        self.progress.setValue(100)  # 标记窗口内的操作已经结束
        self.stack.setCurrentIndex(1)  # 切到完成页，提示用户关闭窗口


def main():  # 准备卸载窗口的启动环境
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)  # 让窗口尺寸适应屏幕缩放
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)  # 高分屏使用相应清晰度的图标
    app = QApplication(sys.argv)  # 创建 Qt 应用并读取启动参数
    global INSTALL_DIR  # 让页面和清理逻辑使用同一份路径
    try:  # 显示窗口之前先确认安装位置
        INSTALL_DIR = common.resolve_install_dir()  # 从程序文件或注册表里定位安装目录
    except ValueError as exc:  # 找不到可靠的安装位置时
        QMessageBox.warning(None, "无法卸载", str(exc))  # 向用户说明为什么不能继续卸载
        return  # 不再创建卸载窗口
    win = UninstallWindow()  # 用已核对的安装位置创建窗口
    win.show()  # 显示确认页面
    sys.exit(app.exec_())  # 处理用户操作，退出后把结果返回给系统


if __name__ == "__main__":  # 直接运行卸载器时
    main()  # 进入卸载流程
