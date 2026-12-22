"""Desktop interface copy. Translate UI messages only, never conversation or file data."""  # 只翻译桌面界面，保留用户自己的对话内容
import re  # 匹配提示中会变化的数字和日期

_language = "zh-CN"  # 桌面端先用简体中文
EN = {  # 用原来的中文文案查找英文译文
    "智谱 GLM": "Zhipu GLM",  # 授权和验证里“智谱 GLM”的英文写法
    "正在处理，请稍候…": "Processing…",  # 授权和验证里“正在处理，请稍候…”的英文写法
    "未能确认操作结果，请检查网络和账户状态。": "Check your connection and account status, then try again.",  # 执行操作前的确认文字
    "该卡密已被停用，请联系客服": "This pass is disabled. Contact support.",  # 说明这张卡暂时不能使用
    "验证码发送次数已达每小时上限，请稍后再试。": "Hourly limit reached. Try again later.",  # 提醒用户等一会再试
    "邮件服务尚未配置，暂时无法发送注销验证码。": "Email service is unavailable. Contact support.",  # 提醒检查发信服务是否可用
    "验证码邮件发送失败，请稍后重试或联系客服。": "Could not send the email. Try again later or contact support.",  # 说明消息没有成功发出
    "兑换过于频繁，请一分钟后重试": "Too many attempts. Try again in a minute.",  # 提醒用户等一会再试
    "该厂商没有可用的卡密线路，请在「模型与密钥」中填写个人 API Key。": "Your pass does not cover this provider. Add a personal key in Models and keys.",  # 说明模型选择或密钥的使用方式
    "当前未绑定有效卡密，请使用 API Key 线路": "No active pass. Use your own API key.",  # 说明模型选择或密钥的使用方式
    "卡密已过期，可使用个人 API Key 或续费": "Pass expired. Use your own key or renew.",  # 说明模型选择或密钥的使用方式
    "卡密已停用": "Pass disabled",  # 授权和验证里“卡密已停用”的英文写法
    "账号已停用": "Account disabled",  # 授权和验证里“账号已停用”的英文写法
    "请求失败": "Request failed",  # 授权和验证里“请求失败”的英文写法
    "请求过于频繁，请稍后再试": "Too many requests. Try again later.",  # 提醒用户等一会再试
    "安装包超过 1 GB，请检查发行信息。": "Installer exceeds 1 GB. Check the release details.",  # 向用户说明安装和卸载的步骤
    "发行信息缺少下载地址。": "Download URL missing from this release.",  # 侧栏与菜单里“发行信息缺少下载地址。”的英文写法
    "发行信息缺少有效的 SHA-256 校验值，请联系管理员。": "Missing or invalid SHA-256 checksum. Contact support.",  # 侧栏与菜单中的补充说明
    "更新地址无效。": "Invalid update URL.",  # 侧栏与菜单里“更新地址无效。”的英文写法
    "版本信息不完整": "Incomplete version details",  # 侧栏与菜单里“版本信息不完整”的英文写法
    "模型返回了无效的流式数据": "Invalid streaming response from model",  # 说明模型选择或密钥的使用方式
    "服务端响应签名校验失败，请检查网络环境": "Invalid server signature. Check your connection.",  # 操作未完成时的原因提示
    "服务端响应签名无效，可能存在中间人篡改": "Invalid server signature. The response may have been tampered with.",  # 侧栏与菜单中的补充说明
    "新建对话": "New chat",  # 侧栏与菜单里“新建对话”的英文写法
    "助理   BETA": "Assistant   BETA",  # 侧栏与菜单里“助理   BETA”的英文写法
    "助理 BETA": "Assistant BETA",  # 侧栏与菜单里“助理 BETA”的英文写法
    "模型与密钥": "Models and keys",  # 侧栏与菜单里“模型与密钥”的英文写法
    "对话记录": "Chat history",  # 侧栏与菜单里“对话记录”的英文写法
    "工作目录": "Workspaces",  # 侧栏与菜单里“工作目录”的英文写法
    "收起侧栏": "Hide sidebar",  # 侧栏与菜单里“收起侧栏”的英文写法
    "展开侧栏": "Show sidebar",  # 侧栏与菜单里“展开侧栏”的英文写法
    "创建项目或添加已有文件夹": "Create a project or add an existing folder",  # 解释所选目录和文件的用途
    "卡密与授权": "Pass and license",  # 侧栏与菜单里“卡密与授权”的英文写法
    "未绑定卡密": "No pass linked",  # 侧栏与菜单里“未绑定卡密”的英文写法
    "使用自己的 API Key": "Use your own API key",  # 说明模型选择或密钥的使用方式
    "已登录 · 单设备": "Signed in · One device",  # 侧栏与菜单里“已登录 · 单设备”的英文写法
    "已登录 · 单设备保护中": "Signed in · Single-device protection",  # 说明登录步骤或当前登录状态
    "升级 / 兑换卡密": "Upgrade / Redeem a pass",  # 侧栏与菜单里“升级 / 兑换卡密”的英文写法
    "设置": "Settings",  # 侧栏与菜单里“设置”的英文写法
    "用户账户信息": "Account details",  # 侧栏与菜单里“用户账户信息”的英文写法
    "外观": "Appearance",  # 侧栏与菜单里“外观”的英文写法
    "浅色": "Light",  # 侧栏与菜单里“浅色”的英文写法
    "深色": "Dark",  # 侧栏与菜单里“深色”的英文写法
    "语言": "Language",  # 侧栏与菜单里“语言”的英文写法
    "退出登录": "Sign out",  # 侧栏与菜单里“退出登录”的英文写法
    "新对话": "New chat",  # 侧栏与菜单里“新对话”的英文写法
    "未命名对话": "Untitled chat",  # 聊天窗口里“未命名对话”的英文写法
    "复制对话": "Copy chat",  # 聊天窗口里“复制对话”的英文写法
    "对话": "Chat",  # 聊天窗口里“对话”的英文写法
    "工作": "Work",  # 聊天窗口里“工作”的英文写法
    "对话模式": "Chat mode",  # 聊天窗口里“对话模式”的英文写法
    "工作模式": "Work mode",  # 聊天窗口里“工作模式”的英文写法
    "消息输入框": "Message input",  # 聊天窗口里“消息输入框”的英文写法
    "添加文件和文件夹": "Add files and folders",  # 聊天窗口里“添加文件和文件夹”的英文写法
    "发送消息": "Send message",  # 聊天窗口里“发送消息”的英文写法
    "停止生成": "Stop generating",  # 聊天窗口里“停止生成”的英文写法
    "内容由 AI 生成，请核实重要信息": "AI can make mistakes. Check important information.",  # 聊天窗口中的补充说明
    "在选定目录中查找代码、修改文件或运行测试": "Find code, edit files or run tests in the selected folder",  # 聊天窗口中的补充说明
    "直接聊天，或选择工作目录开始处理项目": "Start a chat or choose a folder to work on a project",  # 解释所选目录和文件的用途
    "今天帮你做些什么？": "How can I help today?",  # 聊天窗口里“今天帮你做些什么？”的英文写法
    "描述任务，或粘贴需要处理的内容…": "Describe a task or paste content…",  # 聊天窗口中的补充说明
    "随意输入，或粘贴图片…": "Type a message or paste an image…",  # 聊天窗口里“随意输入，或粘贴图片…”的英文写法
    "选择目录": "Choose folder",  # 聊天窗口里“选择目录”的英文写法
    "选择工作目录并进入工作模式": "Select a folder to start working",  # 解释所选目录和文件的用途
    "今天": "Today",  # 聊天窗口里“今天”的英文写法
    "昨天": "Yesterday",  # 聊天窗口里“昨天”的英文写法
    "知道了": "OK",  # 聊天窗口里“知道了”的英文写法
    "登录已失效": "Session expired",  # 聊天窗口里“登录已失效”的英文写法
    "文件夹": "Folder",  # 聊天窗口里“文件夹”的英文写法
    "文件": "File",  # 聊天窗口里“文件”的英文写法
    "图片": "Image",  # 聊天窗口里“图片”的英文写法
    "已切换为深色模式": "Dark mode enabled",  # 聊天窗口里“已切换为深色模式”的英文写法
    "已切换为浅色模式": "Light mode enabled",  # 聊天窗口里“已切换为浅色模式”的英文写法
    "（需 Key）": " (key required)",  # 聊天窗口里“（需 Key）”的英文写法
    "该模型不可用": "Model unavailable",  # 聊天窗口里“该模型不可用”的英文写法
    "请先在「模型与密钥」中填写该厂商 API Key": "Enter the provider’s API key in Models and keys first.",  # 说明模型选择或密钥的使用方式
    "卡密": "Pass",  # 会话操作里“卡密”的英文写法
    "需 Key": "Key required",  # 会话操作里“需 Key”的英文写法
    "默认": "Default",  # 会话操作里“默认”的英文写法
    "✎   配置自定义模型": "✎   Configure models",  # 说明模型选择或密钥的使用方式
    "已配置 Key": "Connected",  # 会话操作里“已配置 Key”的英文写法
    "未配置 Key": "Key required",  # 会话操作里“未配置 Key”的英文写法
    "当前任务还在运行，请先停止或等待完成": "Stop the current task or wait for it to finish.",  # 会话操作中的补充说明
    "取消置顶": "Unpin",  # 会话操作里“取消置顶”的英文写法
    "置顶": "Pin",  # 会话操作里“置顶”的英文写法
    "重命名": "Rename",  # 会话操作里“重命名”的英文写法
    "复制": "Copy",  # 会话操作里“复制”的英文写法
    "复制工作目录": "Copy folder path",  # 会话操作里“复制工作目录”的英文写法
    "复制聊天内容": "Copy chat",  # 会话操作里“复制聊天内容”的英文写法
    "删除": "Delete",  # 会话操作里“删除”的英文写法
    "重命名对话": "Rename chat",  # 会话操作里“重命名对话”的英文写法
    "对话已删除": "Chat deleted",  # 会话操作里“对话已删除”的英文写法
    "删除对话": "Delete chat",  # 会话操作里“删除对话”的英文写法
    "确定删除这条本地对话记录？此操作不可撤销。": "Delete this local chat? This can’t be undone.",  # 执行操作前的确认文字
    "取消": "Cancel",  # 会话操作里“取消”的英文写法
    "工作目录不可用，请重新选择目录或切回对话模式": "Choose another folder or switch back to Chat.",  # 解释所选目录和文件的用途
    "无法开始任务": "Unable to start task",  # 会话操作里“无法开始任务”的英文写法
    "卡密线路已不可用": "Pass unavailable",  # 工作目录和工具权限里“卡密线路已不可用”的英文写法
    "本次未发送。再次发送将使用个人 API Key。": "Your message wasn’t sent. Sending again will use your personal API key.",  # 说明模型选择或密钥的使用方式
    "已允许本次操作": "Allowed this time",  # 工作目录和工具权限里“已允许本次操作”的英文写法
    "已拒绝本次操作": "Request denied",  # 工作目录和工具权限里“已拒绝本次操作”的英文写法
    "确认执行命令": "Allow command?",  # 工作目录和工具权限里“确认执行命令”的英文写法
    "确认文件修改": "Allow file changes?",  # 工作目录和工具权限里“确认文件修改”的英文写法
    "拒绝": "Deny",  # 工作目录和工具权限里“拒绝”的英文写法
    "允许": "Allow",  # 工作目录和工具权限里“允许”的英文写法
    "已请求停止，等待模型响应结束…": "Stopping after the current response…",  # 说明模型选择或密钥的使用方式
    "正在处理…": "Working…",  # 工作目录和工具权限里“正在处理…”的英文写法
    "我：": "Me: ",  # 工作目录和工具权限里“我：”的英文写法
    "这条对话还没有内容": "This chat is empty.",  # 工作目录和工具权限里“这条对话还没有内容”的英文写法
    "已复制聊天内容": "Chat copied",  # 工作目录和工具权限里“已复制聊天内容”的英文写法
    "已复制工作目录": "Folder path copied",  # 工作目录和工具权限里“已复制工作目录”的英文写法
    "添加": "Add",  # 工作目录和工具权限里“添加”的英文写法
    "添加文件": "Add files",  # 工作目录和工具权限里“添加文件”的英文写法
    "添加文件夹": "Add folder",  # 工作目录和工具权限里“添加文件夹”的英文写法
    "目录不存在，请重新选择": "Folder not found. Choose another one.",  # 工作目录和工具权限里“目录不存在，请重新选择”的英文写法
    "创建项目": "Create project",  # 工作目录和工具权限里“创建项目”的英文写法
    "在此新建对话": "New chat here",  # 工作目录和工具权限里“在此新建对话”的英文写法
    "在资源管理器中打开": "Open in File Explorer",  # 工作目录和工具权限里“在资源管理器中打开”的英文写法
    "任务结束后再切换工作目录": "Wait for the task to finish before switching folders.",  # 解释所选目录和文件的用途
    "选择工作目录": "Select workspace",  # 工作目录和工具权限里“选择工作目录”的英文写法
    "此电脑": "This PC",  # 工作目录和工具权限里“此电脑”的英文写法
    "选择已有文件夹…": "Choose existing folder…",  # 工作目录和工具权限里“选择已有文件夹…”的英文写法
    "创建项目…": "Create project…",  # 工作目录和工具权限里“创建项目…”的英文写法
    "对话模式只使用聊天内容和你添加的附件。选定目录后进入工作模式，可以读取和修改项目文件。运行测试、构建或 Git 命令时，每次都需要你的确认。": "Chat uses only your messages and attachments. Choose a folder to let Work mode read and edit project files. Tests, builds and Git commands always require your approval.",  # 执行操作前的确认文字
    "已切换为自动批准写入": "File edits will be approved automatically",  # 工作目录和工具权限里“已切换为自动批准写入”的英文写法
    "已切换为写文件前确认": "You’ll be asked before file edits",  # 工作目录和工具权限里“已切换为写文件前确认”的英文写法
    "自动批准": "Auto-approve",  # 工作目录和工具权限里“自动批准”的英文写法
    "默认权限": "Ask first",  # 工作目录和工具权限里“默认权限”的英文写法
    "切换为写入前确认": "Ask before editing files",  # 工作目录和工具权限里“切换为写入前确认”的英文写法
    "切换为自动批准写入": "Automatically approve edits",  # 工作目录和工具权限里“切换为自动批准写入”的英文写法
    "卡密已被封禁": "Pass suspended",  # 任务状态里“卡密已被封禁”的英文写法
    "可使用个人 API Key": "Use a personal API key",  # 说明模型选择或密钥的使用方式
    "卡密有效 · 到期 ": "Active · Expires ",  # 任务状态里“卡密有效 · 到期”的英文写法
    "卡密已过期": "Pass expired",  # 任务状态里“卡密已过期”的英文写法
    "可使用个人 API Key 或续费": "Use your own key or renew",  # 说明模型选择或密钥的使用方式
    "卡密尾号 ": "Pass ending in ",  # 任务状态里“卡密尾号”的英文写法
    "卡密即将到期": "Your pass expires soon",  # 任务状态里“卡密即将到期”的英文写法
    "可在「模型与密钥」中配置个人 API Key 继续使用，或续费恢复卡密线路。": "Add a personal API key in Models and keys or renew your pass.",  # 说明模型选择或密钥的使用方式
    "请等待当前任务结束或先停止任务": "Stop the current task or wait for it to finish.",  # 任务状态中的补充说明
    "账户已注销，已退出登录。": "Your account was deleted. You’ve been signed out.",  # 说明登录步骤或当前登录状态
    "设置已保存": "Settings saved",  # 任务状态里“设置已保存”的英文写法
    "任务运行中，请先停止": "Stop the task first.",  # 任务状态里“任务运行中，请先停止”的英文写法
    "确定退出当前账号？下次使用需要重新登录。": "Sign out now? You’ll need to sign in again next time.",  # 执行操作前的确认文字
    "正在处理账户请求，请稍后再关闭": "Wait for the account request to finish before closing.",  # 任务状态中的补充说明
    "正在停止任务，请等待网络请求结束后再关闭": "Stopping. Wait for the network request to finish before closing.",  # 任务状态中的补充说明
    "请填写有效的项目名称，不要包含路径或特殊字符。": "Enter a project name without a path or special characters.",  # 任务状态中的补充说明
    "该名称已存在。要使用已有文件夹，请点击「添加」。": "That name already exists. Choose Add folder to use an existing folder.",  # 说明如何使用这个入口
    "关闭": "Close",  # 附件操作里“关闭”的英文写法
    "项目名称": "Project name",  # 附件操作里“项目名称”的英文写法
    "对话名称": "Chat name",  # 附件操作里“对话名称”的英文写法
    "源文件夹": "Source folder",  # 附件操作里“源文件夹”的英文写法
    "保存": "Save",  # 附件操作里“保存”的英文写法
    "使用已有文件夹  ": "Existing folder  ",  # 附件操作里“使用已有文件夹”的英文写法
    "新建于  ": "Create in  ",  # 附件操作里“新建于”的英文写法
    "移除选择": "Clear selection",  # 附件操作里“移除选择”的英文写法
    "添加项目": "Add project",  # 附件操作里“添加项目”的英文写法
    "添加已有文件夹": "Add existing folder",  # 附件操作里“添加已有文件夹”的英文写法
    "请输入名称": "Enter a name.",  # 附件操作里“请输入名称”的英文写法
    "文件夹不存在，请重新选择。": "Folder not found. Choose another one.",  # 解释所选目录和文件的用途
    "展开": "Expand",  # 附件操作里“展开”的英文写法
    "收起": "Collapse",  # 附件操作里“收起”的英文写法
    "点击复制图片": "Click to copy image",  # 附件操作里“点击复制图片”的英文写法
    "仅发送顶层清单": "Only the top-level listing will be sent",  # 附件操作里“仅发送顶层清单”的英文写法
    "移除附件": "Remove attachment",  # 附件操作里“移除附件”的英文写法
    "移除 ": "Remove ",  # 附件操作里“移除”的英文写法
    "粘贴的图片": "Pasted image",  # 附件操作里“粘贴的图片”的英文写法
    "图片过大，请减少图片数量或裁剪后再试": "Use fewer or smaller images.",  # 附件操作中的补充说明
    "请选择本地文件或文件夹": "Choose a local file or folder.",  # 解释所选目录和文件的用途
    "图片尺寸过大或无法识别": "Image too large or unrecognized.",  # 操作未完成时的原因提示
    "无法读取图片，请换用 PNG 或 JPG": "Cannot read this image. Try PNG or JPG.",  # 操作未完成时的原因提示
    "每条消息最多添加 6 个附件": "You can attach up to 6 items per message.",  # 附件操作中的补充说明
    "附件文本过长，请拆分发送或直接在工作目录中引用": "Attachment text is too long. Split it or reference it in the workspace.",  # 解释所选目录和文件的用途
    "返回应用": "Back to app",  # 附件操作里“返回应用”的英文写法
    "搜索设置": "Search settings",  # 账户设置里“搜索设置”的英文写法
    "账户": "Account",  # 账户设置里“账户”的英文写法
    "应用": "App",  # 账户设置里“应用”的英文写法
    "常规": "General",  # 账户设置里“常规”的英文写法
    "没有匹配的设置": "No matching settings",  # 账户设置里“没有匹配的设置”的英文写法
    "未登录": "Signed out",  # 账户设置里“未登录”的英文写法
    "未设置": "Not set",  # 账户设置里“未设置”的英文写法
    "查看你的账户详情": "View your account details",  # 账户设置里“查看你的账户详情”的英文写法
    "详细信息": "Details",  # 账户设置里“详细信息”的英文写法
    "姓名": "Name",  # 账户设置里“姓名”的英文写法
    "注册时填写的名字": "Name used at registration",  # 账户设置里“注册时填写的名字”的英文写法
    "电子邮箱": "Email",  # 账户设置里“电子邮箱”的英文写法
    "用于登录和接收验证码": "Used for sign-in and verification",  # 账户设置里“用于登录和接收验证码”的英文写法
    "管理卡密": "Manage pass",  # 账户设置里“管理卡密”的英文写法
    "卡密套餐": "Pass plan",  # 账户设置里“卡密套餐”的英文写法
    "当前账户的授权状态": "Your current license",  # 账户设置里“当前账户的授权状态”的英文写法
    "卡密尾号": "Pass ending",  # 账户设置里“卡密尾号”的英文写法
    "最近兑换的卡密后四位": "Last four characters of your latest code",  # 账户设置里“最近兑换的卡密后四位”的英文写法
    "到期时间": "Expires",  # 账户设置里“到期时间”的英文写法
    "卡密有效期": "Pass expiration date",  # 账户设置里“卡密有效期”的英文写法
    "账户管理": "Account management",  # 账户设置里“账户管理”的英文写法
    "删除账户": "Delete account",  # 账户设置里“删除账户”的英文写法
    "永久删除账户及其服务端数据": "Permanently delete your account and its server data",  # 账户设置里“永久删除账户及其服务端数据”的英文写法
    "兑换后，卡密将绑定到当前账户。": "Redeeming a pass links it to this account.",  # 卡密兑换时显示的说明
    "绑定账户": "Linked account",  # 账户设置里“绑定账户”的英文写法
    "请核对电子邮箱": "Check your email address",  # 账户设置里“请核对电子邮箱”的英文写法
    "当前授权状态": "Current license",  # 账户设置里“当前授权状态”的英文写法
    "输入卡密": "Enter pass code",  # 账户设置里“输入卡密”的英文写法
    "兑换卡密": "Redeem",  # 注销和邮箱确认里“兑换卡密”的英文写法
    "确认删除账户": "Confirm account deletion",  # 注销和邮箱确认里“确认删除账户”的英文写法
    "删除后无法恢复，请先核对账户和剩余权益。": "This cannot be undone. Check the account and remaining benefits first.",  # 操作未完成时的原因提示
    "即将注销的账户": "Account to delete",  # 注销和邮箱确认里“即将注销的账户”的英文写法
    "注销后，所有设备都会退出登录。账户资料、服务端使用记录和卡密授权将被删除，剩余天数作废，已兑换的卡密不能再次使用。": "All devices will be signed out. Your account, server usage history and license will be deleted. Remaining days will be lost. Redeemed codes cannot be reused.",  # 卡密兑换时显示的说明
    "本机的项目文件、聊天记录、个人密钥和设置会保留。": "Local project files, chats, personal keys and settings will remain on this device.",  # 注销和邮箱确认中的补充说明
    "我已了解，继续": "I understand, continue",  # 注销和邮箱确认里“我已了解，继续”的英文写法
    "验证并永久删除": "Verify and permanently delete",  # 注销和邮箱确认里“验证并永久删除”的英文写法
    "请使用注册邮箱接收验证码。": "Use your registered email to receive a code.",  # 与邮箱有关的界面提示
    "验证码收件人": "Send code to",  # 注销和邮箱确认里“验证码收件人”的英文写法
    "当前账户的电子邮箱": "Your account email",  # 注销和邮箱确认里“当前账户的电子邮箱”的英文写法
    "6 位邮箱验证码": "6-digit email code",  # 注销和邮箱确认里“6 位邮箱验证码”的英文写法
    "发送验证码": "Send code",  # 注销和邮箱确认里“发送验证码”的英文写法
    "请手动输入「注销」，确认放弃剩余卡密权益并永久删除此账户。": "Type DELETE to forfeit any remaining pass benefits and permanently delete this account.",  # 确认注销前说明会失去哪些数据
    "注销": "DELETE",  # 注销和邮箱确认里“注销”的英文写法
    "确认永久删除": "Delete permanently",  # 注销和邮箱确认里“确认永久删除”的英文写法
    "日卡": "Day pass",  # 注销和邮箱确认里“日卡”的英文写法
    "月卡": "Monthly pass",  # 注销和邮箱确认里“月卡”的英文写法
    "年卡": "Annual pass",  # 注销和邮箱确认里“年卡”的英文写法
    "已过期": "Expired",  # 注销和邮箱确认里“已过期”的英文写法
    "已停用": "Disabled",  # 注销和邮箱确认里“已停用”的英文写法
    "重新发送": "Resend",  # 注销和邮箱确认里“重新发送”的英文写法
    "服务器返回异常，请稍后重试。": "Invalid server response. Try again later.",  # 注销和邮箱确认中的补充说明
    "验证码已发送": "Verification code sent",  # 注销和邮箱确认里“验证码已发送”的英文写法
    "兑换成功": "Pass redeemed",  # 注销和邮箱确认里“兑换成功”的英文写法
    "未能确认操作结果，请核对账户状态。": "Could not confirm the result. Check your account.",  # 执行操作前的确认文字
    "调整文字大小、控件间距和工作目录。": "Adjust the language, text size, spacing and workspace.",  # 解释所选目录和文件的用途
    "界面字号": "Interface text",  # 偏好设置里“界面字号”的英文写法
    "聊天字号": "Chat text",  # 偏好设置里“聊天字号”的英文写法
    "控件与间距": "Controls and spacing",  # 偏好设置里“控件与间距”的英文写法
    "界面文字预览": "Interface preview",  # 偏好设置里“界面文字预览”的英文写法
    "这是一段聊天内容。": "This is a sample message.",  # 偏好设置里“这是一段聊天内容。”的英文写法
    "恢复默认大小": "Reset sizes",  # 偏好设置里“恢复默认大小”的英文写法
    "选择…": "Browse…",  # 偏好设置里“选择…”的英文写法
    "自动批准文件写入与修改": "Automatically approve file writes and edits",  # 偏好设置里“自动批准文件写入与修改”的英文写法
    "文件工具限于工作目录。执行命令需逐次确认，命令可以访问目录外的文件和网络。": "File tools stay inside your workspace. Commands always require approval and can access other files and the network.",  # 执行操作前的确认文字
    "设置在这台设备上使用的个人 API Key。": "Set up personal API keys for this device.",  # 说明模型选择或密钥的使用方式
    "输入 API Key": "Enter API key",  # 偏好设置里“输入 API Key”的英文写法
    "保存设置": "Save settings",  # 偏好设置里“保存设置”的英文写法
    "工作目录不存在，请重新选择": "Workspace not found. Choose another folder.",  # 解释所选目录和文件的用途
    "Yvxin Agent · 登录": "Yvxin Agent · Sign in",  # 说明登录步骤或当前登录状态
    "多模型 AI 编程与文件处理智能体。\n让模型真正读取、修改你的项目文件。": "Work with multiple AI models to read and edit files in your projects.",  # 说明模型选择或密钥的使用方式
    "·  本地文件读写 / 精确替换": "·  Read, edit and replace local text",  # 偏好设置中的补充说明
    "·  卡密与 API Key 双线路": "·  Use a pass or your own API key",  # 说明模型选择或密钥的使用方式
    "·  单账号单设备登录保护": "·  One device per account",  # 说明登录步骤或当前登录状态
    "© 2026 广州市 | 南沙区 | huangyvxin个人版权所有": "© 2026 huangyvxin · Nansha, Guangzhou",  # 登录和版本更新中的补充说明
    "登录": "Sign in",  # 登录和版本更新里“登录”的英文写法
    "点击下方按钮后，会在系统浏览器中打开登录页。\n登录完成会自动回到这里，无需手动确认。": "Sign in through your browser. You’ll return to the app automatically.",  # 执行操作前的确认文字
    "打开浏览器登录": "Sign in with browser",  # 登录和版本更新里“打开浏览器登录”的英文写法
    "下载更新": "Download update",  # 登录和版本更新里“下载更新”的英文写法
    "客服邮箱 huangyvxinhuang@gmail.com": "Support · huangyvxinhuang@gmail.com",  # 与邮箱有关的界面提示
    "登录流程": "How to sign in",  # 登录和版本更新里“登录流程”的英文写法
    "点击按钮，在浏览器中打开登录页": "Open the sign-in page in your browser.",  # 说明如何使用这个入口
    "使用账号密码或邮箱验证码登录": "Use your password or an email code.",  # 与邮箱有关的界面提示
    "客户端自动完成授权并进入主界面": "Your workspace opens automatically.",  # 登录和版本更新中的补充说明
    "还没有账号？在浏览器登录页点击「立即注册」，验证邮箱后即可使用。": "New here? Select Sign up in your browser and verify your email.",  # 说明如何使用这个入口
    "检查版本": "Check for updates",  # 登录和版本更新里“检查版本”的英文写法
    "正在检查版本…": "Checking for updates…",  # 登录和版本更新里“正在检查版本…”的英文写法
    "应用更新": "Update required",  # 登录和版本更新里“应用更新”的英文写法
    "立即更新": "Update now",  # 登录和版本更新里“立即更新”的英文写法
    "重新检查版本": "Check again",  # 登录和版本更新里“重新检查版本”的英文写法
    "正在更新…": "Updating…",  # 登录和版本更新里“正在更新…”的英文写法
    "正在恢复上次登录…": "Restoring your session…",  # 登录和版本更新里“正在恢复上次登录…”的英文写法
    "服务器设置": "Server settings",  # 登录和版本更新里“服务器设置”的英文写法
    "服务器地址（仅内网调试使用）：": "Server URL (LAN testing only)",  # 登录和版本更新中的补充说明
    "地址错误": "Invalid address",  # 登录和版本更新里“地址错误”的英文写法
    "服务器地址必须以 http:// 或 https:// 开头": "The server URL must start with http:// or https://",  # 登录和版本更新中的补充说明
    "服务器地址已更新": "Server address updated",  # 登录和卡密状态里“服务器地址已更新”的英文写法
    "无法打开默认浏览器，请重试。": "Could not open your browser. Try again.",  # 操作未完成时的原因提示
    "等待登录…": "Waiting for sign-in…",  # 登录和卡密状态里“等待登录…”的英文写法
    "请在浏览器中完成登录。": "Finish signing in through your browser.",  # 说明登录步骤或当前登录状态
    "正在授权…": "Authorizing…",  # 登录和卡密状态里“正在授权…”的英文写法
    "正在完成授权…": "Completing sign-in…",  # 登录和卡密状态里“正在完成授权…”的英文写法
    "与登录网页的连接已中断，请重新打开浏览器登录。": "Connection to the sign-in page lost. Sign in again.",  # 说明登录步骤或当前登录状态
    "本次登录已过期，可以重新打开浏览器登录。": "Sign-in expired. Open the browser to try again.",  # 说明登录步骤或当前登录状态
    "校验通过，请确认 Windows 安装授权。": "Verified. Approve the Windows installation prompt.",  # 执行操作前的确认文字
    "已取消安装。": "Installation cancelled.",  # 登录和卡密状态里“已取消安装。”的英文写法
    "下载中断，请检查网络后重试。": "Download interrupted. Check your connection and retry.",  # 登录和卡密状态中的补充说明
    "无法保存更新，请检查磁盘空间和目录权限。": "Cannot save the update. Check disk space and permissions.",  # 操作未完成时的原因提示
    "安装包校验失败，请重新检查版本。": "Installer verification failed. Check for updates again.",  # 操作未完成时的原因提示
    "请从已安装的 Yvxin Agent 中执行更新。": "Run the update from an installed copy of Yvxin Agent.",  # 向用户说明安装和卸载的步骤
    "登录状态已失效，请重新登录": "Session expired. Sign in again.",  # 说明登录步骤或当前登录状态
    "卡密不存在，请核对后重试": "Pass not found. Check the code.",  # 登录和卡密状态里“卡密不存在，请核对后重试”的英文写法
    "该卡密已被使用": "This pass has already been redeemed.",  # 登录和卡密状态里“该卡密已被使用”的英文写法
    "验证码已过期，请重新获取": "Code expired. Request another code.",  # 提醒重新获取已过期的验证码
    "验证码已失效，请重新获取": "Invalid code. Request another code.",  # 提醒重新获取已过期的验证码
    "验证码尝试次数过多，请重新获取": "Too many attempts. Request another code.",  # 登录和卡密状态中的补充说明
}  # 固定文案在这里列完


def set_language(value):  # 切换客户端显示语言
    global _language  # 所有窗口共用同一份语言设置
    _language = "en" if value == "en" else "zh-CN"  # 只认英文选项，其他值都用中文


def english():  # 检查当前是否显示英文
    return _language == "en"  # 选了英文才返回真


def tr(text):  # 按当前语言处理一条界面文案
    if not english() or not text:  # 中文界面和空文本都不用翻译
        return text  # 保留传入的文字
    if text in EN:  # 先找有没有完全相同的中文
        return EN[text]  # 直接使用现成的译文
    if match := re.fullmatch(r"剩余 (\d+) 天", text):  # 从剩余天数里取出数字
        days = match[1]  # 记下天数，下面据此决定单复数
        return days + (" day left" if days == "1" else " days left")  # 只剩一天时用单数
    if match := re.fullmatch(r"验证码错误，还可尝试 (\d+) 次", text):  # 提取验证码剩余尝试次数
        return f"Incorrect code. Attempts left: {match[1]}."  # 英文提醒里保留次数
    if match := re.fullmatch(r"卡密兑换成功，有效期至 (.+)", text):  # 从兑换结果里取出到期时间
        return f"Pass redeemed. Valid until {match[1]}."  # 保留服务端给出的实际日期
    if text.endswith("更新后即可继续使用。安装完成后将自动打开应用。"):  # 识别必须升级才能继续的提示
        return text.split("\n")[0] + "\n\nUpdate to continue. The app will reopen automatically."  # 保留首行版本信息，翻译后面的说明
    if text.startswith("无法验证发行版本。"):  # 识别版本检查失败的提示
        return ("Unable to check for updates. Check your network and server URL.\n"  # 先给出网络排查建议
                + text.split("\n")[1] + "\nPress Ctrl+Shift+S to change the URL.")  # 保留原始错误详情和修改地址的快捷键
    if match := re.fullmatch(r"发件服务器已接受验证码邮件，收件地址为 (.+)。验证码 (\d+) 分钟内有效。若未收到，请检查垃圾邮件和邮箱地址。", text):  # 从发信结果里提取邮箱和时间限制
        return f"Code sent to {match[1]}. Valid for {match[2]} minutes. Check your spam folder if needed."  # 用原邮箱和有效期拼出提示
    for start, translation in (("卡密已被封禁，原因：", "Pass suspended. Reason: "),  # 封禁说明只翻译开头，保留具体原因
                               ("连接模型服务失败：", "Cannot connect to model: "),  # 模型连接错误后面还会跟具体报错
                               ("无法连接服务器：", "Connection failed: "),  # 服务端连接失败时保留原始错误
                               ("正在下载  ", "Downloading  "),  # 下载进度的数字单独保留
                               ("已切换模型：", "Model: ")):  # 模型名不用跟着翻译
        if text.startswith(start):  # 确认这条消息以已知提示开头
            return translation + text[len(start):]  # 只替换前缀，拼回后面的内容
    return text  # 没有合适译文就用原文

