// Local, reversible translations. Store references only to matching UI copy.
// Never replace form controls, change their values or send text to another service.
(() => {  // 把翻译相关变量留在当前脚本里
  const strings = {  // 按中文原文查找网页上的英文说法
    "Yvxin agent · 开箱即用（预览版）": "Yvxin Agent · Ready to use (Preview)",  // 首页导航中的补充说明
    "跳到主要内容": "Skip to content",  // 首页导航里“跳到主要内容”的英文写法
    "首页": "Home",  // 首页导航里“首页”的英文写法
    "功能": "Features",  // 首页导航里“功能”的英文写法
    "定价": "Pricing",  // 首页导航里“定价”的英文写法
    "界面": "Screens",  // 首页导航里“界面”的英文写法
    "下载": "Download",  // 首页导航里“下载”的英文写法
    "预览版": "Preview",  // 首页导航里“预览版”的英文写法
    "开箱即用": "Ready to go",  // 首页导航里“开箱即用”的英文写法
    "无论处理日常工作、编写代码，还是构建自己的 project，都可以从这里开始。": "Start here for everyday tasks, coding, or a project of your own.",  // 首页导航中的补充说明
    "下载 Windows 版": "Download for Windows",  // 首页导航里“下载 Windows 版”的英文写法
    "查看功能": "Explore features",  // 首页导航里“查看功能”的英文写法
    "Windows 10 / 11 · 自带 API Key 或使用卡密": "Windows 10 / 11 · Use your own API key or a pass",  // 说明模型选择或密钥的使用方式
    "Yvxin agent 能结合上下文，自主完成各项任务。": "Yvxin Agent uses the context of your conversation to work through tasks on its own.",  // 首页导航中的补充说明
    "项目开源，你可以自行拓展 Agent 能力。": "It’s open source, so you can add the capabilities you need.",  // 首页导航中的补充说明
    "工作台一览": "Inside the workspace",  // 工作台示例里“工作台一览”的英文写法
    "查看全部界面 ↗": "View all screens ↗",  // 工作台示例里“查看全部界面 ↗”的英文写法
    "示例对话 · 排查订单金额的精度问题": "Example chat · Tracking down an order total that’s off by a cent",  // 交代预览图的版本或示例内容
    "使用示例": "Example",  // 工作台示例里“使用示例”的英文写法
    "订单总额怎么多了一分钱？": "Why is this order a cent over?",  // 用订单示例解释这一步的处理方式
    "把订单明细、实际金额和预期金额贴进对话框。": "Paste the order details, the actual total, and the expected total into the chat.",  // 用订单示例解释这一步的处理方式
    "找到算钱的那段代码": "Find the calculation",  // 工作台示例里“找到算钱的那段代码”的英文写法
    "让它顺着订单总额这个字段往回查，看看单价、折扣和运费分别在哪一步参与计算。": "Ask the agent to trace the order total back through the code and show where prices, discounts, and shipping come in.",  // 用订单示例解释这一步的处理方式
    "核对取整规则": "Check the rounding rules",  // 工作台示例里“核对取整规则”的英文写法
    "每件商品先四舍五入，还是合计后再四舍五入？告诉它店里的结算规则，检查改动后再确认写入。": "Do you round each item or the final total? Explain your store’s policy and review the proposed changes before approving them.",  // 执行操作前的确认文字
    "用这笔订单补个测试": "Turn the order into a test",  // 工作台示例里“用这笔订单补个测试”的英文写法
    "让它把这笔订单写成测试用例。以后再改折扣算法，跑一次测试就能核对这笔账。": "Ask the agent to write a test for this order. Run it again next time you change how discounts work.",  // 用订单示例解释这一步的处理方式
    "Windows 10 / 11 · 64 位": "Windows 10 / 11 · 64-bit",  // 工作台示例中的补充说明
    "Yvxin Agent 桌面版": "Yvxin Agent for desktop",  // 工作台示例中的补充说明
    "获取 Windows 客户端": "Get the Windows app",  // 工作台示例中的补充说明
    "Windows 编程助手": "Coding assistant for Windows",  // 功能说明里“Windows 编程助手”的英文写法
    "联系我们 ↗": "Contact us ↗",  // 功能说明里“联系我们 ↗”的英文写法
    "© 2026 huangyvxin · 广州市南沙区": "© 2026 huangyvxin · Nansha, Guangzhou",  // 功能说明中的补充说明
    "功能介绍": "Features",  // 功能说明里“功能介绍”的英文写法
    "下载客户端": "Download the app",  // 功能说明里“下载客户端”的英文写法
    "账户设置": "Account settings",  // 功能说明里“账户设置”的英文写法
    "主导航": "Main navigation",  // 功能说明里“主导航”的英文写法
    "在 GitHub 查看 Yvxin Agent 源码（新标签页）": "View the Yvxin Agent source on GitHub (opens in a new tab)",  // 向读屏用户说明链接会另开页面
    "深色工作台，左侧按项目列出会话，输入框上方可以切换对话和工作模式": "Dark workspace with chats grouped by project on the left and a Chat or Work mode selector above the composer",  // 功能说明中的补充说明
    "页脚导航": "Footer navigation",  // 功能说明里“页脚导航”的英文写法
    "功能介绍 · Yvxin Agent": "Features · Yvxin Agent",  // 功能说明中的补充说明
    "先聊思路，再动手改": "Talk it through, then make changes",  // 功能说明里“先聊思路，再动手改”的英文写法
    "在对话模式里问清楚报错的原因。要查项目代码时，点输入框上方的「选择目录」进入工作模式，继续同一条对话。": "Ask about an error in Chat mode. To look at your project’s code, choose a folder above the message box and continue the same conversation in Work mode.",  // 功能说明中的补充说明
    "01 / 文件工具": "01 / File tools",  // 功能说明里“01 / 文件工具”的英文写法
    "能对文件做哪些操作？": "What can the agent do with files?",  // 功能说明里“能对文件做哪些操作？”的英文写法
    "查看目录": "Browse folders",  // 功能说明里“查看目录”的英文写法
    "浏览项目中的文件与子目录，了解代码如何组织。": "Explore the files and subfolders in a project to see how the code is organized.",  // 功能说明中的补充说明
    "读取文件": "Read files",  // 功能说明里“读取文件”的英文写法
    "可以指定只读某几行，比如报错位置的前后 20 行。": "Ask for a specific range, such as the 20 lines before and after an error.",  // 功能说明中的补充说明
    "搜索内容": "Search a project",  // 功能说明里“搜索内容”的英文写法
    "按文件名查找，或在多个文件里搜索函数名、报错信息等内容。": "Find files by name or search across them for a function or an error message.",  // 功能说明中的补充说明
    "创建与修改": "Create and edit",  // 功能说明里“创建与修改”的英文写法
    "新建文件或替换一段代码。默认每次写入前都会询问你，也可以在设置里开启自动批准。": "Create a file or replace a block of code. By default, the app asks before writing each change. You can turn on automatic approval in Settings.",  // 功能说明中的补充说明
    "02 / 模型与会话": "02 / Models and chats",  // 功能说明里“02 / 模型与会话”的英文写法
    "选模型，查看执行记录": "Choose a model and review its work",  // 功能说明里“选模型，查看执行记录”的英文写法
    "在哪儿切换模型？": "How do I switch models?",  // 功能说明里“在哪儿切换模型？”的英文写法
    "点击输入框右下角的模型名，就能查看和切换可用模型。客户端支持 DeepSeek、OpenAI、Gemini 和 GLM。": "Click the model name at the bottom right of the message box to see available models. The app supports DeepSeek, OpenAI, Gemini, and GLM.",  // 说明如何使用这个入口
    "有卡密时，客户端优先使用平台已开通的模型。其他模型可用自己的 API Key，卡密到期后个人密钥仍可使用。": "An active pass covers the models included in your plan. You can use your own API key for other models and keep using it after your pass expires.",  // 说明模型选择或密钥的使用方式
    "上次的会话在哪儿？": "Where are my previous chats?",  // 功能说明里“上次的会话在哪儿？”的英文写法
    "普通聊天在「对话」下，工作会话跟着项目走。点目录名展开列表，右键点会话可以置顶、重命名或复制聊天内容。": "Find regular chats under Chats and work sessions under each project. Click a folder to expand it. Right-click a chat to pin it, rename it, or copy the conversation.",  // 功能说明中的补充说明
    "怎么知道它改了什么？": "How do I see what changed?",  // 功能说明里“怎么知道它改了什么？”的英文写法
    "对话里会显示它读了哪些文件、执行了哪些操作。你可以随时停止任务，下次在这台电脑上打开原来的对话接着做。": "The chat shows which files the agent read and what it did. You can stop a task at any time and return to the conversation on this computer.",  // 功能说明中的补充说明
    "查看卡密价格 →": "See pass prices →",  // 功能说明里“查看卡密价格 →”的英文写法
    "03 / 文件与隐私": "03 / Files and privacy",  // 功能说明里“03 / 文件与隐私”的英文写法
    "哪些内容会发给模型？": "What does the model receive?",  // 功能说明里“哪些内容会发给模型？”的英文写法
    "对话和相关文件片段": "Messages and relevant file excerpts",  // 功能说明里“对话和相关文件片段”的英文写法
    "对话模式只会使用消息和你主动添加的附件。工作模式还可以读取所选目录里的文件，将相关片段发给模型。运行命令前会单独询问，命令可能访问目录外的文件。": "Chat mode only uses your messages and the attachments you add. Work mode can also read files in the selected folder and send relevant excerpts to the model. Commands can access files outside that folder, so the app asks before running each one.",  // 说明模型选择或密钥的使用方式
    "本机保存的数据": "What stays on this computer",  // 功能说明里“本机保存的数据”的英文写法
    "对话记录和设置保存在当前 Windows 用户的数据目录里。客户端会在本机加密保存 API Key 和登录令牌。": "The app stores chats and settings in your Windows user data folder. It encrypts API keys and sign-in tokens on this computer.",  // 说明登录步骤或当前登录状态
    "卡密价格与购买方式 · Yvxin Agent": "Pricing and purchases · Yvxin Agent",  // 功能说明中的补充说明
    "卡密价格": "Pass pricing",  // 定价和购买里“卡密价格”的英文写法
    "客户端免费下载。用自己的 API Key 无需买卡，费用由模型厂商收取。使用平台提供的模型，请先购买并兑换卡密。": "The app is free to download. With your own API key, you pay your model provider directly. To use models through our service, buy and redeem a pass.",  // 卡密兑换时显示的说明
    "选购卡密": "Choose a pass",  // 定价和购买里“选购卡密”的英文写法
    "已有卡密？": "Already have a code?",  // 定价和购买里“已有卡密？”的英文写法
    "查看客户端兑换步骤 →": "How to redeem it in the app →",  // 定价和购买里“查看客户端兑换步骤 →”的英文写法
    "日卡": "Day pass",  // 定价和购买里“日卡”的英文写法
    "联系管理员购买": "Contact admin to buy",  // 定价和购买里“联系管理员购买”的英文写法
    "月卡": "Monthly pass",  // 定价和购买里“月卡”的英文写法
    "年卡": "Annual pass",  // 定价和购买里“年卡”的英文写法
    "购买前请向客服确认可用模型和调用额度。收到卡密后，在客户端打开「卡密与授权」，核对邮箱后兑换。": "Check model availability and usage limits with support before buying. Once you receive your code, open Pass and license in the app and check your email address before redeeming it.",  // 卡密兑换时显示的说明
    "已有 API Key？": "Have an API key?",  // 说明模型选择或密钥的使用方式
    "打开客户端的「设置」，在对应模型厂商下填入你的 API Key。": "Open Settings in the app and enter your API key under the corresponding provider.",  // 说明模型选择或密钥的使用方式
    "下载客户端 →": "Download the app →",  // 定价和购买里“下载客户端 →”的英文写法
    "常见问题": "Frequently asked questions",  // 定价和购买里“常见问题”的英文写法
    "买了卡，还需要填 API Key 吗？": "Do I need an API key if I buy a pass?",  // 说明模型选择或密钥的使用方式
    "卡密有效期内，客户端会优先使用平台已开通的模型。要用其他模型，需要填写对应厂商的个人 API Key。": "The app uses your pass for covered models while it’s active. For other models, enter your own API key for the relevant provider.",  // 说明模型选择或密钥的使用方式
    "卡密到期后，还能用自己的 Key 吗？": "Can I still use my key when my pass expires?",  // 定价和购买中的常见问题
    "可以。到期后仍可使用自己的 API Key。想继续用平台提供的模型，再兑换一张卡即可。": "Yes. Your own API key continues to work. To keep using models through our service, redeem another pass.",  // 说明模型选择或密钥的使用方式
    "更换电脑时，需要做什么？": "What if I switch computers?",  // 定价和购买里“更换电脑时，需要做什么？”的英文写法
    "账号有设备绑定限制。更换电脑前请联系客服处理设备解绑，避免反复尝试登录触发限制。": "Each account is linked to one device. Ask support to unlink it before switching computers. Repeated sign-in attempts can temporarily lock your account.",  // 说明登录步骤或当前登录状态
    "购买或兑换遇到问题？": "Trouble buying or redeeming a pass?",  // 定价和购买里“购买或兑换遇到问题？”的英文写法
    "发邮件联系客服": "Email support",  // 定价和购买里“发邮件联系客服”的英文写法
    "客户端界面 · Yvxin Agent": "App screenshots · Yvxin Agent",  // 定价和购买中的补充说明
    "客户端界面": "App screenshots",  // 客户端截图里“客户端界面”的英文写法
    "01 / 工作模式": "01 / Work mode",  // 客户端截图里“01 / 工作模式”的英文写法
    "查看订单金额的修复过程": "Follow a fix for an order total",  // 用订单示例解释这一步的处理方式
    "点目录名或箭头，展开这个项目的会话。输入框里的「＋」可以加文件或文件夹，也可以直接粘贴截图。": "Click a folder or its arrow to see that project’s chats. Use the plus button to attach files or folders, or paste a screenshot directly into the message box.",  // 解释所选目录和文件的用途
    "深色模式 · 点击图片查看原图": "Dark mode · Click an image to view it full size",  // 说明如何使用这个入口
    "02 / 对话模式": "02 / Chat mode",  // 客户端截图里“02 / 对话模式”的英文写法
    "直接提问，随时切换模型": "Ask a question and switch models",  // 说明模型选择或密钥的使用方式
    "对话模式下，模型不会自行读取电脑里的文件。点输入框右下角的模型名称，就能查看和切换可用模型。": "In Chat mode the model can’t browse your computer on its own. Click the model name at the bottom right of the message box to see available models and switch between them.",  // 说明模型选择或密钥的使用方式
    "深色模式 · 实际可用模型取决于密钥与授权状态": "Dark mode · Available models depend on your keys and pass",  // 说明模型选择或密钥的使用方式
    "03 / 创建项目": "03 / Projects",  // 客户端截图里“03 / 创建项目”的英文写法
    "新建项目，或添加已有文件夹": "Create a project or add a folder",  // 解释所选目录和文件的用途
    "点工作目录旁的「＋」，填入名称，默认在你的 Windows 用户文件夹下新建项目。已有项目可以直接选「添加文件夹」。": "Click the plus button next to Working folders and name your project. New projects go in your Windows home folder by default. Choose Add folder to use an existing project.",  // 解释所选目录和文件的用途
    "深色模式 · 添加已有文件夹不会移动原文件": "Dark mode · Adding a folder leaves your files in place",  // 解释所选目录和文件的用途
    "04 / 账户设置": "04 / Account settings",  // 客户端截图里“04 / 账户设置”的英文写法
    "查看卡密尾号和到期时间": "Check your pass code and expiry",  // 客户端截图里“查看卡密尾号和到期时间”的英文写法
    "点左下角头像，选择「用户账户信息」。要兑换新卡，点「管理卡密」，核对邮箱后输入卡密即可。": "Click your avatar at the bottom left and open Account information. To redeem a new pass, choose Manage pass, check your email address, and enter the code.",  // 卡密兑换时显示的说明
    "深色模式 · 点击「返回应用」可继续之前的对话": "Dark mode · Back to app returns you to your conversation",  // 说明如何使用这个入口
    "查看工作台完整截图（新窗口）": "Open the full workspace screenshot in a new tab",  // 客户端截图中的补充说明
    "深色工作台中修复订单金额精度、修改文件与运行测试的示例": "Dark workspace showing a fix for a rounding error, file edits, and test results",  // 用订单示例解释这一步的处理方式
    "查看模型选择完整截图（新窗口）": "Open the full model picker screenshot in a new tab",  // 说明模型选择或密钥的使用方式
    "深色工作台中的模型选择面板，列出四家厂商的八个模型": "Model picker showing eight models from four providers in dark mode",  // 说明模型选择或密钥的使用方式
    "查看创建项目完整截图（新窗口）": "Open the full project setup screenshot in a new tab",  // 客户端截图中的补充说明
    "创建项目窗口中显示项目名称、默认保存位置和添加文件夹按钮": "Project setup with a project name, default location, and Add folder button",  // 解释所选目录和文件的用途
    "查看账户设置完整截图（新窗口）": "Open the full account settings screenshot in a new tab",  // 客户端截图中的补充说明
    "账户页显示注册姓名、电子邮箱、卡密套餐、卡密尾号、到期时间和返回应用按钮": "Account settings showing the name, email, pass, last four characters of the code, expiry date, and Back to app button",  // 与邮箱有关的界面提示
    "下载 Windows 客户端 · Yvxin Agent": "Download for Windows · Yvxin Agent",  // 客户端截图中的补充说明
    "桌面客户端 / WINDOWS": "Desktop app / Windows",  // 下载安装中的补充说明
    "Windows 版": "for Windows",  // 下载安装里“Windows 版”的英文写法
    "可以直接聊天，也可以选一个项目文件夹，切到工作模式查代码、排查报错或修改文件。": "Start a chat or choose a project folder to inspect code, troubleshoot errors, and edit files in Work mode.",  // 解释所选目录和文件的用途
    "64 位安装包": "64-bit installer",  // 下载安装里“64 位安装包”的英文写法
    "适用于 Windows 10 / 11。": "For Windows 10 and 11.",  // 下载安装中的补充说明
    "客户端工作台": "Desktop workspace",  // 下载安装里“客户端工作台”的英文写法
    "观看演示视频": "Watch the demo",  // 下载安装里“观看演示视频”的英文写法
    "深色模式 · 工作演示": "Dark mode · Work mode demo",  // 下载安装里“深色模式 · 工作演示”的英文写法
    "查看界面": "View screens",  // 下载安装里“查看界面”的英文写法
    "运行环境": "System requirements",  // 下载安装里“运行环境”的英文写法
    "模型接入": "Model access",  // 下载安装里“模型接入”的英文写法
    "自带 API Key 或使用卡密": "Use an API key or a pass",  // 说明模型选择或密钥的使用方式
    "文件修改": "File changes",  // 下载安装里“文件修改”的英文写法
    "默认逐次确认，可设置自动批准": "Review each edit or enable automatic approval",  // 执行操作前的确认文字
    "开始使用": "Getting started",  // 下载安装里“开始使用”的英文写法
    "安装与首次登录": "Install and sign in",  // 下载安装里“安装与首次登录”的英文写法
    "首次使用需要联网并登录账号。": "You’ll need an internet connection to sign in the first time.",  // 说明登录步骤或当前登录状态
    "安装客户端": "Install the app",  // 下载安装里“安装客户端”的英文写法
    "打开下载的安装包，确认系统权限提示。默认安装到": "Open the installer and approve the Windows prompt. The default installation folder is",  // 执行操作前的确认文字
    "登录并连接模型": "Sign in and connect a model",  // 下载安装里“登录并连接模型”的英文写法
    "在浏览器中登录后，回到客户端。打开「模型与密钥」填写 API Key，或在「卡密与授权」里兑换卡密。": "Sign in through your browser, then return to the app. Enter your API key under Models & Keys or redeem a code under Pass and license.",  // 卡密兑换时显示的说明
    "开始对话或选择项目": "Chat or choose a project",  // 下载安装里“开始对话或选择项目”的英文写法
    "新对话默认使用对话模式。要处理项目文件，点输入框上方的「选择目录」，选好文件夹后就会进入工作模式。": "New conversations start in Chat mode. Choose a folder above the message box to work with project files in Work mode.",  // 解释所选目录和文件的用途
    "下载与安装": "Download and installation",  // 下载安装里“下载与安装”的英文写法
    "浏览器或安全软件提示风险，怎么办？": "What if my browser or antivirus shows a warning?",  // 下载安装中的常见问题
    "先确认安装包来自本站。当前构建尚未使用代码签名证书，浏览器可能因文件缺少下载信誉而提示确认。若安全软件报毒，请先暂停安装，保留检测名称与文件信息，联系我们核查。": "Check that the installer came from this site. The current build is unsigned, so your browser may ask for confirmation. If security software flags the file, stop the installation and send us the detection name and file details so we can investigate.",  // 执行操作前的确认文字
    "不建议关闭安全防护或直接忽略检测结果。": "Keep your security software on and take any alerts seriously.",  // 下载安装中的补充说明
    "下载 SHA-256 校验信息": "Download SHA-256 checksums",  // 下载安装中的补充说明
    "已有旧版本，需要先卸载吗？": "Should I uninstall my previous version first?",  // 向用户说明安装和卸载的步骤
    "通常不需要。从 v0.3.22 起，点击“立即更新”并确认 Windows 安装授权，更新完成后会自动打开应用。更早版本可下载本页安装包覆盖安装，保留对话和设置。": "Usually no. From v0.3.22 onward, choose Update now and approve the Windows prompt. The app reopens when the update finishes. For earlier versions, run the installer from this page to update in place and keep your chats and settings.",  // 执行操作前的确认文字
    "如何卸载？为什么目录暂时删不掉？": "How do I uninstall the app? Why is the folder still there?",  // 向用户说明安装和卸载的步骤
    "打开 Windows「设置 → 应用」，找到 Yvxin Agent 并卸载。完成后关闭卸载窗口，清理程序会在进程退出后自动删除程序文件；被占用时会重试。": "Open Settings → Apps in Windows and uninstall Yvxin Agent. Close the uninstaller when it finishes. Cleanup starts after the app exits and retries if files are still in use.",  // 向用户说明安装和卸载的步骤
    "如果选择保留本地数据，或安装目录里有你自己的文件，相应文件会保留。系统卸载入口不可用时，可": "Your own files and any local data you chose to keep will remain. If Windows can’t start the uninstaller,",  // 向用户说明安装和卸载的步骤
    "如果选择保留本地数据，或安装目录里有你自己的文件，相应文件会保留。": "Your own files and any local data you chose to keep will remain.",  // 向用户说明安装和卸载的步骤
    "下载独立卸载工具": "download the standalone uninstaller",  // 下载安装里“下载独立卸载工具”的英文写法
    "下载客户端后，还需要付费吗？": "Does the app cost money?",  // 下载安装中的常见问题
    "客户端免费下载。用自己的 API Key，费用由模型厂商收取。也可以购买卡密使用平台提供的模型。": "The app is free to download. With your own API key, the model provider bills you directly. You can also buy a pass to use models through our service.",  // 说明模型选择或密钥的使用方式
    "查看卡密价格": "See pass prices",  // 下载安装里“查看卡密价格”的英文写法
    "没找到答案？": "Still have questions?",  // 下载安装里“没找到答案？”的英文写法
    "把遇到的问题告诉我们。": "Tell us what happened.",  // 下载安装里“把遇到的问题告诉我们。”的英文写法
    "下载 Yvxin Agent Windows 客户端，查看系统要求、安装步骤与版本说明。": "Download Yvxin Agent for Windows and check system requirements, installation steps, and release information.",  // 向用户说明安装和卸载的步骤
    "示例对话。用户输入金额相加的问题，Yvxin Agent 解释浮点误差，改用十进制计算，订单金额显示为 0.30 元。": "An example chat in which Yvxin Agent explains a floating-point error and switches to decimal arithmetic to show an order total of ¥0.30.",  // 交代预览图的版本或示例内容
    "使用前了解": "Before you start",  // 登录页里“使用前了解”的英文写法
    "继续你的工作。": "Pick up where you left off.",  // 登录页里“继续你的工作。”的英文写法
    "连接你的账号，回到熟悉的工作空间。": "Sign in to return to your workspace.",  // 登录页中的补充说明
    "正在连接桌面客户端": "Connecting to the desktop app",  // 登录页里“正在连接桌面客户端”的英文写法
    "登录成功后，将自动返回客户端完成授权。": "Once you sign in, you’ll return to the app automatically.",  // 说明登录步骤或当前登录状态
    "欢迎回来": "Welcome back",  // 登录页里“欢迎回来”的英文写法
    "密码验证通过后，我们会向你的邮箱发送验证码。": "After we check your password, we’ll email you a verification code.",  // 与邮箱有关的界面提示
    "最近登录失败次数较多，请输入下方验证码。": "Too many recent sign-in attempts. Please solve the challenge below.",  // 操作未完成时的原因提示
    "邮箱": "Email",  // 登录页里“邮箱”的英文写法
    "密码": "Password",  // 登录页里“密码”的英文写法
    "安全验证": "Security check",  // 登录页里“安全验证”的英文写法
    "下一步，发送验证码": "Next, send code",  // 登录页里“下一步，发送验证码”的英文写法
    "使用邮箱验证码登录": "Sign in with an email code",  // 登录页里“使用邮箱验证码登录”的英文写法
    "还没有账号？": "Don’t have an account?",  // 登录页里“还没有账号？”的英文写法
    "立即注册": "Sign up",  // 登录页里“立即注册”的英文写法
    "需要帮助？": "Need help?",  // 登录页里“需要帮助？”的英文写法
    "联系客服": "Contact support",  // 登录页里“联系客服”的英文写法
    "© 2026 广州市 · 南沙区 · huangyvxin个人版权所有": "© 2026 huangyvxin · Nansha, Guangzhou",  // 登录页中的补充说明
    "账号页面导航": "Account navigation",  // 登录页里“账号页面导航”的英文写法
    "请输入密码": "Enter your password",  // 登录页里“请输入密码”的英文写法
    "请输入答案": "Enter the answer",  // 登录页里“请输入答案”的英文写法
    "验证码登录": "Sign in with a code",  // 登录页里“验证码登录”的英文写法
    "邮箱验证码": "Email verification code",  // 登录页里“邮箱验证码”的英文写法
    "发送 / 重新发送验证码": "Send or resend code",  // 登录页里“发送 / 重新发送验证码”的英文写法
    "返回密码登录": "Back to password sign-in",  // 登录页里“返回密码登录”的英文写法
    "6 位数字": "6 digits",  // 登录页里“6 位数字”的英文写法
    "创建账号": "Create account",  // 登录页里“创建账号”的英文写法
    "注册账号": "Create an account",  // 注册和邮箱验证里“注册账号”的英文写法
    "密码至少 8 位。提交后会向邮箱发送 6 位验证码，验证通过后账号才会创建。 账号仅限本人使用，单账号同时只能在一台设备登录。": "Use at least 8 characters for your password. We’ll email a 6-digit code to verify your address before creating the account. Accounts are for personal use on one device at a time.",  // 说明密码需要满足的条件
    "昵称（可选）": "Display name (optional)",  // 注册和邮箱验证里“昵称（可选）”的英文写法
    "已有账号？": "Already have an account?",  // 注册和邮箱验证里“已有账号？”的英文写法
    "返回登录": "Back to sign-in",  // 注册和邮箱验证里“返回登录”的英文写法
    "© 2026 广州市 | 南沙区 | huangyvxin个人版权所有": "© 2026 huangyvxin · Nansha, Guangzhou",  // 注册和邮箱验证中的补充说明
    "怎么称呼你": "What should we call you?",  // 注册和邮箱验证里“怎么称呼你”的英文写法
    "至少 8 位": "At least 8 characters",  // 注册和邮箱验证里“至少 8 位”的英文写法
    "验证邮箱": "Verify your email",  // 注册和邮箱验证里“验证邮箱”的英文写法
    "请在": "Check",  // 注册和邮箱验证里“请在”的英文写法
    "可同时查找垃圾邮件。": "to include spam in your search.",  // 注册和邮箱验证里“可同时查找垃圾邮件。”的英文写法
    "验证并创建账号": "Verify and create account",  // 注册和邮箱验证里“验证并创建账号”的英文写法
    "重新发送注册验证码": "Resend verification code",  // 注册和邮箱验证里“重新发送注册验证码”的英文写法
    "返回修改注册信息": "Edit registration details",  // 注册和邮箱验证里“返回修改注册信息”的英文写法
    "登录成功 · Yvxin Agent": "Signed in · Yvxin Agent",  // 说明登录步骤或当前登录状态
    "授权完成": "Authorization complete",  // 注册和邮箱验证里“授权完成”的英文写法
    "登录成功": "You’re signed in",  // 注册和邮箱验证里“登录成功”的英文写法
    "网页登录已成功，桌面客户端会自动接收结果并显示主窗口。": "The desktop app will receive your sign-in details and open automatically.",  // 说明登录步骤或当前登录状态
    "此页面将尝试自动关闭，你也可以直接返回应用。": "This tab will try to close. You can also return to the app now.",  // 注册和邮箱验证中的补充说明
    "秒": "seconds",  // 注册和邮箱验证里“秒”的英文写法
    "关闭此页面": "Close this page",  // 注册和邮箱验证里“关闭此页面”的英文写法
    "浏览器未允许自动关闭。请手动关闭此标签页，或从任务栏返回 Yvxin Agent。": "Your browser didn’t allow this tab to close automatically. Close it manually or return to Yvxin Agent from the taskbar.",  // 注册和邮箱验证中的补充说明
    "账号中心": "Account",  // 注册和邮箱验证里“账号中心”的英文写法
    "我的账号": "My account",  // 注册和邮箱验证里“我的账号”的英文写法
    "查看授权状态、兑换卡密、管理登录设备。": "Check your license, redeem a code, and manage signed-in devices.",  // 卡密兑换时显示的说明
    "昵称": "Display name",  // 账号中心里“昵称”的英文写法
    "账号状态": "Account status",  // 账号中心里“账号状态”的英文写法
    "正常": "Active",  // 账号中心里“正常”的英文写法
    "累计违规": "Violations",  // 账号中心里“累计违规”的英文写法
    "授权状态": "License status",  // 账号中心里“授权状态”的英文写法
    "卡密尾号": "Pass code ending",  // 账号中心里“卡密尾号”的英文写法
    "到期时间": "Expires",  // 账号中心里“到期时间”的英文写法
    "兑换卡密": "Redeem a pass",  // 账号中心里“兑换卡密”的英文写法
    "输入卡密，兑换后将绑定到当前账号。还没有卡密？": "Enter your code to link the pass to this account. Need a pass?",  // 卡密兑换时显示的说明
    "查看价格和购买方式": "See pricing and how to buy",  // 账号中心里“查看价格和购买方式”的英文写法
    "卡密": "Pass code",  // 账号中心里“卡密”的英文写法
    "兑换": "Redeem",  // 账号中心里“兑换”的英文写法
    "账号安全": "Account security",  // 账号中心里“账号安全”的英文写法
    "修改密码": "Change password",  // 账号中心里“修改密码”的英文写法
    "注销账号": "Delete account",  // 账号中心里“注销账号”的英文写法
    "登录设备": "Signed-in devices",  // 账号中心里“登录设备”的英文写法
    "设备": "Device",  // 账号中心里“设备”的英文写法
    "最近登录": "Last sign-in",  // 账号中心里“最近登录”的英文写法
    "状态": "Status",  // 账号中心里“状态”的英文写法
    "有效": "Active",  // 账号中心里“有效”的英文写法
    "更换设备请联系客服": "To switch devices, contact",  // 账号中心里“更换设备请联系客服”的英文写法
    "解绑。": "to unlink your current device.",  // 账号中心里“解绑。”的英文写法
    "退出登录": "Sign out",  // 账号中心里“退出登录”的英文写法
    "登录设备记录": "Device history",  // 账号中心里“登录设备记录”的英文写法
    "注销后账号、授权、设备、会话、验证码及使用记录将永久删除，管理员审计记录会匿名化。此操作无法撤销。": "This permanently deletes your account, license, device links, sessions, verification codes, and usage records. Admin logs will be anonymized. You cannot undo this.",  // 确认注销前说明会失去哪些数据
    "注销前请确认": "Before deleting your account",  // 账号中心里“注销前请确认”的英文写法
    "· 账号内剩余的卡密时长不会保留": "· You’ll lose any time left on your pass.",  // 账号中心中的补充说明
    "· 已绑定的设备会立即失效": "· All linked devices will lose access immediately.",  // 账号中心里“· 已绑定的设备会立即失效”的英文写法
    "· 注销后需要重新注册账号": "· You’ll need to register again to use the service.",  // 账户安全里“· 注销后需要重新注册账号”的英文写法
    "邮件服务尚未配置，暂时无法发送注销验证码。": "Email delivery isn’t configured. A deletion code can’t be sent right now.",  // 提醒检查发信服务是否可用
    "发送注销验证码": "Send deletion code",  // 账户安全里“发送注销验证码”的英文写法
    "请输入「注销」以确认": "Type DELETE to confirm",  // 账户安全里“请输入「注销」以确认”的英文写法
    "永久注销账号": "Permanently delete account",  // 账户安全里“永久注销账号”的英文写法
    "返回账号中心": "Back to account",  // 账户安全里“返回账号中心”的英文写法
    "注销": "DELETE",  // 账户安全里“注销”的英文写法
    "邮件服务尚未配置：验证码生成后请联系客服获取，管理员也可在后台「验证码」页面查看。": "Email delivery isn’t configured. Ask support for the code after requesting it. Admins can find it on the verification codes page.",  // 提醒检查发信服务是否可用
    "新密码": "New password",  // 账户安全里“新密码”的英文写法
    "确认新密码": "Confirm new password",  // 账户安全里“确认新密码”的英文写法
    "确认修改": "Save new password",  // 账户安全里“确认修改”的英文写法
    "再次输入新密码": "Enter the new password again",  // 账户安全里“再次输入新密码”的英文写法
    "出错了 · Yvxin Agent": "Something went wrong · Yvxin Agent",  // 账户安全中的补充说明
    "出错了": "Something went wrong",  // 账户安全里“出错了”的英文写法
    "页面不存在": "Page not found",  // 账户安全里“页面不存在”的英文写法
    "返回首页": "Back to home",  // 账户安全里“返回首页”的英文写法
    "。": ".",  // 账户安全里“。”的英文写法
    "去账号中心兑换 →": "Redeem in your account →",  // 账户安全里“去账号中心兑换 →”的英文写法
    "安装包准备中": "Installer coming soon",  // 账户安全里“安装包准备中”的英文写法
    "请稍后再试，或通过页面底部联系我们。": "Try again later or contact us using the link below.",  // 验证和授权中的补充说明
    "登录": "Sign in",  // 验证和授权里“登录”的英文写法
    "注册": "Sign up",  // 验证和授权里“注册”的英文写法
    "你的账号，一个入口": "One account for your workspace",  // 验证和授权里“你的账号，一个入口”的英文写法
    "查看授权状态、兑换卡密，管理登录设备。": "View your license, redeem a code, and manage signed-in devices.",  // 卡密兑换时显示的说明
    "账号已被封禁": "Your account has been suspended",  // 验证和授权里“账号已被封禁”的英文写法
    "停用": "Disabled",  // 验证和授权里“停用”的英文写法
    "卡密已被封禁": "Pass suspended",  // 验证和授权里“卡密已被封禁”的英文写法
    "已过期": "Expired",  // 验证和授权里“已过期”的英文写法
    "已停用": "Disabled",  // 验证和授权里“已停用”的英文写法
    "未绑定（API Key 线路）": "No pass linked (personal API key)",  // 说明模型选择或密钥的使用方式
    "封禁原因：": "Reason: ",  // 验证和授权里“封禁原因：”的英文写法
    "未命名设备": "Unnamed device",  // 验证和授权里“未命名设备”的英文写法
    "已失效": "Revoked",  // 验证和授权里“已失效”的英文写法
    "暂无设备记录": "No devices found",  // 验证和授权里“暂无设备记录”的英文写法
    "验证码已过期，请重新获取": "Your code expired. Request a new code.",  // 提醒重新获取已过期的验证码
    "验证码尝试次数过多，请重新获取": "Too many attempts. Request a new code.",  // 验证和授权中的补充说明
    "验证码已失效，请重新获取": "This code is no longer valid. Request a new one.",  // 提醒重新获取已过期的验证码
    "验证码发送次数已达每小时上限，请稍后再试。": "You’ve reached the hourly limit for verification codes. Try again later.",  // 提醒用户等一会再试
    "尚未绑定发件邮箱，验证码已生成，请联系管理员获取。": "Email delivery is unavailable. Contact the administrator for the verification code.",  // 与邮箱有关的界面提示
    "邮件服务未配置": "Email delivery isn’t configured.",  // 验证和授权里“邮件服务未配置”的英文写法
    "验证码邮件发送失败，请稍后重试或联系客服。": "The verification email could not be sent. Try again later or contact support.",  // 说明消息没有成功发出
    "页面已过期，请刷新后重试": "This page expired. Refresh and try again.",  // 验证和授权里“页面已过期，请刷新后重试”的英文写法
    "页面已过期，请重试": "This page expired. Please try again.",  // 验证和授权里“页面已过期，请重试”的英文写法
    "请输入有效的邮箱": "Enter a valid email address.",  // 验证和授权里“请输入有效的邮箱”的英文写法
    "邮箱或验证码错误": "Incorrect email address or code.",  // 验证和授权里“邮箱或验证码错误”的英文写法
    "登录尝试过于频繁，请完成验证码后重试": "Too many sign-in attempts. Complete the security check and try again.",  // 提醒用户等一会再试
    "邮箱或密码错误": "Incorrect email address or password.",  // 验证和授权里“邮箱或密码错误”的英文写法
    "账号已停用": "This account is disabled.",  // 验证和授权里“账号已停用”的英文写法
    "登录请求已过期，请返回桌面应用重新登录。": "This sign-in request expired. Return to the desktop app and sign in again.",  // 说明登录步骤或当前登录状态
    "只有完成注册的邮箱才会收到登录验证码。若你还在注册，请先返回注册页完成邮箱验证。已注册用户请检查收件箱和垃圾邮件。": "Only registered accounts receive sign-in codes. If you’re still signing up, return to registration and verify your address. Otherwise, check your inbox and spam folder.",  // 与邮箱有关的界面提示
    "请求过于频繁，请稍后再试": "Too many requests. Please try again later.",  // 提醒用户等一会再试
    "邮箱格式不正确": "Enter a valid email address.",  // 验证和授权里“邮箱格式不正确”的英文写法
    "密码至少 8 位": "Use at least 8 characters for your password.",  // 验证和授权里“密码至少 8 位”的英文写法
    "该邮箱已注册，请直接登录": "This email is already registered. Please sign in.",  // 与邮箱有关的界面提示
    "注册会话已过期，请重新填写注册信息": "Your registration session expired. Please sign up again.",  // 验证和授权中的补充说明
    "注册成功，请使用新账号登录": "Account created. Sign in with your new account.",  // 说明登录步骤或当前登录状态
    "兑换过于频繁，请一分钟后重试": "Too many redemption attempts. Try again in a minute.",  // 提醒用户等一会再试
    "新密码至少 8 位": "Your new password must be at least 8 characters long.",  // 验证和授权里“新密码至少 8 位”的英文写法
    "两次输入的新密码不一致": "The new passwords don’t match.",  // 验证和授权里“两次输入的新密码不一致”的英文写法
    "请输入「注销」两个字确认操作": "Type DELETE to confirm.",  // 执行操作前的确认文字
    "账号不存在": "Account not found.",  // 验证和授权里“账号不存在”的英文写法
    "卡密不存在，请核对后重试": "Pass not found. Check the code and try again.",  // 验证和授权里“卡密不存在，请核对后重试”的英文写法
    "该卡密已被使用": "This pass has already been redeemed.",  // 验证和授权里“该卡密已被使用”的英文写法
    "该卡密已被停用，请联系客服": "This pass has been disabled. Contact support.",  // 说明这张卡暂时不能使用
    "没有访问权限": "Access denied.",  // 验证和授权里“没有访问权限”的英文写法
    "安装包不存在或尚未构建，请联系客服或稍后重试": "The installer is unavailable. Contact support or try again later.",  // 向用户说明安装和卸载的步骤
    "服务器内部错误": "Internal server error.",  // 验证和授权里“服务器内部错误”的英文写法
    "违反平台使用规则": "Violation of the terms of use"  // 验证和授权里“违反平台使用规则”的英文写法
  };  // 固定文案到此为止

  function english(text) {  // 先查固定文案，再处理带数字或日期的句子
    if (Object.prototype.hasOwnProperty.call(strings, text)) return strings[text];  // 只取词表中明确写出的译文
    let match;  // 保存下面各条规则提取出的内容
    if ((match = text.match(/^以下截图来自 Yvxin Agent ([\d.]+)，使用示例账号和演示对话。$/)))  // 从截图说明里取出客户端版本
      return 'These screenshots show Yvxin Agent ' + match[1] + ' with a sample account and demo conversations.';  // 换成英文说明，沿用实际版本号
    if ((match = text.match(/^(登录|注册|验证邮箱|我的账号|修改密码|注销账号) · (.+)$/)))  // 分开网页标题和站点名
      return strings[match[1]] + ' · ' + match[2];  // 只翻译标题，保留站点名
    if ((match = text.match(/^(.+) \/ 账号$/))) return match[1] + ' / Account';  // 保留路径前半段，只翻译账户栏目
    if ((match = text.match(/^有效期 (\d+) 天$/))) return 'Valid for ' + match[1] + (match[1] === '1' ? ' day' : ' days');  // 照原样带上卡密的有效天数
    if ((match = text.match(/^(\d+) 次$/))) return match[1];  // 英文表格只显示次数的数字
    if ((match = text.match(/^封禁至 (.+)$/))) return 'Suspended until ' + match[1];  // 保留解除封禁的时间
    if ((match = text.match(/^(day|month|year) · 剩余 (\d+) 天$/))) {  // 取出套餐类型和剩余天数
      const plan = {day: 'Day', month: 'Monthly', year: 'Annual'}[match[1]];  // 把后台套餐名换成界面上的英文
      return plan + ' pass · ' + match[2] + (match[2] === '1' ? ' day left' : ' days left');  // 根据剩余天数决定用单数还是复数
    }  // 套餐信息处理完毕
    if ((match = text.match(/^验证码将发送到 (.+)，(\d+) 分钟内有效。 修改成功后当前账号的所有登录会被注销，需要重新登录。$/)))  // 识别带收件地址的验证码提示
      return 'We’ll email a code to ' + match[1] + '. It expires in ' + match[2] + ' minutes. Changing your password signs you out on all devices.';  // 显示实际邮箱和有效期
    if ((match = text.match(/^验证码将发送到注册邮箱，(\d+) 分钟内有效。$/)))  // 有的页面只说明会发到注册邮箱
      return 'We’ll send a code to your registered email. It expires in ' + match[1] + ' minutes.';  // 只填入验证码的有效分钟数
    if ((match = text.match(/^查找“(.+) 注册验证码”。 输入验证码后账号才会正式创建。( 在 Gmail 中搜索)?$/)))  // 取出验证邮件里的站点名
      return 'for a verification email from ' + match[1] + '. Enter the code to finish signing up.' + (match[2] ? ' In Gmail, search for' : '');  // 将邮件查找方法换成英文
    if ((match = text.match(/^验证码错误，还可尝试 (\d+) 次$/))) return 'Incorrect code. Attempts left: ' + match[1] + '.';  // 保留还可以输错几次的提示
    if ((match = text.match(/^发件服务器已接受验证码邮件，收件地址为 (.+)。验证码 (\d+) 分钟内有效。若未收到，请检查垃圾邮件和邮箱地址。$/)))  // 从发信结果中取出邮箱和时间
      return 'A verification email is on its way to ' + match[1] + '. The code expires in ' + match[2] + ' minutes. If it doesn’t arrive, check your spam folder and email address.';  // 把有效期和重发限制一起显示
    if ((match = text.match(/^邮箱或密码错误（连续错误 (\d+) 次，(\d+) 次后临时锁定）$/)))  // 提取连续登录失败次数及锁定条件
      return 'Incorrect email or password. Failed attempts: ' + match[1] + ' of ' + match[2] + ' before a temporary lock.';  // 翻译时保留实际失败次数和上限
    if ((match = text.match(/^密码错误次数过多，账号已(?:临时)?锁定至 ([\d :\-]+)，/)))  // 取出密码登录解锁时间
      return 'Too many attempts. Password sign-in is locked until ' + match[1] + '. You can still sign in with an email code.';  // 告知用户什么时候可以重试
    if ((match = text.match(/^卡密兑换成功，有效期至 (.+)$/))) return 'Pass redeemed. Valid until ' + match[1] + '.';  // 兑换成功时带上到期日期
    if ((match = text.match(/^卡密已被封禁，原因：(.+)$/))) return 'Pass suspended. Reason: ' + match[1];  // 封禁提示保留原始原因
    if ((match = text.match(/^该账号已在其他设备登录。单账号仅允许一台设备在线。这是第 (\d+) 次违规，再违规 (\d+) 次将被临时封禁。如确需更换设备，请先在原设备退出，或联系客服 (.+)。$/)))  // 识别其他设备已经登录的提示
      return 'This account is already signed in on another device. Only one device is allowed at a time. Violations: ' + match[1] + '. Attempts left before temporary suspension: ' + match[2] + '. Sign out on your previous device or contact ' + match[3] + '.';  // 保留单设备限制和违规次数
    if ((match = text.match(/^账号已被封禁至 (.+?)。原因：(.*?)。如果有疑问，请联系客服邮箱 (.+) 并讲诉情况，官方会在两天之内给予回复。$/))) {  // 取出封禁期限和封禁原因
      const reason = match[2].replace(/^单账号多设备登录，累计违规 (\d+) 次$/, 'Sign-ins on multiple devices ($1 violations)');  // 单独处理带累计次数的违规原因
      return 'Account suspended until ' + (match[1] === '未知' ? 'further notice' : match[1]) + '. Reason: ' + (strings[reason] || reason) + '. Contact ' + match[3] + ' with any questions. Expect a reply within two days.';  // 期限未知时不编造具体日期
    }  // 账号封禁提示处理完毕
    if ((match = text.match(/^说明：检测到账号在非绑定设备上重复登录。第 (\d+) 次累计违规，封禁 (\d+) 天。如有疑问请联系客服 (.+)。$/)))  // 取出换设备登录的违规次数
      return 'Repeated sign-ins on an unlinked device. Violations: ' + match[1] + '. Suspension: ' + match[2] + ' days. Contact ' + match[3] + '.';  // 显示重复登录的处理规则
    if (text.startsWith('说明：')) return 'Details: ' + text.slice(3);  // 普通说明只翻译开头
    return null;  // 没有匹配规则就交给调用方保留原文
  }  // 动态文案处理完毕

  const changes = [];  // 收集切换语言时需要更新的地方
  function bind(original, write) {  // 记住原文和写回页面的方法
    const key = original.trim().replace(/\s+/g, ' ');  // 查词前去掉多余空白
    const translation = english(key);  // 查找当前文字的英文说法
    if (translation == null) return;  // 没有译文就不动这一处
    const localized = original.replace(original.trim(), () => translation);  // 翻译后保留原有的首尾空格
    changes.push(useEnglish => write(useEnglish ? localized : original));  // 记下如何在原文和译文之间切换
  }  // 这段文字已经登记好

  const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);  // 只遍历网页里的文字节点
  while (walker.nextNode()) {  // 依次读取下一段文字
    const node = walker.currentNode;  // 保留当前节点，方便稍后改回中文
    if (!/[\u4e00-\u9fff。]/.test(node.data) ||  // 没有中文内容就跳过
        node.parentElement.closest('script, style, textarea, body [translate="no"], .site-preferences')) continue;  // 略过脚本、样式和不该翻译的输入内容
    bind(node.data, value => { node.data = value; });  // 更新时只改文字，不破坏原来的标签
  }  // 正文里的文字已检查完
  for (const attribute of ['aria-label', 'placeholder', 'title', 'alt', 'content']) {  // 继续检查读屏说明和输入提示等属性
    for (const el of document.querySelectorAll('[' + attribute + ']')) {  // 查找带有这个属性的元素
      if (el.closest('#demo-toggle, body [translate="no"], .site-preferences')) continue;  // 播放按钮有自己的提示更新逻辑
      bind(el.getAttribute(attribute), value => el.setAttribute(attribute, value));  // 记录这个属性的原值和写回方法
    }  // 检查完带有当前属性的元素
  }  // 所有文字属性登记完毕
  for (const link of document.querySelectorAll('a[href^="mailto:"][href*="subject="]')) {  // 查找用于购买卡密的邮件链接
    const original = link.getAttribute('href');  // 保留原始邮件地址和主题
    const [address, pass] = original.split('?subject=购买');  // 从主题中分出套餐名
    if (pass && strings[pass]) {  // 只改能查到英文名的套餐
      const article = pass === '年卡' ? 'an' : 'a';  // 年卡的英文名称前面用 an
      const localized = address + '?subject=' + encodeURIComponent('Purchase ' + article + ' ' + strings[pass].toLowerCase());  // 把英文购买主题编码进邮件链接
      changes.push(useEnglish => link.setAttribute('href', useEnglish ? localized : original));  // 切回中文时恢复原链接
    }  // 购买主题准备完毕
  }  // 邮件链接登记完毕
  // Each demo is captured twice from the same build, with matching timelines.
  for (const el of document.querySelectorAll('.wide-product img, .wide-product a, #agent-demo, #agent-demo a')) {  // 找出工作台预览、原图链接和演示视频
    for (const attr of ['poster', 'src', 'href']) {  // 分别检查封面、图片地址和原图地址
      const original = el.getAttribute(attr);  // 保存中文界面的素材地址
      if (!original || !/-045\.(?:png|mp4)$/.test(original)) continue;  // 只切换有配套英文版的这批素材
      const localized = original.replace(/\.(png|mp4)$/, '-en.$1');  // 英文素材在扩展名前多一个语言标记
      changes.push(useEnglish => {  // 切换语言时再选用对应的文件
        const next = useEnglish ? localized : original;  // 按当前语言选中目标地址
        if (el.getAttribute(attr) === next) return;  // 已经是目标素材就不重新加载
        if (attr === 'src' && el.tagName === 'VIDEO') {  // 换视频时要保留播放进度
          const playing = !el.paused;  // 记下换语言前是否正在播放
          const position = el.currentTime;  // 记下已经播到第几秒
          el.src = next;  // 加载另一种语言的演示视频
          if (position) el.currentTime = position;  // 从刚才的位置继续
          if (playing) el.play().catch(() => {});  // 先前正在播放才尝试自动续播
        } else {  // 普通图片和链接可以直接替换
          el.setAttribute(attr, next);  // 写入对应语言的资源地址
        }  // 本次资源已切换
      });  // 保存这次切换需要做的事
    }  // 当前素材的地址都已处理
  }  // 预览资源检查完毕
  function apply() {  // 一次刷新整页需要翻译的内容
    const useEnglish = document.documentElement.lang === 'en';  // 读取页面当前的语言
    changes.forEach(change => change(useEnglish));  // 逐个应用刚才保存的更新方法
  }  // 本轮切换完成
  document.addEventListener('languagechange', apply);  // 语言按钮发出通知后更新页面
  if (document.documentElement.lang === 'en') apply();  // 首次打开英文页时立即翻译
})();  // 网页翻译脚本初始化完成

