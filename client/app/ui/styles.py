"""Qt 主题样式：从配色表生成 QSS，并根据字号缩放调整界面尺寸。"""  # 先选主题颜色，再按用户设置缩放 Qt 样式

import re  # 匹配样式表里的像素值

LIGHT = {  # 浅色模式用这组配色
    "bg": "#fbfbf9",  # 给主窗口铺一层暖白底色
    "panel": "#f4f4f1",  # 侧栏比主背景略深
    "panel_alt": "#ffffff",  # 用纯白突出面板里的独立区域
    "card": "#ffffff",  # 卡片使用白色背景
    "text": "#1d1d1b",  # 正文使用接近黑色的深灰
    "muted": "#67716b",  # 用灰绿色弱化次要说明
    "line": "#e9e8e3",  # 边框和分隔线用浅灰
    "accent": "#315b49",  # 用深绿突出主要操作
    "accent_hover": "#244737",  # 鼠标移上主按钮时再加深一点
    "accent_soft": "#e8eee8",  # 用淡绿标出悬停和选中区域
    "user_bubble": "#e0eee6",  # 用户消息气泡用淡绿色
    "control": "#f3f5f2",  # 目录和模型按钮的浅色底
    "assistant_bubble": "#ffffff",  # 助手回复放在白底上
    "danger": "#c2413b",  # 用红色提醒高风险操作
    "ok": "#3f7d4e",  # 用绿色表示操作成功
}  # 以上颜色供浅色主题共用

DARK = {  # 深色模式沿用同一套颜色名称
    "bg": "#151513",  # 主窗口采用接近黑色的背景
    "panel": "#1c1c19",  # 让侧栏比背景稍亮
    "panel_alt": "#232320",  # 用更亮的灰色区分面板内的小块内容
    "card": "#1f1f1c",  # 卡片用深灰底色
    "text": "#ecece7",  # 正文改用柔和的亮白色
    "muted": "#9b9b93",  # 普通说明用浅灰降低反差
    "line": "#2e2e2a",  # 用暗灰勾出控件边界
    "accent": "#f2f2ec",  # 主要操作改用亮色，和深背景拉开反差
    "accent_hover": "#ffffff",  # 鼠标移上去时提亮到纯白
    "accent_soft": "#2a2a25",  # 选中区域使用稍亮的灰色
    "user_bubble": "#284438",  # 用户消息气泡改用深绿
    "control": "#30332f",  # 用带绿色调的深灰标出操作控件
    "assistant_bubble": "#1f1f1c",  # 助手气泡与卡片使用同一底色
    "danger": "#e07a74",  # 在深色背景上提亮警告文字
    "ok": "#7fbf8f",  # 用更亮的绿色表示成功
}  # 以上颜色供深色主题共用


def palette(theme: str) -> dict:  # 按当前主题找到整套颜色
    return DARK if theme == "dark" else LIGHT  # 只在明确选择深色时使用深色表


def scale_css(css: str, scale: float = 1.0) -> str:  # 只更改样式里的文字大小
    """字号统一转换为整数像素，避免 Qt 忽略小数 px 后回落默认字体。"""  # Qt 可能忽略小数像素，统一写成整数
    def _repl(match):  # 逐个换算正则找到的字号
        return f"font-size:{round(float(match.group(1)) * scale)}px"  # 原字号乘以倍率，再取最接近的整数

    return re.sub(r"font-size:\s*([\d.]+)px", _repl, css)  # 只匹配以像素为单位的字号声明


def stylesheet(theme: str, scale: float = 1.0, ui_scale: float = 1.0) -> str:  # 拼出当前主题下整套窗口样式
    c = palette(theme)  # 先取得对应的颜色表
    factor = max(scale, ui_scale)  # 圆角要兼顾文字和控件两种缩放
    # 下面这段 QSS 按控件名称套用配色，窗口里的 setObjectName 要和选择器对应
    # Root 和 Sidebar 分别铺主窗口和侧栏的底色，Brand 与 SectionTitle 区分标题层级
    # Nav、NavPrimary 和 Badge 分别控制普通导航、重点入口和小标记
    # Promo 控制授权卡片的边框和圆角，IconBtn 负责图标按钮的外观和悬停反馈
    # Send、Stop 和 Workdir 先共用圆角尺寸，再分别设置按下、禁用和聚焦时的颜色
    # Permission 和 ModelButton 使用偏浅的控件底色，和发送操作区分开
    # InputCard 负责输入区边框，Input 负责文字大小和选中背景
    # Sessions 管会话行悬停与选中，Chat 控制聊天区边距，TopTitle 突出当前会话名
    # 滚动条、菜单、对话框和进度条也沿用当前主题，避免切换时颜色不一致
    # 输入框与普通按钮共用细边框，Primary 突出主操作，Danger 用警示色提醒
    # Overlay 压暗底下的窗口，OverlayCard 放弹层内容，Toast 用深底白字显示短提示
    # ModelPopup 是模型列表外框，ModelRowSelected 标明当前选择，ModelFooter 提供底部入口
    # ModelWrap 管外框，ModelBox 隐藏自带下拉区，Arrow 单独显示下拉按钮
    # UserMenu 里用 UserPlan 展示授权信息，MenuDanger 单独标出风险操作
    # 鼠标移到 QSplitter 的分割柄上时才显示分隔线
    css = f"""
    * {{ font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; }}
    QWidget {{ color: {c['text']}; }}
    #Root {{ background: {c['bg']}; }}
    #Sidebar {{ background: {c['panel']}; border: 0; }}
    #Sidebar QWidget {{ background: transparent; }}
    #Brand {{ font-size: 18px; font-weight: 700; letter-spacing: -.4px; }}
    #BrandVersion {{ color: {c['muted']}; font-size: 12px; }}
    #SectionTitle {{ color: {c['muted']}; font-size: 12.5px; font-weight: 500; }}
    QPushButton#Nav {{
        background: transparent; border: 0; border-radius: 9px;
        padding: 7px 10px; text-align: left; font-size: 13px;
    }}
    QPushButton#Nav:hover {{ background: {c['accent_soft']}; }}
    QPushButton#Nav:pressed {{ background: {c['line']}; }}
    QPushButton#NavPrimary {{
        background: transparent; border: 0; border-radius: 9px;
        padding: 7px 10px; text-align: left; font-size: 13px; font-weight: 600;
    }}
    QPushButton#NavPrimary:hover {{ background: {c['accent_soft']}; }}
    QLabel#Badge {{
        background: {c['accent_soft']}; color: {c['muted']};
        border-radius: 6px; padding: 1px 5px; font-size: 9.5px;
    }}
    #Promo {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 14px; }}
    QPushButton#PromoBtn {{
        background: transparent; border: 0; text-align: left; padding: 0;
    }}
    QPushButton#IconBtn {{
        background: {c['card']}; border: 1px solid {c['line']}; border-radius: {round(14 * factor)}px;
        padding: 6px 13px; color: {c['muted']}; font-size: 12px;
    }}
    QPushButton#IconBtn:hover {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QPushButton#Send, QPushButton#Stop, QPushButton#Workdir {{
        border: 1px solid transparent; border-radius: {round(20 * factor)}px; padding: 0;
        background: {c['accent']}; color: {c['bg']};
    }}
    QPushButton#Send:hover, QPushButton#Stop:hover {{ background: {c['accent_hover']}; }}
    QPushButton#Send:pressed, QPushButton#Stop:pressed {{ background: {c['muted']}; }}
    QPushButton#Stop:disabled {{ background: {c['line']}; color: {c['muted']}; }}
    QPushButton#Send:focus, QPushButton#Stop:focus {{ border-color: {c['muted']}; }}
    QPushButton#Chip {{
        background: transparent; border: 1px solid {c['line']};
        border-radius: 10px; padding: 5px 12px; color: {c['muted']}; font-size: 14px;
    }}
    QPushButton#Chip:hover {{ border-color: {c['muted']}; color: {c['text']}; }}
    QPushButton#Chip:checked {{ background: {c['accent']}; color: {c['bg']}; border-color: {c['accent']}; }}
    QPushButton#Workdir, QPushButton#Permission, QPushButton#ModelButton {{
        background: {c['control']}; color: {c['text']}; border: 1px solid transparent;
    }}
    QPushButton#Permission, QPushButton#ModelButton {{
        border-radius: {round(17 * factor)}px; padding: 0 13px; font-size: 13px;
    }}
    QPushButton#Permission:hover, QPushButton#ModelButton:hover, QPushButton#Workdir:hover {{
        background: {c['user_bubble']};
    }}
    QPushButton#Workdir:pressed, QPushButton#Permission:pressed, QPushButton#ModelButton:pressed,
    QPushButton#IconBtn:pressed {{ background: {c['line']}; }}
    QPushButton#Workdir:focus, QPushButton#Permission:focus, QPushButton#ModelButton:focus,
    QPushButton#IconBtn:focus {{ border-color: {c['accent']}; }}
    #InputCard {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 23px; }}
    QPlainTextEdit#Input {{
        background: transparent; border: 0; padding: 6px 5px;
        font-size: 15px; selection-background-color: {c['accent_soft']};
    }}
    QComboBox#ModelBox {{
        background: transparent; border: 0; padding: 3px 4px;
        color: {c['text']}; font-size: 12.5px;
    }}
    QComboBox#ModelBox::drop-down {{ border: 0; width: 16px; }}
    QComboBox#ModelBox QAbstractItemView {{
        background: {c['card']}; border: 1px solid {c['line']};
        selection-background-color: {c['accent_soft']}; selection-color: {c['text']};
        outline: 0;
    }}
    QListWidget#Sessions {{ background: transparent; border: 0; outline: 0; }}
    QListWidget#Sessions::item {{
        background: transparent; border-radius: 9px; margin: 1px 2px; padding: 0;
    }}
    QListWidget#Sessions::item:selected {{ background: {c['accent_soft']}; }}
    QListWidget#Sessions::item:hover {{ background: {c['accent_soft']}; }}
    QTextBrowser#Chat {{ background: {c['bg']}; border: 0; padding: 4px 24px; }}
    QLabel#FooterHint {{ color: {c['muted']}; font-size: 12px; }}
    QLabel#License {{ color: {c['muted']}; font-size: 12.5px; }}
    QLabel#TopTitle {{ font-size: 18px; font-weight: 700; letter-spacing: -.3px; }}
    QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['line']}; border-radius: 4px; min-height: 26px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QMenu {{ background: {c['card']}; border: 1px solid {c['line']}; padding: 5px; }}
    QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['accent_soft']}; }}
    QDialog {{ background: {c['bg']}; }}
    QGroupBox {{ border: 1px solid {c['line']}; border-radius: 10px;
                 margin-top: 12px; padding: 12px 10px 10px; font-weight: 600; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 5px; }}
    QCheckBox {{ spacing: 8px; }}
    QProgressBar {{ border: 0; border-radius: 3px; background: {c['line']}; height: 6px; }}
    QProgressBar::chunk {{ background: {c['accent']}; border-radius: 3px; }}
    QLineEdit, QComboBox, QSpinBox {{
        background: {c['card']}; border: 1px solid {c['line']};
        border-radius: 8px; padding: 7px 10px;
    }}
    QLineEdit:focus, QComboBox:focus {{ border-color: {c['muted']}; }}
    QPushButton {{
        background: {c['card']}; border: 1px solid {c['line']};
        border-radius: 8px; padding: 6px 12px;
    }}
    QPushButton:hover {{ border-color: {c['muted']}; }}
    QPushButton:disabled {{ color: {c['muted']}; }}
    QPushButton#Primary {{ background: {c['accent']}; color: {c['bg']}; border: 0; font-weight: 600; }}
    QPushButton#Primary:hover {{ background: {c['accent_hover']}; }}
    QPushButton#Ghost {{ background: transparent; border: 1px solid {c['line']}; }}
    QPushButton#Danger {{ background: transparent; border: 1px solid {c['line']}; color: {c['danger']}; }}

    /* 内嵌遮罩层与提示 */
    #Overlay {{ background: rgba(18, 18, 16, 110); }}
    #OverlayCard {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    #OverlayTitle {{ font-size: 21px; font-weight: 700; letter-spacing: -.4px; }}
    #OverlayBody {{ color: {c['muted']}; font-size: 13px; line-height: 1.85; }}
    #OverlayCard QLabel {{ font-size: 13px; }}
    #OverlayCard QGroupBox {{ font-size: 14px; }}
    #OverlayCard QLineEdit, #OverlayCard QComboBox {{ font-size: 13px; min-height: 22px; }}
    #OverlayCard QPushButton {{ font-size: 13px; min-height: 22px; }}
    #OverlayCard QCheckBox {{ font-size: 13px; }}
    #Toast {{ background: #1d1d1b; color: #ffffff; border-radius: 10px;
              padding: 9px 16px; font-size: 13.5px; }}
    /* 模型选择 */
    #ModelPopup {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 14px; }}
    #ModelRow {{ background: transparent; border-radius: 10px; }}
    #ModelRow:hover {{ background: {c['accent_soft']}; }}
    #ModelRowSelected {{ background: {c['accent_soft']}; border-radius: 10px; }}
    #ModelName {{ font-size: 13px; }}
    #ModelMeta {{ color: {c['muted']}; font-size: 13px; }}
    QPushButton#ModelFooter {{
        background: transparent; border: 0; border-top: 1px solid {c['line']};
        border-radius: 0; padding: 10px 8px; text-align: left;
        color: {c['muted']}; font-size: 13.5px;
    }}
    QPushButton#ModelFooter:hover {{ color: {c['text']}; }}

    /* 模型选择框 */
    #ModelWrap {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 9px; }}
    #ModelWrap:hover {{ border-color: {c['muted']}; }}
    QComboBox#ModelBox {{
        background: transparent; border: 0; padding: 3px 2px 3px 6px;
        color: {c['text']}; font-size: 13.5px;
    }}
    QComboBox#ModelBox::drop-down {{ width: 0; border: 0; }}
    QComboBox#ModelBox QAbstractItemView {{
        background: {c['card']}; border: 1px solid {c['line']};
        selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; outline: 0;
    }}
    QPushButton#Arrow {{
        background: transparent; border: 0; color: {c['muted']};
        font-size: 12px; padding: 0 4px;
    }}
    QPushButton#Arrow:hover {{ color: {c['text']}; }}
    /* 用户菜单 / 卡密卡 */
    #UserRow {{ background: transparent; border-radius: 10px; }}
    #UserRow:hover {{ background: {c['accent_soft']}; }}
    #UserMenu {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 14px; }}
    #UserPlan {{ background: {c['panel_alt']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    #PlanTitle {{ color: {c['muted']}; font-size: 11.5px; }}
    #PlanValue {{ font-size: 18px; font-weight: 700; letter-spacing: -.3px; }}
    #PlanSub {{ color: {c['muted']}; font-size: 11.5px; }}
    QPushButton#MenuBtn {{
        text-align: left; background: transparent; border: 0;
        border-radius: 10px; padding: 8px 10px; font-size: 13px;
    }}
    QPushButton#MenuBtn:hover {{ background: {c['accent_soft']}; }}
    QPushButton#MenuDanger {{
        text-align: left; background: transparent; border: 0;
        border-radius: 10px; padding: 8px 10px; font-size: 13px; color: {c['danger']};
    }}
    QPushButton#MenuDanger:hover {{ background: {c['accent_soft']}; }}
    #MenuHint {{ color: {c['muted']}; font-size: 11px; }}
    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:hover {{ background: {c['line']}; }}
    """  # 主窗口和弹层的基础样式到这里配好
    # 接着补充通用下拉列表、设置页和侧栏的样式
    # SettingsScroll 负责表单底色，标签页用下划线标出当前页
    # SessionTitle 和 SessionDate 分别控制会话名和日期的大小
    # QSlider 分开绘制滑轨、已选区间和拖动手柄，聚焦后手柄会变色
    # SidebarAccount 和 AccountEmail 加粗显示账号，旁边的箭头用次要颜色
    css += f"""
    QComboBox::drop-down {{ border: 0; width: 24px; }}
    QComboBox QAbstractItemView {{ background: {c['card']}; color: {c['text']};
        selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; }}
    QScrollArea#SettingsScroll, #SettingsContent {{ border: 0; background: {c['card']}; }}
    QTabWidget::pane {{ border: 0; border-top: 1px solid {c['line']}; }}
    QTabBar::tab {{ padding: 10px 16px; color: {c['muted']}; background: transparent; }}
    QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
    QPushButton:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {c['accent']}; }}
    #SessionTitle {{ font-size: 13px; }}
    #SessionDate {{ font-size: 11px; color: {c['muted']}; }}
    #SettingsPreview {{ background: {c['accent_soft']}; border-radius: 8px; }}
    #OverlayCard QLabel#OverlayTitle {{ font-size: 21px; font-weight: 600; }}
    QSlider::groove:horizontal {{ height: 4px; background: {c['line']}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ width: 14px; margin: -5px 0; border-radius: 7px;
        background: {c['card']}; border: 2px solid {c['accent']}; }}
    QSlider:focus::handle:horizontal {{ background: {c['accent_soft']}; }}
    #SidebarAccount, #AccountEmail {{ font-size: 13px; font-weight: 600; }}
    #SidebarChevron {{ color: {c['muted']}; font-size: 14px; }}
    """  # 下面统一换算样式中的尺寸
    # 控件尺寸和字体分别缩放，避免高 DPI 下叠加放大文字。
    css = re.sub(r"(padding|margin|spacing|min-height):([^;{}]+)",  # 只挑出内外边距、控件间隔和最小高度
                 lambda m: m[1] + ":" + re.sub(r"([\d.]+)px",  # 保留属性名，逐个查找同一属性里的像素值
                     lambda n: f"{round(float(n[1]) * ui_scale)}px", m[2]), css)  # 按控件倍率缩放并取整，避免影响字号
    return scale_css(css, scale)  # 最后再单独套用文字缩放倍率
