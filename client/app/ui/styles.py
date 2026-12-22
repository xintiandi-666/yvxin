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
    "send": "#26251e",  # 发送按钮用接近黑色的底色
    "send_hover": "#39382f",  # 鼠标经过时稍微提亮
    "folder_icon": "#315b49",  # 用绿色标出项目目录
    "assistant_bubble": "#ffffff",  # 助手回复放在白底上
    "danger": "#c2413b",  # 用红色提醒高风险操作
    "ok": "#3f7d4e",  # 用绿色表示操作成功
}  # 以上颜色供浅色主题共用

DARK = {  # 深色模式沿用同一套颜色名称
    "bg": "#151517",  # 深色模式下聊天区的背景
    "panel": "#353b44",  # 侧栏底色比聊天区稍亮
    "panel_alt": "#25272c",  # 为侧栏的次级区域留出色差
    "card": "#2b2b2e",  # 设置卡片用独立的底色
    "text": "#efeff1",  # 正文用接近白色的浅灰
    "muted": "#b2b7c0",  # 提示文字降低对比度
    "line": "#393a40",  # 用细灰线区分相邻区域
    "accent": "#e6ecf8",  # 深色底上突出主要操作
    "accent_hover": "#ffffff",  # 指针移入时再提亮强调色
    "accent_soft": "#444a53",  # 选中和悬停状态用柔和的底色
    "user_bubble": "#2c2c2f",  # 用户发出的消息气泡背景
    "control": "#36373b",  # 给输入区的控件加上底色
    "send": "#4b6188",  # 深色模式下发送按钮用蓝色
    "send_hover": "#6079a6",  # 鼠标移上发送按钮时提亮底色
    "folder_icon": "#82afff",  # 用浅蓝色区分目录和普通文字
    "assistant_bubble": "#2b2b2e",  # 助手回复的气泡底色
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
    sidebar = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #394251, "  # 准备深色侧栏从上到下的渐变
               "stop:0.55 #343a42, stop:1 #3a404b)" if theme == "dark" else c["panel"])  # 指定渐变中段和底部的颜色
    css = f"""
    * {{ font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; }}
    QWidget {{ color: {c['text']}; }}
    #Root {{ background: {c['bg']}; }}
    #Sidebar {{ background: {sidebar}; border: 0; }}
    #Sidebar QLabel {{ background: transparent; }}
    #MenuDivider {{ background: {c['line']}; }}
    #PromoTitle {{ font-size: 13px; font-weight: 600; }}
    #Brand {{ font-size: 18px; font-weight: 700; letter-spacing: -.4px; }}
    #BrandVersion {{ color: {c['muted']}; font-size: 12px; }}
    #SectionTitle {{ color: {c['muted']}; font-size: 12.5px; font-weight: 500; }}
    QPushButton#Nav, QPushButton#DirectoryButton {{
        background: transparent; border: 0; border-radius: 9px;
        padding: {6 if factor > 1.2 else 8}px 9px; text-align: left; font-size: 14px;
    }}
    QPushButton#SidebarAction {{
        background: transparent; border: 0; border-radius: 7px; padding: 0;
    }}
    QPushButton#SidebarAction:hover, QPushButton#Nav:hover,
    QPushButton#DirectoryButton:hover {{ background: {c['accent_soft']}; }}
    QPushButton#Nav:pressed, QPushButton#SidebarAction:pressed {{ background: {c['line']}; }}
    #Sidebar QPushButton#NavPrimary {{
        background: {c['accent_soft']}; border: 1px solid {'#505763' if theme == 'dark' else c['line']};
        border-radius: 11px; padding: 9px; text-align: center; font-size: 14px; font-weight: 600;
    }}
    #Sidebar QPushButton#NavPrimary:hover {{ background: {'#525a68' if theme == 'dark' else '#dce5dc'}; }}
    #Sidebar QPushButton:focus, QPushButton#SidebarAction:focus {{ border: 1px solid {c['muted']}; }}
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
    QPushButton#Send, QPushButton#Stop, QPushButton#Attach {{
        border: 1px solid transparent; border-radius: {round(20 * factor)}px; padding: 0;
        background: {c['send']}; color: #ffffff;
    }}
    QPushButton#Send:hover, QPushButton#Stop:hover {{ background: {c['send_hover']}; }}
    QPushButton#Send:pressed, QPushButton#Stop:pressed {{ background: {c['muted']}; }}
    QPushButton#Stop:disabled {{ background: {c['line']}; color: {c['muted']}; }}
    QPushButton#Send:focus, QPushButton#Stop:focus {{ border-color: {c['muted']}; }}
    QPushButton#Chip {{
        background: transparent; border: 1px solid {c['line']};
        border-radius: 10px; padding: 5px 12px; color: {c['muted']}; font-size: 14px;
    }}
    QPushButton#Chip:hover {{ border-color: {c['muted']}; color: {c['text']}; }}
    QPushButton#Chip:checked {{ background: {c['accent']}; color: {c['bg']}; border-color: {c['accent']}; }}
    QPushButton#Attach, QPushButton#Permission, QPushButton#ModelButton {{
        background: {c['control']}; color: {c['text']}; border: 1px solid transparent;
    }}
    QPushButton#Permission, QPushButton#ModelButton {{
        border-radius: {round(17 * factor)}px; padding: 0 13px; font-size: 13px;
    }}
    QPushButton#Permission:hover, QPushButton#ModelButton:hover, QPushButton#Attach:hover {{
        background: {c['user_bubble']};
    }}
    QPushButton#Attach:pressed, QPushButton#Permission:pressed, QPushButton#ModelButton:pressed,
    QPushButton#IconBtn:pressed {{ background: {c['line']}; }}
    QPushButton#Attach:focus, QPushButton#Permission:focus, QPushButton#ModelButton:focus,
    QPushButton#IconBtn:focus {{ border-color: {c['accent']}; }}
    #InputCard {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 23px; }}
    #Attachments, #Attachments QWidget, #AttachmentList {{ background: transparent; border: 0; }}
    #Attachments #Attachment {{ background: {c['control']}; border-radius: 10px; }}
    #Attachments QPushButton {{ border: 0; background: transparent; padding: 0; }}
    #Attachments #RemoveAttachment {{ font-size: 17px; padding: 0 5px; border-radius: 6px; }}
    #Attachments #RemoveAttachment:hover {{ background: {c['accent_soft']}; color: {c['danger']}; }}
    #Attachments QScrollBar:horizontal {{ height: 8px; }}
    #Attachments QScrollBar::handle:horizontal {{ background: {c['muted']}; border-radius: 4px; min-width: 24px; }}
    #Attachments QScrollBar::add-line:horizontal, #Attachments QScrollBar::sub-line:horizontal {{ width: 0; }}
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
    QTextBrowser#Chat {{ background: {c['bg']}; border: 0; padding: 4px {'60px' if theme == 'dark' else '24px'}; }}
    QLabel#FooterHint {{ color: {c['muted']}; font-size: 12px; }}
    QLabel#License {{ color: {c['muted']}; font-size: 12.5px; }}
    QLabel#TopTitle {{ font-size: 18px; font-weight: 700; letter-spacing: -.3px; }}
    QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['line']}; border-radius: 4px; min-height: 26px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QMenu {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['line']}; padding: 6px; border-radius: 14px; }}
    QMenu::item {{ padding: 9px 32px 9px 12px; border-radius: 9px; font-size: 14px; }}
    QMenu::item:disabled {{ color: {c['muted']}; }}
    QMenu::separator {{ height: 1px; margin: 5px 7px; background: {c['line']}; }}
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
    # 下拉列表、滚动条等控件跟着当前主题换色
    css += f"""
    QComboBox::drop-down {{ border: 0; width: 24px; }}
    QComboBox QAbstractItemView {{ background: {c['card']}; color: {c['text']};
        selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; }}
    QScrollArea#SettingsScroll, #SettingsContent {{ border: 0; background: {c['card']}; }}
    QFrame#SettingsNav {{ background: {c['panel']}; }}
    QFrame#SettingsBody {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 16px; }}
    QPushButton#SettingsLink {{ background: transparent; text-align: left; padding: 10px 12px;
                               border: 1px solid transparent; border-radius: 10px; }}
    QPushButton#SettingsLink:hover, QPushButton#SettingsLink:checked {{ background: {c['accent_soft']}; }}
    QPushButton#SettingsLink:checked {{ font-weight: 600; }}
    QPushButton#SettingsLink:focus {{ border-color: {c['muted']}; }}
    QLineEdit#SettingsSearch {{ border-radius: 17px; padding: 7px 10px; background: {c['card']}; }}
    #SettingsTitle {{ font-size: 23px; font-weight: 600; }}
    #SettingsGroup {{ color: {c['muted']}; padding: 20px 12px 5px; font-weight: 600; }}
    #SettingsHeading {{ font-size: 14px; font-weight: 600; }}
    #SettingsMuted, #SettingsValue {{ color: {c['muted']}; }}
    QPushButton#RemoveAccount {{ background: {'#492f33' if theme == 'dark' else '#ffe3e2'};
        color: {'#ffaaa5' if theme == 'dark' else '#b32921'}; padding: 7px 14px;
        border: 1px solid transparent; border-radius: 12px; }}
    QPushButton#RemoveAccount:hover, QPushButton#RemoveAccount:focus {{ border-color: {c['danger']}; }}
    QPushButton#RemoveAccount:disabled, QPushButton#Primary:disabled {{
        color: {c['muted']}; background: {c['control']}; }}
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
    #ContextBar {{ background: {c['control']}; border-top-left-radius: 17px; border-top-right-radius: 17px; }}
    #ContextBar QPushButton {{ border: 0; padding: 5px 9px; background: transparent; border-radius: 10px; }}
    #ContextBar QPushButton:hover {{ background: {c['accent_soft']}; }}
    #ContextBar QPushButton:checked {{ background: {c['card']}; font-weight: 600; }}
    #ContextBar #ProjectChoice {{ text-align: left; padding: 5px {round(24 * factor)}px 5px 9px; }}
    #ContextBar #Route {{ color: {c['muted']}; font-size: 12px; }}
    #OverlayCard {{ border-radius: 22px; }}
    #NameForm QLineEdit {{ border-radius: 12px; padding: 10px; font-size: 15px; }}
    #NameForm #SourceCard {{ background: {c['panel_alt']}; border-radius: 15px; border: 1px solid {c['line']}; }}
    #NameForm #BrowseFolder {{ background: {c['control']}; border: 0; border-radius: 15px; padding: 6px 14px; }}
    #NameForm #Primary {{ background: {c['text'] if theme == 'dark' else c['send']}; color: {c['card']};
                           border-radius: 14px; padding: 9px 19px; }}
    #NameForm #Ghost, #NameForm #CloseForm {{ border: 0; color: {c['muted']}; background: transparent; }}
    #NameForm #CloseForm {{ font-size: 20px; padding: 0 6px; }}
    #NameForm QPushButton:hover {{ background: {c['accent_soft']}; }}
    #NameForm #FormError {{ color: {c['danger']}; }}
    """  # 这组样式用于设置页、会话菜单、附件和输入区
    if theme == "dark":  # 深色模式还要覆盖一部分控件的默认颜色
        # 深色模式下单独调整聊天标题和输入框的边框
        css += """
        #ChatHeader { border-bottom: 1px solid #28282b; }
        #ChatHeader #TopTitle { color: #d5d7dc; font-size: 15px; font-weight: 600; }
        #InputCard { border: 1px solid #2b2b2e; border-radius: 25px; }
        #InputCard QPushButton#Permission, #InputCard QPushButton#ModelButton { background: transparent; }
        #InputCard QPushButton#Permission:hover, #InputCard QPushButton#ModelButton:hover { background: #414248; }
        #Sidebar #Promo { background: #303640; border: 1px solid #484e58; }
        """  # 深色输入框、按钮和授权卡片的样式到这里结束
    # 控件尺寸和字体分别缩放，避免高 DPI 下叠加放大文字。
    css = re.sub(r"(padding|margin|spacing|min-height):([^;{}]+)",  # 只挑出内外边距、控件间隔和最小高度
                 lambda m: m[1] + ":" + re.sub(r"([\d.]+)px",  # 保留属性名，逐个查找同一属性里的像素值
                     lambda n: f"{round(float(n[1]) * ui_scale)}px", m[2]), css)  # 按控件倍率缩放并取整，避免影响字号
    return scale_css(css, scale)  # 最后再单独套用文字缩放倍率
