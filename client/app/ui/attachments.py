"""输入区附件：选取时建立本地快照，发送时生成有大小上限的消息。"""  # 选附件时保留快照，发送时再按大小限制处理

import base64  # 用文本格式传输图片数据
import codecs  # 按字节截取文件时避免截断一个汉字
from itertools import islice  # 目录再大也只取展示需要的条目
from pathlib import Path  # 统一处理本地路径

from ..i18n import english, tr  # 按当前语言给出附件提示
from PyQt5.QtCore import QBuffer, QIODevice, QSize, Qt, pyqtSignal  # 用内存缓冲区压缩图片并传递粘贴事件
from PyQt5.QtGui import QIcon, QImage, QImageReader, QPixmap  # 加载图片、缩略图和图标
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout,  # 准备剪贴板和附件卡片
                             QPlainTextEdit, QPushButton, QScrollArea, QWidget)  # 用文本框接收输入，附件横向排列

from .sidebar_icons import sidebar_pixmap  # 文件和文件夹沿用侧栏图标
from .styles import palette  # 从主题里取图标颜色


class MessageInput(QPlainTextEdit):  # 让消息框能接收图片和本地文件
    image_pasted = pyqtSignal(QImage)  # 粘贴图片时把图像交给附件栏
    paths_pasted = pyqtSignal(list)  # 一次粘贴可以带来多个本地路径

    def canInsertFromMimeData(self, source):  # 判断剪贴板里的内容能否放进输入区
        return (source.hasImage() or any(u.isLocalFile() for u in source.urls())  # 接受图片和指向本机的文件链接
                or super().canInsertFromMimeData(source))  # 普通文字仍按原来输入框的规则处理

    def insertFromMimeData(self, source):  # 根据粘贴内容决定是添加附件还是插入文字
        if source.hasImage():  # 剪贴板里有图片时优先取图
            image = source.imageData()  # 取出实际图像内容
            if isinstance(image, QPixmap):  # 有些程序复制出来的是屏幕位图
                image = image.toImage()  # 统一转成便于缩放和保存的图像
            if isinstance(image, QImage) and not image.isNull():  # 避免把空图当成附件
                self.image_pasted.emit(image)  # 通知附件栏显示这张图
                return  # 图片已处理，不再重复插入文本
        paths = [u.toLocalFile() for u in source.urls() if u.isLocalFile()]  # 略过网络链接，只保留本机路径
        if paths:  # 找到了能当附件的文件或目录
            self.paths_pasted.emit(paths)  # 把这些路径一起交给附件栏
        else:  # 其余内容仍交给文本框
            super().insertFromMimeData(source)  # 保留正常的文字粘贴功能


def _scaled(image, side):  # 限制图片最长的一条边
    if max(image.width(), image.height()) > side:  # 大于指定尺寸才需要缩小
        return image.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)  # 等比平滑缩放，避免画面被拉伸
    return image  # 小图保持原有分辨率


def _image_url(image, limit):  # 把图片压到本次请求允许的大小以内
    # 小截图保留 PNG 锐度。大图按本轮图片数分摊卡密代理 1 MiB 的请求额度。
    for fmt, side, quality in (("PNG", 1600, -1), ("JPEG", 1600, 87),  # 按顺序试不同格式和最长边
                               ("JPEG", 1152, 78), ("JPEG", 800, 70), ("JPEG", 512, 60)):  # 前面还放不下就降低尺寸和画质
        buf = QBuffer()  # 每次尝试都用新的内存缓冲区
        buf.open(QIODevice.WriteOnly)  # 打开缓冲区准备写图片
        if _scaled(image, side).save(buf, fmt, quality) and buf.size() <= limit:  # 只有保存成功并符合大小限制才采用
            data = base64.b64encode(buf.data()).decode("ascii")  # 把压好的图片转为可传输的文本
            return f"data:image/{fmt.lower()};base64,{data}"  # 在图片数据前注明实际格式
    raise ValueError(tr("图片过大，请减少图片数量或裁剪后再试"))  # 所有方案都超限时提示更换图片


def image_from_url(url):  # 从历史消息恢复图片预览
    try:  # 解码前先处理可能的坏数据
        return QImage.fromData(base64.b64decode(url.partition(",")[2]))  # 把地址中的图片正文还原成图像
    except ValueError:  # 旧会话里的编码可能已经损坏
        return QImage()  # 用空图跳过这张预览，保留对话


def _snapshot(path):  # 选中附件时就读取需要保留的内容
    if path.is_dir():  # 文件夹只需要列出第一层条目
        # 不跟随子目录读取文件，不把整棵目录或隐藏文件内容发送给模型。
        names = list(islice((p.name + ("/" if p.is_dir() else "") for p in path.iterdir()  # 用斜线区分子目录和普通文件
                             if not p.name.startswith(".")), 81))  # 跳过点号开头的条目，多看一项判断是否截断
        listing = "\n".join(sorted(names[:80])) or "（无可见条目）"  # 前八十项按名称排序，没有内容时给出提示
        if len(names) > 80:  # 还有没列出的条目
            listing += "\n…（仅列出前 80 项）"  # 明确告诉模型这份清单不完整
        return "folder", listing  # 用文件夹类型返回清单
    if not path.is_file():  # 排除已消失或不支持的路径
        raise ValueError(tr("请选择本地文件或文件夹"))  # 提醒用户重新选择
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:  # 按扩展名分出可以预览的图片
        reader = QImageReader(str(path))  # 让 Qt 先读取图片信息
        reader.setAutoTransform(True)  # 按照片里的方向标记转正
        size = reader.size()  # 解码前先看宽高
        if not size.isValid() or size.width() * size.height() > 40000000:  # 拒绝尺寸未知或超过四千万像素的图片
            raise ValueError(tr("图片尺寸过大或无法识别"))  # 避免一次解码占用过多内存
        if max(size.width(), size.height()) > 1600:  # 最长边超过限制就缩小
            reader.setScaledSize(size.scaled(1600, 1600, Qt.KeepAspectRatio))  # 读取时直接按比例缩到一千六百像素内
        image = reader.read()  # 按刚才设置的大小解码
        if image.isNull():  # 扩展名像图片也可能解码失败
            raise ValueError(tr("无法读取图片，请换用 PNG 或 JPG"))  # 提示换一种图片格式再试
        return "image", image  # 把解码成功的图片留作快照
    with path.open("rb") as stream:  # 其他文件先按字节读取
        raw = stream.read(20001)  # 多取一个字节，判断正文是否超过上限
    if b"\0" in raw:  # 空字节通常意味着文件是二进制数据
        return "file", "二进制文件，仅提供文件名，未附加内容。"  # 不把二进制内容当文字发出去
    try:  # 尝试按 UTF-8 读取文字
        text = codecs.getincrementaldecoder("utf-8-sig")().decode(raw[:20000], final=len(raw) <= 20000)  # 忽略文件头标记，截断处的半个字符留给解码器
    except UnicodeDecodeError:  # 文件编码不符合要求时只保留名称
        return "file", "非 UTF-8 文件，仅提供文件名，未附加内容。"  # 明确告诉模型没有附带文件正文
    return "file", text + ("\n…（内容已截断）" if len(raw) > 20000 else "")  # 超出读取范围时在文末标注截断


class AttachmentBar(QScrollArea):  # 在消息框上方横向展示已选附件
    notice = pyqtSignal(str)  # 把读取失败和数量限制等提醒送给主窗口

    def __init__(self):  # 初始化一条空的附件栏
        super().__init__()  # 先让 Qt 建好滚动区
        self.items = []  # 按用户添加的顺序保存附件
        self.theme = "light"  # 主题还没同步前先用浅色
        self.setObjectName("Attachments")  # 让样式表能找到整个附件区
        self.setWidgetResizable(True)  # 附件区跟着窗口宽度变化
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # 只允许横向滚动
        container = QWidget()  # 用一个容器放置所有附件卡片
        container.setObjectName("AttachmentList")  # 单独设置卡片列表的样式
        self.row = QHBoxLayout(container)  # 每个附件从左到右排开
        self.row.setContentsMargins(1, 1, 1, 1)  # 在边缘留一点空隙
        self.row.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)  # 靠左排列并保持上下居中
        self.setWidget(container)  # 把卡片容器放进滚动区
        self.hide()  # 还没有附件时不占聊天区空间

    def update_style(self, theme, factor):  # 主题或界面缩放变化时更新附件栏
        self.theme = theme  # 记下当前使用的主题
        self.setFixedHeight(round(44 * factor) + self.horizontalScrollBar().sizeHint().height() + 4)  # 给卡片和水平滚动条都留足高度
        for item in self.items:  # 现有附件也要跟着换色
            self._set_icon(item)  # 按新主题重新绘制图标

    def _set_icon(self, item):  # 根据附件类型准备预览
        if item["kind"] == "image":  # 图片直接显示自己的缩略图
            pixmap = QPixmap.fromImage(item["value"])  # 把保存的图像转成按钮能显示的位图
        else:  # 文件和目录使用统一的线条图标
            pixmap = sidebar_pixmap(item["kind"], palette(self.theme)["folder_icon"], 20)  # 按主题颜色绘制对应图案
        item["label"].setIcon(QIcon(pixmap))  # 把预览图放在附件名称旁

    def add_paths(self, paths):  # 接收文件选择器或剪贴板传来的路径
        for raw in paths:  # 逐个处理选中的项目
            path = Path(raw)  # 转成便于比较的路径对象
            if any(i["path"] == path for i in self.items):  # 看看同一路径是不是已经在列表里
                continue  # 同一份文件不用重复添加
            if len(self.items) >= 6:  # 一条消息最多放六个附件
                self.notice.emit(tr("每条消息最多添加 6 个附件"))  # 说明已经达到数量限制
                break  # 剩余文件留到下条消息再选
            try:  # 每个文件单独尝试读取
                kind, value = _snapshot(path)  # 选中时就固定这次要发的内容
            except (OSError, ValueError) as exc:  # 路径无效或文件读不到时给出提示
                self.notice.emit(f"Cannot add {path.name}: {exc}" if english() else f"无法添加 {path.name}，{exc}")  # 指出具体是哪个附件添加失败
                continue  # 继续检查其余文件
            self._add(kind, value, path)  # 给成功读取的快照建一张卡片

    def add_image(self, image):  # 接收从剪贴板粘贴的图片
        self._add("image", _scaled(image, 1600), None)  # 限制最长边，粘贴图片没有原文件路径

    def _add(self, kind, value, path):  # 把附件快照和它的界面控件放在一起
        if len(self.items) >= 6:  # 粘贴图片也要遵守六个附件的限制
            self.notice.emit(tr("每条消息最多添加 6 个附件"))  # 告诉用户需要先移除一个附件
            return  # 超出数量时不再新建卡片
        name = (path.name or str(path)) if path else tr("粘贴的图片")  # 优先用文件名，粘贴图片另给一个名称
        card = QFrame()  # 每个附件单独放进一个小框
        card.setObjectName("Attachment")  # 用附件专用样式画卡片
        layout = QHBoxLayout(card)  # 左边放名称，右边放移除按钮
        layout.setContentsMargins(7, 3, 4, 3)  # 名称前多留一点空白
        layout.setSpacing(4)  # 名称和关闭按钮之间留四像素
        label = QPushButton()  # 图片名称可以点开复制
        label.setObjectName("AttachmentName")  # 给名称按钮单独设置样式
        label.setText(self.fontMetrics().elidedText(name, Qt.ElideMiddle, 132).replace("&", "&&"))  # 长文件名从中间缩短，保留扩展名和原有的与号
        label.setIconSize(QSize(32, 32) if kind == "image" else QSize(20, 20))  # 图片预览比普通文件图标稍大
        item = dict(kind=kind, value=value, path=path, name=name, label=label, card=card)  # 把原始快照、路径和界面控件关联起来
        self.items.append(item)  # 按添加顺序保存记录
        self._set_icon(item)  # 先把当前附件的图标画好
        tip = str(path or name)  # 鼠标停留时显示完整路径或名称
        if kind == "image":  # 图片还支持点一下复制
            tip += "\n" + tr("点击复制图片")  # 把复制方法写进提示
            label.setCursor(Qt.PointingHandCursor)  # 用手形光标说明可以点击
            label.clicked.connect(lambda: QApplication.clipboard().setImage(value))  # 复制的是附件快照里的图片
        else:  # 普通文件名只用来展示
            label.setAttribute(Qt.WA_TransparentForMouseEvents)  # 让鼠标事件穿过文件名
            label.setFocusPolicy(Qt.NoFocus)  # 键盘切换焦点时略过静态名称
            if kind == "folder":  # 目录附件要解释清单范围
                tip += "\n" + tr("仅发送顶层清单")  # 提示不会递归发送子目录内容
            elif value.endswith("未附加内容。") or value.endswith("（内容已截断）"):  # 识别只有文件名、没有正文的附件
                tip += "\n" + value.splitlines()[-1]  # 把跳过内容的原因加到提示中
                self.notice.emit(f"{name} · {value.splitlines()[-1]}")  # 同时在主窗口显示原因
        card.setToolTip(tip)  # 鼠标停在卡片上能查看完整说明
        remove = QPushButton("×")  # 每个附件右边都有移除入口
        remove.setObjectName("RemoveAttachment")  # 单独设置移除按钮的样式
        remove.setAccessibleName(tr("移除 ") + name)  # 读屏时说明要移除哪一个附件
        remove.setToolTip(tr("移除附件"))  # 鼠标悬停提示按钮用途
        remove.setCursor(Qt.PointingHandCursor)  # 让移除图标看起来可以点击
        remove.clicked.connect(lambda: self._remove(item))  # 只移除当前卡片对应的记录
        layout.addWidget(label)  # 先放名称和预览图
        layout.addWidget(remove)  # 再把移除按钮放在旁边
        self.row.addWidget(card)  # 新卡片加在列表末尾
        self.show()  # 有附件后显示整行

    def _remove(self, item):  # 从待发送列表中撤掉一项
        self.items.remove(item)  # 删除这份附件快照的引用
        self.row.removeWidget(item["card"])  # 把对应卡片从布局取出
        item["card"].deleteLater()  # 等本次点击处理完再释放卡片
        self.setVisible(bool(self.items))  # 移除最后一个附件后收起整行

    def clear(self):  # 发送完毕或放弃草稿时清空附件
        for item in self.items[:]:  # 遍历副本，避免边删边遍历漏掉条目
            self._remove(item)  # 每张卡片都按同一套流程移除

    def prepare(self, root):  # 发送前把界面里的附件整理成消息内容
        result = []  # 按显示顺序收集发送数据
        count = sum(i["kind"] == "image" for i in self.items)  # 统计图片数量，稍后平分可用大小
        for item in self.items:  # 依次处理当前消息的附件
            path, kind = item["path"], item["kind"]  # 分开拿到来源路径和附件类型
            part = dict(name=item["name"], kind=kind)  # 先记下每种附件都要用的名称和类型
            if root and path and path.is_relative_to(root):  # 只对确实位于项目里的文件生成相对路径
                part["relative"] = str(path.relative_to(root))  # 项目内的文件不用暴露完整的本机路径
            if kind == "image":  # 图片单独处理传输大小
                part["url"] = _image_url(item["value"], 540 * 1024 // count)  # 多张图片共同分配这次请求的容量
            else:  # 文本和目录直接使用已有快照
                part["context"] = item["value"]  # 保留文件片段或顶层目录清单
            result.append(part)  # 把整理好的这一项加入消息
        if sum(len(i.get("context", "").encode("utf8")) for i in result) > 24000:  # 所有文字附件还要一起检查总长度
            raise ValueError(tr("附件文本过长，请拆分发送或直接在工作目录中引用"))  # 超出限制就让用户删减附件再试
        return result  # 返回能直接放入对话的附件数据
