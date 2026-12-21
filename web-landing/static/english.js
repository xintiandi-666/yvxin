// Local, reversible translations. Store references only to matching UI copy.
// Never replace form controls, change their values or send text to another service.
(() => {
  const strings = {
    "Yvxin agent · 开箱即用（预览版）": "Yvxin Agent · Ready to use (Preview)",
    "跳到主要内容": "Skip to content",
    "首页": "Home",
    "功能": "Features",
    "定价": "Pricing",
    "界面": "Screens",
    "下载": "Download",
    "预览版": "Preview",
    "开箱即用": "Ready to go",
    "无论处理日常工作、编写代码，还是构建自己的 project，都可以从这里开始。": "Start here for everyday tasks, coding, or a project of your own.",
    "下载 Windows 版": "Download for Windows",
    "查看功能": "Explore features",
    "Windows 10 / 11 · 自带 API Key 或使用卡密": "Windows 10 / 11 · Use your own API key or a pass",
    "Yvxin agent 能结合上下文，自主完成各项任务。": "Yvxin Agent uses the context of your conversation to work through tasks on its own.",
    "项目开源，你可以自行拓展 Agent 能力。": "It’s open source, so you can add the capabilities you need.",
    "工作台一览": "Inside the workspace",
    "查看全部界面 ↗": "View all screens ↗",
    "示例对话 · 排查订单金额的精度问题": "Example chat · Tracking down an order total that’s off by a cent",
    "使用示例": "Example",
    "订单总额怎么多了一分钱？": "Why is this order a cent over?",
    "把订单明细、实际金额和预期金额贴进对话框。": "Paste the order details, the actual total, and the expected total into the chat.",
    "找到算钱的那段代码": "Find the calculation",
    "让它顺着订单总额这个字段往回查，看看单价、折扣和运费分别在哪一步参与计算。": "Ask the agent to trace the order total back through the code and show where prices, discounts, and shipping come in.",
    "核对取整规则": "Check the rounding rules",
    "每件商品先四舍五入，还是合计后再四舍五入？告诉它店里的结算规则，检查改动后再确认写入。": "Do you round each item or the final total? Explain your store’s policy and review the proposed changes before approving them.",
    "用这笔订单补个测试": "Turn the order into a test",
    "让它把这笔订单写成测试用例。以后再改折扣算法，跑一次测试就能核对这笔账。": "Ask the agent to write a test for this order. Run it again next time you change how discounts work.",
    "Windows 10 / 11 · 64 位": "Windows 10 / 11 · 64-bit",
    "Yvxin Agent 桌面版": "Yvxin Agent for desktop",
    "获取 Windows 客户端": "Get the Windows app",
    "Windows 编程助手": "Coding assistant for Windows",
    "联系我们 ↗": "Contact us ↗",
    "© 2026 huangyvxin · 广州市南沙区": "© 2026 huangyvxin · Nansha, Guangzhou",
    "功能介绍": "Features",
    "下载客户端": "Download the app",
    "账户设置": "Account settings",
    "主导航": "Main navigation",
    "在 GitHub 查看 Yvxin Agent 源码（新标签页）": "View the Yvxin Agent source on GitHub (opens in a new tab)",
    "深色工作台，左侧按项目列出会话，输入框上方可以切换对话和工作模式": "Dark workspace with chats grouped by project on the left and a Chat or Work mode selector above the composer",
    "页脚导航": "Footer navigation",
    "功能介绍 · Yvxin Agent": "Features · Yvxin Agent",
    "先聊思路，再动手改": "Talk it through, then make changes",
    "在对话模式里问清楚报错的原因。要查项目代码时，点输入框上方的「选择目录」进入工作模式，继续同一条对话。": "Ask about an error in Chat mode. To look at your project’s code, choose a folder above the message box and continue the same conversation in Work mode.",
    "01 / 文件工具": "01 / File tools",
    "能对文件做哪些操作？": "What can the agent do with files?",
    "查看目录": "Browse folders",
    "浏览项目中的文件与子目录，了解代码如何组织。": "Explore the files and subfolders in a project to see how the code is organized.",
    "读取文件": "Read files",
    "可以指定只读某几行，比如报错位置的前后 20 行。": "Ask for a specific range, such as the 20 lines before and after an error.",
    "搜索内容": "Search a project",
    "按文件名查找，或在多个文件里搜索函数名、报错信息等内容。": "Find files by name or search across them for a function or an error message.",
    "创建与修改": "Create and edit",
    "新建文件或替换一段代码。默认每次写入前都会询问你，也可以在设置里开启自动批准。": "Create a file or replace a block of code. By default, the app asks before writing each change. You can turn on automatic approval in Settings.",
    "02 / 模型与会话": "02 / Models and chats",
    "选模型，查看执行记录": "Choose a model and review its work",
    "在哪儿切换模型？": "How do I switch models?",
    "点击输入框右下角的模型名，就能查看和切换可用模型。客户端支持 DeepSeek、OpenAI、Gemini 和 GLM。": "Click the model name at the bottom right of the message box to see available models. The app supports DeepSeek, OpenAI, Gemini, and GLM.",
    "有卡密时，客户端优先使用平台已开通的模型。其他模型可用自己的 API Key，卡密到期后个人密钥仍可使用。": "An active pass covers the models included in your plan. You can use your own API key for other models and keep using it after your pass expires.",
    "上次的会话在哪儿？": "Where are my previous chats?",
    "普通聊天在「对话」下，工作会话跟着项目走。点目录名展开列表，右键点会话可以置顶、重命名或复制聊天内容。": "Find regular chats under Chats and work sessions under each project. Click a folder to expand it. Right-click a chat to pin it, rename it, or copy the conversation.",
    "怎么知道它改了什么？": "How do I see what changed?",
    "对话里会显示它读了哪些文件、执行了哪些操作。你可以随时停止任务，下次在这台电脑上打开原来的对话接着做。": "The chat shows which files the agent read and what it did. You can stop a task at any time and return to the conversation on this computer.",
    "查看卡密价格 →": "See pass prices →",
    "03 / 文件与隐私": "03 / Files and privacy",
    "哪些内容会发给模型？": "What does the model receive?",
    "对话和相关文件片段": "Messages and relevant file excerpts",
    "对话模式只会使用消息和你主动添加的附件。工作模式还可以读取所选目录里的文件，将相关片段发给模型。运行命令前会单独询问，命令可能访问目录外的文件。": "Chat mode only uses your messages and the attachments you add. Work mode can also read files in the selected folder and send relevant excerpts to the model. Commands can access files outside that folder, so the app asks before running each one.",
    "本机保存的数据": "What stays on this computer",
    "对话记录和设置保存在当前 Windows 用户的数据目录里。客户端会在本机加密保存 API Key 和登录令牌。": "The app stores chats and settings in your Windows user data folder. It encrypts API keys and sign-in tokens on this computer.",
    "卡密价格与购买方式 · Yvxin Agent": "Pricing and purchases · Yvxin Agent",
    "卡密价格": "Pass pricing",
    "客户端免费下载。用自己的 API Key 无需买卡，费用由模型厂商收取。使用平台提供的模型，请先购买并兑换卡密。": "The app is free to download. With your own API key, you pay your model provider directly. To use models through our service, buy and redeem a pass.",
    "选购卡密": "Choose a pass",
    "已有卡密？": "Already have a code?",
    "查看客户端兑换步骤 →": "How to redeem it in the app →",
    "日卡": "Day pass",
    "联系管理员购买": "Contact admin to buy",
    "月卡": "Monthly pass",
    "年卡": "Annual pass",
    "购买前请向客服确认可用模型和调用额度。收到卡密后，在客户端打开「卡密与授权」，核对邮箱后兑换。": "Check model availability and usage limits with support before buying. Once you receive your code, open Pass and license in the app and check your email address before redeeming it.",
    "已有 API Key？": "Have an API key?",
    "打开客户端的「设置」，在对应模型厂商下填入你的 API Key。": "Open Settings in the app and enter your API key under the corresponding provider.",
    "下载客户端 →": "Download the app →",
    "常见问题": "Frequently asked questions",
    "买了卡，还需要填 API Key 吗？": "Do I need an API key if I buy a pass?",
    "卡密有效期内，客户端会优先使用平台已开通的模型。要用其他模型，需要填写对应厂商的个人 API Key。": "The app uses your pass for covered models while it’s active. For other models, enter your own API key for the relevant provider.",
    "卡密到期后，还能用自己的 Key 吗？": "Can I still use my key when my pass expires?",
    "可以。到期后仍可使用自己的 API Key。想继续用平台提供的模型，再兑换一张卡即可。": "Yes. Your own API key continues to work. To keep using models through our service, redeem another pass.",
    "更换电脑时，需要做什么？": "What if I switch computers?",
    "账号有设备绑定限制。更换电脑前请联系客服处理设备解绑，避免反复尝试登录触发限制。": "Each account is linked to one device. Ask support to unlink it before switching computers. Repeated sign-in attempts can temporarily lock your account.",
    "购买或兑换遇到问题？": "Trouble buying or redeeming a pass?",
    "发邮件联系客服": "Email support",
    "客户端界面 · Yvxin Agent": "App screenshots · Yvxin Agent",
    "客户端界面": "App screenshots",
    "01 / 工作模式": "01 / Work mode",
    "查看订单金额的修复过程": "Follow a fix for an order total",
    "点目录名或箭头，展开这个项目的会话。输入框里的「＋」可以加文件或文件夹，也可以直接粘贴截图。": "Click a folder or its arrow to see that project’s chats. Use the plus button to attach files or folders, or paste a screenshot directly into the message box.",
    "深色模式 · 点击图片查看原图": "Dark mode · Click an image to view it full size",
    "02 / 对话模式": "02 / Chat mode",
    "直接提问，随时切换模型": "Ask a question and switch models",
    "对话模式下，模型不会自行读取电脑里的文件。点输入框右下角的模型名称，就能查看和切换可用模型。": "In Chat mode the model can’t browse your computer on its own. Click the model name at the bottom right of the message box to see available models and switch between them.",
    "深色模式 · 实际可用模型取决于密钥与授权状态": "Dark mode · Available models depend on your keys and pass",
    "03 / 创建项目": "03 / Projects",
    "新建项目，或添加已有文件夹": "Create a project or add a folder",
    "点工作目录旁的「＋」，填入名称，默认在你的 Windows 用户文件夹下新建项目。已有项目可以直接选「添加文件夹」。": "Click the plus button next to Working folders and name your project. New projects go in your Windows home folder by default. Choose Add folder to use an existing project.",
    "深色模式 · 添加已有文件夹不会移动原文件": "Dark mode · Adding a folder leaves your files in place",
    "04 / 账户设置": "04 / Account settings",
    "查看卡密尾号和到期时间": "Check your pass code and expiry",
    "点左下角头像，选择「用户账户信息」。要兑换新卡，点「管理卡密」，核对邮箱后输入卡密即可。": "Click your avatar at the bottom left and open Account information. To redeem a new pass, choose Manage pass, check your email address, and enter the code.",
    "深色模式 · 点击「返回应用」可继续之前的对话": "Dark mode · Back to app returns you to your conversation",
    "查看工作台完整截图（新窗口）": "Open the full workspace screenshot in a new tab",
    "深色工作台中修复订单金额精度、修改文件与运行测试的示例": "Dark workspace showing a fix for a rounding error, file edits, and test results",
    "查看模型选择完整截图（新窗口）": "Open the full model picker screenshot in a new tab",
    "深色工作台中的模型选择面板，列出四家厂商的八个模型": "Model picker showing eight models from four providers in dark mode",
    "查看创建项目完整截图（新窗口）": "Open the full project setup screenshot in a new tab",
    "创建项目窗口中显示项目名称、默认保存位置和添加文件夹按钮": "Project setup with a project name, default location, and Add folder button",
    "查看账户设置完整截图（新窗口）": "Open the full account settings screenshot in a new tab",
    "账户页显示注册姓名、电子邮箱、卡密套餐、卡密尾号、到期时间和返回应用按钮": "Account settings showing the name, email, pass, last four characters of the code, expiry date, and Back to app button",
    "下载 Windows 客户端 · Yvxin Agent": "Download for Windows · Yvxin Agent",
    "桌面客户端 / WINDOWS": "Desktop app / Windows",
    "Windows 版": "for Windows",
    "可以直接聊天，也可以选一个项目文件夹，切到工作模式查代码、排查报错或修改文件。": "Start a chat or choose a project folder to inspect code, troubleshoot errors, and edit files in Work mode.",
    "64 位安装包": "64-bit installer",
    "适用于 Windows 10 / 11。": "For Windows 10 and 11.",
    "客户端工作台": "Desktop workspace",
    "观看演示视频": "Watch the demo",
    "深色模式 · 工作演示": "Dark mode · Work mode demo",
    "查看界面": "View screens",
    "运行环境": "System requirements",
    "模型接入": "Model access",
    "自带 API Key 或使用卡密": "Use an API key or a pass",
    "文件修改": "File changes",
    "默认逐次确认，可设置自动批准": "Review each edit or enable automatic approval",
    "开始使用": "Getting started",
    "安装与首次登录": "Install and sign in",
    "首次使用需要联网并登录账号。": "You’ll need an internet connection to sign in the first time.",
    "安装客户端": "Install the app",
    "打开下载的安装包，确认系统权限提示。默认安装到": "Open the installer and approve the Windows prompt. The default installation folder is",
    "登录并连接模型": "Sign in and connect a model",
    "在浏览器中登录后，回到客户端。打开「模型与密钥」填写 API Key，或在「卡密与授权」里兑换卡密。": "Sign in through your browser, then return to the app. Enter your API key under Models & Keys or redeem a code under Pass and license.",
    "开始对话或选择项目": "Chat or choose a project",
    "新对话默认使用对话模式。要处理项目文件，点输入框上方的「选择目录」，选好文件夹后就会进入工作模式。": "New conversations start in Chat mode. Choose a folder above the message box to work with project files in Work mode.",
    "下载与安装": "Download and installation",
    "浏览器或安全软件提示风险，怎么办？": "What if my browser or antivirus shows a warning?",
    "先确认安装包来自本站。当前构建尚未使用代码签名证书，浏览器可能因文件缺少下载信誉而提示确认。若安全软件报毒，请先暂停安装，保留检测名称与文件信息，联系我们核查。": "Check that the installer came from this site. The current build is unsigned, so your browser may ask for confirmation. If security software flags the file, stop the installation and send us the detection name and file details so we can investigate.",
    "不建议关闭安全防护或直接忽略检测结果。": "Keep your security software on and take any alerts seriously.",
    "下载 SHA-256 校验信息": "Download SHA-256 checksums",
    "已有旧版本，需要先卸载吗？": "Should I uninstall my previous version first?",
    "通常不需要。从 v0.3.22 起，点击“立即更新”并确认 Windows 安装授权，更新完成后会自动打开应用。更早版本可下载本页安装包覆盖安装，保留对话和设置。": "Usually no. From v0.3.22 onward, choose Update now and approve the Windows prompt. The app reopens when the update finishes. For earlier versions, run the installer from this page to update in place and keep your chats and settings.",
    "如何卸载？为什么目录暂时删不掉？": "How do I uninstall the app? Why is the folder still there?",
    "打开 Windows「设置 → 应用」，找到 Yvxin Agent 并卸载。完成后关闭卸载窗口，清理程序会在进程退出后自动删除程序文件；被占用时会重试。": "Open Settings → Apps in Windows and uninstall Yvxin Agent. Close the uninstaller when it finishes. Cleanup starts after the app exits and retries if files are still in use.",
    "如果选择保留本地数据，或安装目录里有你自己的文件，相应文件会保留。系统卸载入口不可用时，可": "Your own files and any local data you chose to keep will remain. If Windows can’t start the uninstaller,",
    "如果选择保留本地数据，或安装目录里有你自己的文件，相应文件会保留。": "Your own files and any local data you chose to keep will remain.",
    "下载独立卸载工具": "download the standalone uninstaller",
    "下载客户端后，还需要付费吗？": "Does the app cost money?",
    "客户端免费下载。用自己的 API Key，费用由模型厂商收取。也可以购买卡密使用平台提供的模型。": "The app is free to download. With your own API key, the model provider bills you directly. You can also buy a pass to use models through our service.",
    "查看卡密价格": "See pass prices",
    "没找到答案？": "Still have questions?",
    "把遇到的问题告诉我们。": "Tell us what happened.",
    "下载 Yvxin Agent Windows 客户端，查看系统要求、安装步骤与版本说明。": "Download Yvxin Agent for Windows and check system requirements, installation steps, and release information.",
    "示例对话。用户输入金额相加的问题，Yvxin Agent 解释浮点误差，改用十进制计算，订单金额显示为 0.30 元。": "An example chat in which Yvxin Agent explains a floating-point error and switches to decimal arithmetic to show an order total of ¥0.30.",
    "使用前了解": "Before you start",
    "继续你的工作。": "Pick up where you left off.",
    "连接你的账号，回到熟悉的工作空间。": "Sign in to return to your workspace.",
    "正在连接桌面客户端": "Connecting to the desktop app",
    "登录成功后，将自动返回客户端完成授权。": "Once you sign in, you’ll return to the app automatically.",
    "欢迎回来": "Welcome back",
    "密码验证通过后，我们会向你的邮箱发送验证码。": "After we check your password, we’ll email you a verification code.",
    "最近登录失败次数较多，请输入下方验证码。": "Too many recent sign-in attempts. Please solve the challenge below.",
    "邮箱": "Email",
    "密码": "Password",
    "安全验证": "Security check",
    "下一步，发送验证码": "Next, send code",
    "使用邮箱验证码登录": "Sign in with an email code",
    "还没有账号？": "Don’t have an account?",
    "立即注册": "Sign up",
    "需要帮助？": "Need help?",
    "联系客服": "Contact support",
    "© 2026 广州市 · 南沙区 · huangyvxin个人版权所有": "© 2026 huangyvxin · Nansha, Guangzhou",
    "账号页面导航": "Account navigation",
    "请输入密码": "Enter your password",
    "请输入答案": "Enter the answer",
    "验证码登录": "Sign in with a code",
    "邮箱验证码": "Email verification code",
    "发送 / 重新发送验证码": "Send or resend code",
    "返回密码登录": "Back to password sign-in",
    "6 位数字": "6 digits",
    "创建账号": "Create account",
    "注册账号": "Create an account",
    "密码至少 8 位。提交后会向邮箱发送 6 位验证码，验证通过后账号才会创建。 账号仅限本人使用，单账号同时只能在一台设备登录。": "Use at least 8 characters for your password. We’ll email a 6-digit code to verify your address before creating the account. Accounts are for personal use on one device at a time.",
    "昵称（可选）": "Display name (optional)",
    "已有账号？": "Already have an account?",
    "返回登录": "Back to sign-in",
    "© 2026 广州市 | 南沙区 | huangyvxin个人版权所有": "© 2026 huangyvxin · Nansha, Guangzhou",
    "怎么称呼你": "What should we call you?",
    "至少 8 位": "At least 8 characters",
    "验证邮箱": "Verify your email",
    "请在": "Check",
    "可同时查找垃圾邮件。": "to include spam in your search.",
    "验证并创建账号": "Verify and create account",
    "重新发送注册验证码": "Resend verification code",
    "返回修改注册信息": "Edit registration details",
    "登录成功 · Yvxin Agent": "Signed in · Yvxin Agent",
    "授权完成": "Authorization complete",
    "登录成功": "You’re signed in",
    "网页登录已成功，桌面客户端会自动接收结果并显示主窗口。": "The desktop app will receive your sign-in details and open automatically.",
    "此页面将尝试自动关闭，你也可以直接返回应用。": "This tab will try to close. You can also return to the app now.",
    "秒": "seconds",
    "关闭此页面": "Close this page",
    "浏览器未允许自动关闭。请手动关闭此标签页，或从任务栏返回 Yvxin Agent。": "Your browser didn’t allow this tab to close automatically. Close it manually or return to Yvxin Agent from the taskbar.",
    "账号中心": "Account",
    "我的账号": "My account",
    "查看授权状态、兑换卡密、管理登录设备。": "Check your license, redeem a code, and manage signed-in devices.",
    "昵称": "Display name",
    "账号状态": "Account status",
    "正常": "Active",
    "累计违规": "Violations",
    "授权状态": "License status",
    "卡密尾号": "Pass code ending",
    "到期时间": "Expires",
    "兑换卡密": "Redeem a pass",
    "输入卡密，兑换后将绑定到当前账号。还没有卡密？": "Enter your code to link the pass to this account. Need a pass?",
    "查看价格和购买方式": "See pricing and how to buy",
    "卡密": "Pass code",
    "兑换": "Redeem",
    "账号安全": "Account security",
    "修改密码": "Change password",
    "注销账号": "Delete account",
    "登录设备": "Signed-in devices",
    "设备": "Device",
    "最近登录": "Last sign-in",
    "状态": "Status",
    "有效": "Active",
    "更换设备请联系客服": "To switch devices, contact",
    "解绑。": "to unlink your current device.",
    "退出登录": "Sign out",
    "登录设备记录": "Device history",
    "注销后账号、授权、设备、会话、验证码及使用记录将永久删除，管理员审计记录会匿名化。此操作无法撤销。": "This permanently deletes your account, license, device links, sessions, verification codes, and usage records. Admin logs will be anonymized. You cannot undo this.",
    "注销前请确认": "Before deleting your account",
    "· 账号内剩余的卡密时长不会保留": "· You’ll lose any time left on your pass.",
    "· 已绑定的设备会立即失效": "· All linked devices will lose access immediately.",
    "· 注销后需要重新注册账号": "· You’ll need to register again to use the service.",
    "邮件服务尚未配置，暂时无法发送注销验证码。": "Email delivery isn’t configured. A deletion code can’t be sent right now.",
    "发送注销验证码": "Send deletion code",
    "请输入「注销」以确认": "Type DELETE to confirm",
    "永久注销账号": "Permanently delete account",
    "返回账号中心": "Back to account",
    "注销": "DELETE",
    "邮件服务尚未配置：验证码生成后请联系客服获取，管理员也可在后台「验证码」页面查看。": "Email delivery isn’t configured. Ask support for the code after requesting it. Admins can find it on the verification codes page.",
    "新密码": "New password",
    "确认新密码": "Confirm new password",
    "确认修改": "Save new password",
    "再次输入新密码": "Enter the new password again",
    "出错了 · Yvxin Agent": "Something went wrong · Yvxin Agent",
    "出错了": "Something went wrong",
    "页面不存在": "Page not found",
    "返回首页": "Back to home",
    "。": ".",
    "去账号中心兑换 →": "Redeem in your account →",
    "安装包准备中": "Installer coming soon",
    "请稍后再试，或通过页面底部联系我们。": "Try again later or contact us using the link below.",
    "登录": "Sign in",
    "注册": "Sign up",
    "你的账号，一个入口": "One account for your workspace",
    "查看授权状态、兑换卡密，管理登录设备。": "View your license, redeem a code, and manage signed-in devices.",
    "账号已被封禁": "Your account has been suspended",
    "停用": "Disabled",
    "卡密已被封禁": "Pass suspended",
    "已过期": "Expired",
    "已停用": "Disabled",
    "未绑定（API Key 线路）": "No pass linked (personal API key)",
    "封禁原因：": "Reason: ",
    "未命名设备": "Unnamed device",
    "已失效": "Revoked",
    "暂无设备记录": "No devices found",
    "验证码已过期，请重新获取": "Your code expired. Request a new code.",
    "验证码尝试次数过多，请重新获取": "Too many attempts. Request a new code.",
    "验证码已失效，请重新获取": "This code is no longer valid. Request a new one.",
    "验证码发送次数已达每小时上限，请稍后再试。": "You’ve reached the hourly limit for verification codes. Try again later.",
    "尚未绑定发件邮箱，验证码已生成，请联系管理员获取。": "Email delivery is unavailable. Contact the administrator for the verification code.",
    "邮件服务未配置": "Email delivery isn’t configured.",
    "验证码邮件发送失败，请稍后重试或联系客服。": "The verification email could not be sent. Try again later or contact support.",
    "页面已过期，请刷新后重试": "This page expired. Refresh and try again.",
    "页面已过期，请重试": "This page expired. Please try again.",
    "请输入有效的邮箱": "Enter a valid email address.",
    "邮箱或验证码错误": "Incorrect email address or code.",
    "登录尝试过于频繁，请完成验证码后重试": "Too many sign-in attempts. Complete the security check and try again.",
    "邮箱或密码错误": "Incorrect email address or password.",
    "账号已停用": "This account is disabled.",
    "登录请求已过期，请返回桌面应用重新登录。": "This sign-in request expired. Return to the desktop app and sign in again.",
    "只有完成注册的邮箱才会收到登录验证码。若你还在注册，请先返回注册页完成邮箱验证。已注册用户请检查收件箱和垃圾邮件。": "Only registered accounts receive sign-in codes. If you’re still signing up, return to registration and verify your address. Otherwise, check your inbox and spam folder.",
    "请求过于频繁，请稍后再试": "Too many requests. Please try again later.",
    "邮箱格式不正确": "Enter a valid email address.",
    "密码至少 8 位": "Use at least 8 characters for your password.",
    "该邮箱已注册，请直接登录": "This email is already registered. Please sign in.",
    "注册会话已过期，请重新填写注册信息": "Your registration session expired. Please sign up again.",
    "注册成功，请使用新账号登录": "Account created. Sign in with your new account.",
    "兑换过于频繁，请一分钟后重试": "Too many redemption attempts. Try again in a minute.",
    "新密码至少 8 位": "Your new password must be at least 8 characters long.",
    "两次输入的新密码不一致": "The new passwords don’t match.",
    "请输入「注销」两个字确认操作": "Type DELETE to confirm.",
    "账号不存在": "Account not found.",
    "卡密不存在，请核对后重试": "Pass not found. Check the code and try again.",
    "该卡密已被使用": "This pass has already been redeemed.",
    "该卡密已被停用，请联系客服": "This pass has been disabled. Contact support.",
    "没有访问权限": "Access denied.",
    "安装包不存在或尚未构建，请联系客服或稍后重试": "The installer is unavailable. Contact support or try again later.",
    "服务器内部错误": "Internal server error.",
    "违反平台使用规则": "Violation of the terms of use"
  };

  function english(text) {
    if (Object.prototype.hasOwnProperty.call(strings, text)) return strings[text];
    let match;
    if ((match = text.match(/^以下截图来自 Yvxin Agent ([\d.]+)，使用示例账号和演示对话。$/)))
      return 'These screenshots show Yvxin Agent ' + match[1] + ' with a sample account and demo conversations.';
    if ((match = text.match(/^(登录|注册|验证邮箱|我的账号|修改密码|注销账号) · (.+)$/)))
      return strings[match[1]] + ' · ' + match[2];
    if ((match = text.match(/^(.+) \/ 账号$/))) return match[1] + ' / Account';
    if ((match = text.match(/^有效期 (\d+) 天$/))) return 'Valid for ' + match[1] + (match[1] === '1' ? ' day' : ' days');
    if ((match = text.match(/^(\d+) 次$/))) return match[1];
    if ((match = text.match(/^封禁至 (.+)$/))) return 'Suspended until ' + match[1];
    if ((match = text.match(/^(day|month|year) · 剩余 (\d+) 天$/))) {
      const plan = {day: 'Day', month: 'Monthly', year: 'Annual'}[match[1]];
      return plan + ' pass · ' + match[2] + (match[2] === '1' ? ' day left' : ' days left');
    }
    if ((match = text.match(/^验证码将发送到 (.+)，(\d+) 分钟内有效。 修改成功后当前账号的所有登录会被注销，需要重新登录。$/)))
      return 'We’ll email a code to ' + match[1] + '. It expires in ' + match[2] + ' minutes. Changing your password signs you out on all devices.';
    if ((match = text.match(/^验证码将发送到注册邮箱，(\d+) 分钟内有效。$/)))
      return 'We’ll send a code to your registered email. It expires in ' + match[1] + ' minutes.';
    if ((match = text.match(/^查找“(.+) 注册验证码”。 输入验证码后账号才会正式创建。( 在 Gmail 中搜索)?$/)))
      return 'for a verification email from ' + match[1] + '. Enter the code to finish signing up.' + (match[2] ? ' In Gmail, search for' : '');
    if ((match = text.match(/^验证码错误，还可尝试 (\d+) 次$/))) return 'Incorrect code. Attempts left: ' + match[1] + '.';
    if ((match = text.match(/^发件服务器已接受验证码邮件，收件地址为 (.+)。验证码 (\d+) 分钟内有效。若未收到，请检查垃圾邮件和邮箱地址。$/)))
      return 'A verification email is on its way to ' + match[1] + '. The code expires in ' + match[2] + ' minutes. If it doesn’t arrive, check your spam folder and email address.';
    if ((match = text.match(/^邮箱或密码错误（连续错误 (\d+) 次，(\d+) 次后临时锁定）$/)))
      return 'Incorrect email or password. Failed attempts: ' + match[1] + ' of ' + match[2] + ' before a temporary lock.';
    if ((match = text.match(/^密码错误次数过多，账号已(?:临时)?锁定至 ([\d :\-]+)，/)))
      return 'Too many attempts. Password sign-in is locked until ' + match[1] + '. You can still sign in with an email code.';
    if ((match = text.match(/^卡密兑换成功，有效期至 (.+)$/))) return 'Pass redeemed. Valid until ' + match[1] + '.';
    if ((match = text.match(/^卡密已被封禁，原因：(.+)$/))) return 'Pass suspended. Reason: ' + match[1];
    if ((match = text.match(/^该账号已在其他设备登录。单账号仅允许一台设备在线。这是第 (\d+) 次违规，再违规 (\d+) 次将被临时封禁。如确需更换设备，请先在原设备退出，或联系客服 (.+)。$/)))
      return 'This account is already signed in on another device. Only one device is allowed at a time. Violations: ' + match[1] + '. Attempts left before temporary suspension: ' + match[2] + '. Sign out on your previous device or contact ' + match[3] + '.';
    if ((match = text.match(/^账号已被封禁至 (.+?)。原因：(.*?)。如果有疑问，请联系客服邮箱 (.+) 并讲诉情况，官方会在两天之内给予回复。$/))) {
      const reason = match[2].replace(/^单账号多设备登录，累计违规 (\d+) 次$/, 'Sign-ins on multiple devices ($1 violations)');
      return 'Account suspended until ' + (match[1] === '未知' ? 'further notice' : match[1]) + '. Reason: ' + (strings[reason] || reason) + '. Contact ' + match[3] + ' with any questions. Expect a reply within two days.';
    }
    if ((match = text.match(/^说明：检测到账号在非绑定设备上重复登录。第 (\d+) 次累计违规，封禁 (\d+) 天。如有疑问请联系客服 (.+)。$/)))
      return 'Repeated sign-ins on an unlinked device. Violations: ' + match[1] + '. Suspension: ' + match[2] + ' days. Contact ' + match[3] + '.';
    if (text.startsWith('说明：')) return 'Details: ' + text.slice(3);
    return null;
  }

  const changes = [];
  function bind(original, write) {
    const key = original.trim().replace(/\s+/g, ' ');
    const translation = english(key);
    if (translation == null) return;
    const localized = original.replace(original.trim(), () => translation);
    changes.push(useEnglish => write(useEnglish ? localized : original));
  }

  const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!/[\u4e00-\u9fff。]/.test(node.data) ||
        node.parentElement.closest('script, style, textarea, body [translate="no"], .site-preferences')) continue;
    bind(node.data, value => { node.data = value; });
  }
  for (const attribute of ['aria-label', 'placeholder', 'title', 'alt', 'content']) {
    for (const el of document.querySelectorAll('[' + attribute + ']')) {
      if (el.closest('#demo-toggle, body [translate="no"], .site-preferences')) continue;
      bind(el.getAttribute(attribute), value => el.setAttribute(attribute, value));
    }
  }
  for (const link of document.querySelectorAll('a[href^="mailto:"][href*="subject="]')) {
    const original = link.getAttribute('href');
    const [address, pass] = original.split('?subject=购买');
    if (pass && strings[pass]) {
      const article = pass === '年卡' ? 'an' : 'a';
      const localized = address + '?subject=' + encodeURIComponent('Purchase ' + article + ' ' + strings[pass].toLowerCase());
      changes.push(useEnglish => link.setAttribute('href', useEnglish ? localized : original));
    }
  }
  // Each demo is captured twice from the same build, with matching timelines.
  for (const el of document.querySelectorAll('.wide-product img, .wide-product a, #agent-demo, #agent-demo a')) {
    for (const attr of ['poster', 'src', 'href']) {
      const original = el.getAttribute(attr);
      if (!original || !/-045\.(?:png|mp4)$/.test(original)) continue;
      const localized = original.replace(/\.(png|mp4)$/, '-en.$1');
      changes.push(useEnglish => {
        const next = useEnglish ? localized : original;
        if (el.getAttribute(attr) === next) return;
        if (attr === 'src' && el.tagName === 'VIDEO') {
          const playing = !el.paused;
          const position = el.currentTime;
          el.src = next;
          if (position) el.currentTime = position;
          if (playing) el.play().catch(() => {});
        } else {
          el.setAttribute(attr, next);
        }
      });
    }
  }
  function apply() {
    const useEnglish = document.documentElement.lang === 'en';
    changes.forEach(change => change(useEnglish));
  }
  document.addEventListener('languagechange', apply);
  if (document.documentElement.lang === 'en') apply();
})();

