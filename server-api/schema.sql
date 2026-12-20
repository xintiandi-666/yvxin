-- ai-agent 核心数据库结构（MySQL 8.x, utf8mb4）
-- 由 db.init_schema() 执行，所有表均为 IF NOT EXISTS，可重复运行。

-- 账号资料、封禁状态与当前绑定设备。
-- 还没有账号表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS accounts (
    -- 给每条账号记录分配不重复的递增编号
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 每个邮箱只能注册一个账号
    email           VARCHAR(190) NOT NULL UNIQUE,
    -- 昵称，没填就留空
    username        VARCHAR(50)  NOT NULL DEFAULT '',
    -- 保存密码的哈希值，验证时用它比对
    password_hash   VARCHAR(100) NOT NULL,
    -- 新账号默认正常，也可以封禁或停用
    status          ENUM('active','banned','disabled') NOT NULL DEFAULT 'active',
    -- 累计违规次数，解封后仍保留
    violation_count INT NOT NULL DEFAULT 0,
    -- 封禁截止时间，未封禁时留空
    ban_until       DATETIME NULL,
    -- 封禁的主要原因
    ban_reason      VARCHAR(255) NULL,
    -- 封禁时附带的补充说明
    ban_note        TEXT NULL,
    -- 账号当前绑定的设备编号
    active_device_id   VARCHAR(64) NULL,
    -- 方便用户认出已绑定的设备
    active_device_name VARCHAR(100) NULL,
    -- 上次成功登录的时间
    last_login_at   DATETIME NULL,
    -- 上次登录时的来源地址
    last_login_ip   VARCHAR(64) NULL,
    -- 新增记录时自动填入当前时间
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 创建和修改记录时自动更新时间
    updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    -- 方便按状态筛选
    KEY idx_status (status),
    -- 方便找出已到解封时间的账号
    KEY idx_ban_until (ban_until)
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 账号使用过的设备及撤销状态。
-- 还没有设备表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS devices (
    -- 给每条设备记录分配不重复的递增编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 用账号编号关联到账号表
    account_id  BIGINT NOT NULL,
    -- 用来区分不同的登录设备
    device_id   VARCHAR(64) NOT NULL,
    -- 在设备列表里展示的名称
    device_name VARCHAR(100) NOT NULL DEFAULT '',
    -- 首次记录这台设备的时间
    first_seen  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 上一次记录到这台设备活动的时间
    last_seen   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 默认有效，撤销后记为 1
    revoked     TINYINT(1) NOT NULL DEFAULT 0,
    -- 同一个账号和设备组合只保留一条记录
    UNIQUE KEY uniq_account_device (account_id, device_id),
    -- 只关联已有账号，删除账号时一并清除相关设备
    CONSTRAINT fk_devices_account FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 浏览器登录与客户端兑换之间的一次性票据。
-- 还没有登录票据表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS login_tickets (
    -- 桌面端兑换登录结果时用的一次性票据，不能重复
    ticket      CHAR(43) PRIMARY KEY,
    -- 用账号编号关联到账号表
    account_id  BIGINT NOT NULL,
    -- 用来区分不同的登录设备
    device_id   VARCHAR(64) NOT NULL,
    -- 校验票据是否属于同一次登录请求
    challenge   VARCHAR(128) NOT NULL,
    -- 发起请求的客户端地址
    client_ip   VARCHAR(64) NULL,
    -- 到了这个时间就过期
    expires_at  DATETIME NOT NULL,
    -- 兑换票据后记下使用时间，以免重复兑换
    used_at     DATETIME NULL,
    -- 方便按到期时间查找或清理记录
    KEY idx_expires (expires_at),
    -- 只关联已有账号，删除账号时一并清除相关登录票据
    CONSTRAINT fk_tickets_account FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 访问会话及其撤销记录。
-- 还没有会话表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS sessions (
    -- 每个会话令牌都有独立的编号
    jti         CHAR(32) PRIMARY KEY,
    -- 用账号编号关联到账号表
    account_id  BIGINT NOT NULL,
    -- 用来区分不同的登录设备
    device_id   VARCHAR(64) NOT NULL,
    -- 区分访问令牌和刷新令牌
    token_type  ENUM('access','refresh') NOT NULL,
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 到了这个时间就过期
    expires_at  DATETIME NOT NULL,
    -- 默认有效，撤销后记为 1
    revoked     TINYINT(1) NOT NULL DEFAULT 0,
    -- 方便按账号编号查找相关记录
    KEY idx_account (account_id),
    -- 方便按到期时间查找或清理记录
    KEY idx_expires (expires_at),
    -- 只关联已有账号，删除账号时一并清除相关会话
    CONSTRAINT fk_sessions_account FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 封禁处理历史。
-- 还没有封禁记录表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS ban_records (
    -- 自动为每条记录分配唯一编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 用账号编号关联到账号表
    account_id  BIGINT NOT NULL,
    -- 记录这次是第几次违规
    violation_no INT NOT NULL,
    -- 区分多设备违规、手动处理和其他原因
    ban_type    ENUM('multi_device','manual','other') NOT NULL DEFAULT 'multi_device',
    -- 封禁或解封的理由
    reason      VARCHAR(255) NOT NULL,
    -- 留给这次处理的补充说明
    note        TEXT NULL,
    -- 本次处理开始生效的时间
    start_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 本次处理的截止时间
    end_at      DATETIME NOT NULL,
    -- 记录谁执行了操作，默认由系统处理
    operator    VARCHAR(50) NOT NULL DEFAULT 'system',
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 方便按账号编号查找相关记录
    KEY idx_account (account_id),
    -- 只关联已有账号，删除账号时一并清除相关封禁记录
    CONSTRAINT fk_ban_records_account FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- license_cards 业务记录。
-- 还没有卡密表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS license_cards (
    -- 给每条卡密记录分配不重复的递增编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 用卡密的哈希值查重和兑换，不保存完整卡密
    code_hash   CHAR(64) NOT NULL UNIQUE,
    -- 保留卡密最后四位，方便后台搜索
    code_tail   CHAR(4) NOT NULL,
    -- 区分日卡、月卡和年卡
    plan        ENUM('day','month','year') NOT NULL,
    -- 兑换这张卡能增加的天数
    duration_days INT NOT NULL,
    -- 区分未兑换、已兑换和停用，新卡默认未兑换
    status      ENUM('unused','used','disabled') NOT NULL DEFAULT 'unused',
    -- 有值就表示这张卡被封禁，和是否兑换分开记录
    ban_reason  VARCHAR(160) NULL,
    -- 兑换这张卡的账号编号
    used_by     BIGINT NULL,
    -- 记录实际使用时间，未使用时留空
    used_at     DATETIME NULL,
    -- 记录谁生成了这张卡
    created_by  VARCHAR(50) NOT NULL DEFAULT 'admin',
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 方便按状态筛选
    KEY idx_status (status),
    -- 方便查出指定账号已兑换的卡
    KEY idx_used_by (used_by),
    -- 方便用卡密后四位查找
    KEY idx_card_tail (code_tail)
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 卡密兑换后关联到账号的授权。
-- 还没有授权表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS licenses (
    -- 给每条授权记录分配不重复的递增编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 用账号编号关联到账号表
    account_id  BIGINT NOT NULL,
    -- 记录当前授权对应的卡密编号
    card_id     BIGINT NULL,
    -- 区分日卡、月卡和年卡
    plan        ENUM('day','month','year') NOT NULL,
    -- 授权从何时开始
    started_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 到了这个时间就过期
    expires_at  DATETIME NOT NULL,
    -- 记录授权是否有效、过期或已撤销
    status      ENUM('active','expired','revoked') NOT NULL DEFAULT 'active',
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 每个账号只保留一份授权，续费时更新原记录
    UNIQUE KEY uniq_account (account_id),
    -- 方便从卡密反查当前授权
    KEY idx_card_id (card_id),
    -- 只关联已有账号，删除账号时一并清除相关授权
    CONSTRAINT fk_licenses_account FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 模型请求日志。
-- 还没有模型调用记录表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS model_logs (
    -- 自动为每条记录分配唯一编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 用账号编号关联到账号表
    account_id  BIGINT NOT NULL,
    -- 区分个人密钥和卡密线路
    route       ENUM('api_key','card') NOT NULL,
    -- 这次请求使用的模型名
    model       VARCHAR(80) NOT NULL,
    -- 这次调用的结果，例如成功或失败原因
    status      VARCHAR(30) NOT NULL,
    -- 模型收到的输入用量，按 token 计
    prompt_tokens INT NOT NULL DEFAULT 0,
    -- 模型生成的输出用量，按 token 计
    completion_tokens INT NOT NULL DEFAULT 0,
    -- 发起请求的客户端地址
    client_ip   VARCHAR(64) NULL,
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 方便按账号编号查找相关记录
    KEY idx_account (account_id),
    -- 方便按记录时间筛选
    KEY idx_created (created_at)
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 管理员操作审计。
-- 还没有管理员操作表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS admin_logs (
    -- 给每条管理员操作记录分配不重复的递增编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 发起操作的管理员名称
    admin_name  VARCHAR(50) NOT NULL,
    -- 操作类型，例如解绑设备
    action      VARCHAR(60) NOT NULL,
    -- 这次操作针对的账号或对象
    target      VARCHAR(120) NOT NULL DEFAULT '',
    -- 方便按操作对象和动作查找历史日志
    KEY idx_log_target_action (target, action),
    -- 可选的补充信息
    detail      TEXT NULL,
    -- 记录请求来自哪个地址
    ip          VARCHAR(64) NULL,
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 方便按记录时间筛选
    KEY idx_created (created_at)
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- app_versions 业务记录。
-- 还没有发行版本表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS app_versions (
    -- 给每条发行版本记录分配不重复的递增编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 版本号不能重复，重复发布时可更新原记录
    version     VARCHAR(30) NOT NULL,
    -- 允许继续使用的最低版本号
    min_version VARCHAR(30) NOT NULL,
    -- 获取这一版安装包的地址
    download_url VARCHAR(255) NOT NULL,
    -- 用于核对安装包内容的 SHA-256 校验值
    sha256      CHAR(64) NOT NULL DEFAULT '',
    -- 这一版更新了什么
    notes       TEXT NULL,
    -- 是否将此版本标为当前发行版
    is_active   TINYINT(1) NOT NULL DEFAULT 1,
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 同一版本号只能有一条发布记录
    UNIQUE KEY uniq_version (version)
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- audit_events 业务记录。
-- 还没有账号事件表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS audit_events (
    -- 给每条账号事件记录分配不重复的递增编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 有相关账号时填它的编号，没有则留空
    account_id  BIGINT NULL,
    -- 发生的账号事件，例如自动封禁
    event       VARCHAR(60) NOT NULL,
    -- 可选的补充信息
    detail      VARCHAR(500) NULL,
    -- 记录请求来自哪个地址
    ip          VARCHAR(64) NULL,
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 方便按账号编号查找相关记录
    KEY idx_account (account_id),
    -- 方便按记录时间筛选
    KEY idx_created (created_at)
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 登录尝试与限流统计。
-- 还没有登录尝试表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS login_attempts (
    -- 给每条登录尝试记录分配不重复的递增编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 本次登录请求的来源地址
    ip          VARCHAR(64) NOT NULL,
    -- 本次尝试登录的邮箱
    email       VARCHAR(190) NOT NULL,
    -- 记录这次登录是否成功，默认记为失败
    success     TINYINT(1) NOT NULL DEFAULT 0,
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 方便统计同一地址对某个邮箱的登录尝试
    KEY idx_ip_email (ip, email),
    -- 方便按邮箱单独查找登录尝试
    KEY idx_attempt_email (email),
    -- 方便按记录时间筛选
    KEY idx_created (created_at)
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- admin_users 业务记录。
-- 还没有管理员表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS admin_users (
    -- 给每条管理员记录分配不重复的递增编号
    id            INT AUTO_INCREMENT PRIMARY KEY,
    -- 管理员登录名不能重复
    username      VARCHAR(50) NOT NULL UNIQUE,
    -- 保存密码的哈希值，验证时用它比对
    password_hash VARCHAR(100) NOT NULL,
    -- 新增记录时自动填入当前时间
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 创建和修改记录时自动更新时间
    updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 尚未完成邮箱验证的注册信息。
-- 还没有待验证的注册信息表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS pending_registrations (
    -- 给每条待验证的注册信息记录分配不重复的递增编号
    id            BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 每个邮箱只保留一份待验证的注册资料
    email         VARCHAR(190) NOT NULL UNIQUE,
    -- 昵称，没填就留空
    username      VARCHAR(50) NOT NULL DEFAULT '',
    -- 保存密码的哈希值，验证时用它比对
    password_hash VARCHAR(100) NOT NULL,
    -- 到了这个时间就过期
    expires_at    DATETIME NOT NULL,
    -- 新增记录时自动填入当前时间
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 按用途区分的邮箱验证码与尝试次数。
-- 还没有邮箱验证码表时才创建，已有数据会保留
CREATE TABLE IF NOT EXISTS email_codes (
    -- 给每条邮箱验证码记录分配不重复的递增编号
    id          BIGINT AUTO_INCREMENT PRIMARY KEY,
    -- 接收验证码的邮箱
    email       VARCHAR(190) NOT NULL,
    -- 区分注册、登录、重置密码和注销验证码
    purpose     ENUM('register','login','reset','delete') NOT NULL,
    -- 六位验证码按文本保存，开头的零也能保留
    code        CHAR(6) NOT NULL,
    -- 发起请求的客户端地址
    client_ip   VARCHAR(64) NULL,
    -- 这条验证码已尝试核验的次数
    attempts    INT NOT NULL DEFAULT 0,
    -- 标为 1 后不能再用这条验证码
    used        TINYINT(1) NOT NULL DEFAULT 0,
    -- 到了这个时间就过期
    expires_at  DATETIME NOT NULL,
    -- 新增记录时自动填入当前时间
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 方便查找指定邮箱和用途下未用过的验证码
    KEY idx_email_purpose (email, purpose, used),
    -- 方便按邮箱、用途和时间统计发码次数
    KEY idx_code_rate (email, purpose, created_at),
    -- 方便按到期时间查找或清理记录
    KEY idx_expires (expires_at)
-- 用 InnoDB 存放这张表，字符集和排序规则与建库时保持一致
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
