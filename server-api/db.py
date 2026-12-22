"""MySQL 数据访问层。所有 SQL 参数化，连接按请求短连接。"""  # 集中处理账号、会话、授权和日志的数据库操作

# 数据库访问集中在此；路由负责请求校验，本模块负责 SQL、事务与记录转换。

import hashlib  # 计算卡密和登录请求的摘要
import secrets  # 生成随机票据、卡密和验证码
from contextlib import contextmanager  # 让游标能配合 with 自动收尾
from datetime import datetime, timedelta  # 读取当前时间并计算有效期

import mysql.connector  # 使用 MySQL 驱动连接数据库

import config  # 读取数据库连接参数和业务设置


def _connect(with_database: bool = True):  # 建库前可以先连接服务器，不指定数据库
    kw = dict(config.DB_CONFIG)  # 复制配置，避免影响下一次连接
    if not with_database:  # 首次建库时目标库可能还不存在
        kw.pop("database", None)  # 只从这份副本里移除库名
    return mysql.connector.connect(**kw)  # 把整理好的参数传给 MySQL 驱动


@contextmanager  # 让下面的函数可以在 with 中使用
def cursor(commit: bool = False, dictionary: bool = True):  # 默认查询返回字典，需要写入时由调用方指定提交
    conn = _connect()  # 给这次操作单独开一个连接
    cur = conn.cursor(dictionary=dictionary)  # 按需让查询结果能用列名取值
    try:  # 把调用方的读写操作也放进异常处理范围
        yield cur  # 让调用方在 with 中使用这个游标
        if commit:  # 只有明确要求提交才保存写入
            conn.commit()  # 把这次事务的改动一起提交
    except Exception:  # 执行或提交出错时走这里
        conn.rollback()  # 撤回当前事务尚未提交的修改
        raise  # 把原来的异常交还给调用方
    finally:  # 无论成败都要释放资源
        cur.close()  # 先关闭游标
        conn.close()  # 再释放数据库连接


def init_schema() -> None:  # 建库、建表并补齐旧版数据库缺少的结构
    db_name = config.DB_CONFIG["database"]  # 读取配置的目标库名
    conn = _connect(with_database=False)  # 先连接服务器，避免目标库不存在导致连接失败
    try:  # 确保建库后能释放连接
        cur = conn.cursor()  # 取得执行建库命令的游标
        cur.execute(  # 设置目标库的名称和默认字符集
            f"CREATE DATABASE IF NOT EXISTS `{db_name}` "  # 只有库名还不存在时才创建
            "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"  # 让数据库能保存中文和表情等字符
        )  # 建库语句结束
        conn.commit()  # 提交建库操作
        cur.close()  # 释放建库用的游标
    finally:  # 即使执行出错也要断开
        conn.close()  # 关闭这次未指定库名的连接

    schema = (config.BASE_DIR / "schema.sql").read_text(encoding="utf-8")  # 按 UTF-8 读取项目自带的建表脚本
    conn = _connect()  # 这次连接刚准备好的数据库
    try:  # 保证建表失败也能关闭连接
        cur = conn.cursor()  # 取一个游标依次执行脚本
        for statement in [s.strip() for s in schema.split(";") if s.strip()]:  # 按分号拆开语句，忽略空白段
            cur.execute(statement)  # 一次执行一条建表语句
        conn.commit()  # 提交这批建表操作
        cur.close()  # 建表完成后释放游标
    finally:  # 无论是否有异常都要收尾
        conn.close()  # 用完就断开连接
    _ensure_columns()  # 补上老账号表缺少的字段
    ensure_card_schema()  # 补充卡密封禁字段和常用索引
    ensure_login_pages()  # 为浏览器和桌面端准备登录状态表
    ensure_admin_sessions()  # 准备后台管理员会话表


def ensure_login_pages():  # 分开保存浏览器页面和桌面端的登录状态
    """在已有库上也能添加短期网页状态，多进程服务共用同一份记录。"""  # 各进程都从同一个数据库读取登录进度
    with cursor(commit=True) as cur:  # 一次准备好两张登录状态表
        cur.execute("""
            CREATE TABLE IF NOT EXISTS login_pages (
                attempt BINARY(32) NOT NULL,
                page_id BINARY(16) NOT NULL,
                closed BOOLEAN NOT NULL,
                seen_at DATETIME(3) NOT NULL,
                PRIMARY KEY (attempt, page_id),
                INDEX idx_seen_at (seen_at)
            ) ENGINE=InnoDB
        """)  # 执行浏览器页面状态的建表语句

        # 桌面轮询与浏览器页面心跳分开，网页本身不能延长登录入口有效期。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS desktop_logins (
                attempt BINARY(32) PRIMARY KEY,
                seen_at DATETIME(3) NOT NULL,
                finished BOOLEAN NOT NULL DEFAULT FALSE,
                INDEX idx_seen_at (seen_at)
            ) ENGINE=InnoDB
        """)  # 执行桌面端状态的建表语句


def _desktop_attempt(device_id, challenge, ip):  # 为桌面端的这次登录生成查表用的标识
    return hashlib.sha256(_login_attempt(device_id, challenge) + ip.encode()).digest()  # 把来源地址也算进去，区分不同来源的请求


def desktop_poll(device_id, challenge, ip, finished=False):  # 客户端每次轮询都来更新等待状态
    """只有桌面端的轮询可以更新登录窗口，已结束的请求不会被迟到的轮询重新打开。"""  # 结束标记一旦设上就会保留
    with cursor(commit=True) as cur:  # 把清理和本次轮询更新一起提交
        cur.execute("DELETE FROM desktop_logins WHERE seen_at < NOW() - INTERVAL 1 DAY LIMIT 100")  # 每次最多清掉一百条超过一天没更新的记录
        cur.execute("""
            INSERT INTO desktop_logins (attempt, seen_at, finished) VALUES (%s,NOW(3),%s)
            ON DUPLICATE KEY UPDATE seen_at=NOW(3), finished=(finished OR %s)
        """, (_desktop_attempt(device_id, challenge, ip), finished, finished))  # 插入和更新两处都需要传入结束标记


def desktop_waiting(device_id, challenge, ip):  # 查看桌面端是否还在等待这次登录
    with cursor() as cur:  # 只查状态，不需要提交
        cur.execute("SELECT finished, seen_at >= NOW(3) - INTERVAL 15 SECOND AS recent "  # 判断最近 15 秒是否收到过轮询，同时取出结束标记
                    "FROM desktop_logins WHERE attempt=%s",  # 只查当前这次桌面登录
                    (_desktop_attempt(device_id, challenge, ip),))  # 用设备、验证参数和地址还原请求标识
        row = cur.fetchone()  # 每个标识最多有一条记录
        if row is None:  # 完全没有记录时区分于已结束
            return None  # 告诉调用方这次登录状态未知
        return bool(row["recent"] and not row["finished"])  # 近期仍有轮询且没有结束才算在等


def _login_attempt(device_id, challenge):  # 为同一设备发起的这次登录生成统一标识
    return hashlib.sha256(f"{device_id}\0{challenge}".encode()).digest()  # 用零字节隔开设备编号和验证参数，再计算摘要


def report_login_page(device_id, challenge, page_id, event):  # 接收浏览器上报的打开、心跳或关闭事件
    closed = event == "close"  # 只有关闭事件会把页面标为已关
    with cursor(commit=True) as cur:  # 记录本次上报并按需清理旧数据
        if event == "open":  # 只在打开新页面时做清理
            cur.execute("DELETE FROM login_pages WHERE seen_at < NOW() - INTERVAL 1 DAY")  # 删掉超过一天没更新的页面记录
        # 每份文档单独记录。关闭后到达的旧心跳不能重新打开同一份文档。
        cur.execute("""
            INSERT INTO login_pages (attempt, page_id, closed, seen_at)
            VALUES (%s, %s, %s, NOW(3))
            ON DUPLICATE KEY UPDATE seen_at=IF(closed, seen_at, NOW(3)), closed=(closed OR %s)
        """, (_login_attempt(device_id, challenge), bytes.fromhex(page_id), closed, closed))  # 页面编号从十六进制转为字节，插入和更新都传关闭标记


def login_page_state(device_id, challenge):  # 综合同一次登录的所有页面判断当前状态
    with cursor() as cur:  # 从各页面最后一次上报推断状态
        cur.execute("""
            SELECT MAX(CASE WHEN NOT closed AND seen_at >= NOW(3) - INTERVAL 3 MINUTE THEN 3
                            WHEN closed AND seen_at >= NOW(3) - INTERVAL 3 SECOND THEN 2
                            WHEN NOT closed THEN 1 ELSE 0 END) AS presence
            FROM login_pages WHERE attempt=%s
        """, (_login_attempt(device_id, challenge),))  # 用登录标识限定查询范围
        # 刷新或切换登录方式时，留出时间让新文档上线。断线与主动关闭分别提示。
        return {None: "unknown", 3: "open", 2: "changing", 1: "disconnected",  # 把优先级换成状态名，没找到任何页面就记为未知
                0: "closed"}[cur.fetchone()["presence"]]  # 零表示已关闭，按查询结果选出状态


def ensure_card_schema():  # 给已有数据库补齐卡密功能所需的字段和索引
    """旧库仅新增可空字段和缺失索引，已有等效左前缀索引不重复创建。"""  # 相同字段顺序的索引能复用就不重建
    indexes = (  # 依次列出表名、索引名和对应的字段
        ("license_cards", "idx_card_tail", "code_tail"),  # 按卡密尾号查找
        ("licenses", "idx_card_id", "card_id"),  # 从卡密反查账号授权
        ("login_attempts", "idx_attempt_email", "email"),  # 按邮箱找登录尝试
        ("email_codes", "idx_code_rate", "email, purpose, created_at"),  # 统计同一邮箱某类验证码的发送频率
        ("admin_logs", "idx_log_target_action", "target, action"),  # 按操作对象和动作筛选管理员日志
    )  # 待检查的索引列到这里
    with cursor(commit=True) as cur:  # 将缺少的字段和索引补到当前库
        cur.execute("SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() "  # 在当前库的字段清单中查找
                    "AND TABLE_NAME='license_cards' AND COLUMN_NAME='ban_reason'")  # 确认卡密表是否已有封禁原因这一列
        if not cur.fetchone():  # 查不到才补字段
            cur.execute("ALTER TABLE license_cards ADD COLUMN ban_reason VARCHAR(160) NULL")  # 允许老卡密的封禁原因为空
        cur.execute("SELECT TABLE_NAME, GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS cols "  # 按索引中的先后顺序拼出列名
                    "FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() "  # 只看当前库已有的索引
                    "GROUP BY TABLE_NAME, INDEX_NAME")  # 同一张表的每个索引各占一行
        existing = [(r["TABLE_NAME"], (r["cols"] or "") + ",") for r in cur.fetchall()]  # 在列名末尾加逗号，避免只匹配到字段名的一部分
        for table, name, columns in indexes:  # 逐个检查所需索引
            prefix = columns.replace(" ", "") + ","  # 去掉列名间的空格，统一末尾分隔符
            if not any(t == table and c.startswith(prefix) for t, c in existing):  # 同一张表没有以这些列开头的索引时才新建
                cur.execute(f"ALTER TABLE {table} ADD INDEX {name} ({columns})")  # 按清单给目标表添加索引


def _ensure_columns() -> None:  # 检查登录失败和锁定账号所需的字段
    """为旧库补充新增列。"""  # 老版本升级时保留已有数据
    wanted = {  # 列出要检查的表和字段定义
        "accounts": {  # 当前只需检查账号表
            "failed_login_attempts": "INT NOT NULL DEFAULT 0",  # 新加的失败计数从零开始
            "locked_until": "DATETIME NULL",  # 没有锁定时截止时间为空
        },  # 账号字段列到这里
    }  # 待检查的表列到这里
    with cursor(commit=True) as cur:  # 在目标库上补齐缺失字段
        for table, columns in wanted.items():  # 依次处理清单里的每张表
            cur.execute(  # 先查这张表已有的字段
                "SELECT COLUMN_NAME FROM information_schema.COLUMNS "  # 只需要字段名称
                "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",  # 用库名和表名一起限定查询
                (config.DB_CONFIG["database"], table),  # 传入配置的数据库和当前表
            )  # 字段查询结束
            existing = {row["COLUMN_NAME"] for row in cur.fetchall()}  # 把已有字段名放入集合，方便查重
            for name, definition in columns.items():  # 逐列对照期望的定义
                if name not in existing:  # 已经存在的列保持不变
                    cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{name}` {definition}")  # 按清单的定义添加缺失字段


def _now() -> datetime:  # 统一获取应用所在机器的当前时间
    return datetime.now()  # 返回本机日期和时间


# ---------------------------------------------------------------------------
# 账号
# ---------------------------------------------------------------------------
def create_account(email: str, password_hash: str, username: str = "") -> int:  # 用邮箱、密码哈希和可选昵称创建账号
    with cursor(commit=True) as cur:  # 账号写入成功后提交
        cur.execute(  # 新建一条账号记录
            "INSERT INTO accounts (email, username, password_hash) VALUES (%s, %s, %s)",  # 只保存邮箱、昵称和密码哈希，其余字段用默认值
            (email.lower(), username, password_hash),  # 统一用小写邮箱入库
        )  # 新增账号的语句结束
        return cur.lastrowid  # 把数据库分配的新账号编号交给调用方


def get_account_by_email(email: str) -> dict | None:  # 用登录邮箱查找账号
    with cursor() as cur:  # 只读取账号资料
        cur.execute("SELECT * FROM accounts WHERE email = %s", (email.lower(),))  # 按和注册时相同的小写形式查找
        return cur.fetchone()  # 邮箱唯一，查不到就返回空值


def get_account(account_id: int) -> dict | None:  # 按账号编号读取完整资料
    with cursor() as cur:  # 用只读查询获取账号
        cur.execute("SELECT * FROM accounts WHERE id = %s", (account_id,))  # 只查指定编号
        return cur.fetchone()  # 返回匹配账号，没有就返回空值


def set_password(account_id: int, password_hash: str) -> None:  # 为指定账号换上新的密码哈希
    with cursor(commit=True) as cur:  # 保存本次密码修改
        cur.execute("UPDATE accounts SET password_hash = %s WHERE id = %s", (password_hash, account_id))  # 只覆盖目标账号的密码哈希


# 仅保留操作者、操作类型、时间；不保留用户标识、自由文本或 IP。
ACCOUNT_ACTIONS = ("register", "ticket_issued", "password_changed", "ban_account",  # 列出需要在注销时隐去个人信息的账号操作
                   "unban_account", "unbind_device", "reset_password",  # 还包括解封、解绑和重置密码
                   "delete_account", "account_deleted")  # 同时兼容管理员删除和用户自行注销
REMOVED_TARGET = "已删除账号"  # 匿名化后统一用这个名字代替邮箱


def _redact_account_logs(cur, email, through_id=None):  # 隐去指定邮箱对应的管理员日志中的个人信息
    # 旧库可能有同邮箱重新注册的账号，回填时只处理对应删除事件之前的记录。
    placeholders = ",".join(["%s"] * len(ACCOUNT_ACTIONS))  # 每种操作各留一个参数位置
    sql = ("UPDATE admin_logs SET target=%s, detail=NULL, ip=NULL "  # 替换操作对象，同时清掉详情和来源地址
           f"WHERE target=%s AND action IN ({placeholders})")  # 只处理此邮箱对应的账号类操作
    args = (REMOVED_TARGET, email, *ACCOUNT_ACTIONS)  # 按查询中的顺序传入占位名称、邮箱和操作清单
    if through_id is not None:  # 回填旧日志时可以指定处理到哪条记录
        sql += " AND id<=%s"  # 保留该编号之后的日志
        args += (through_id,)  # 补上编号上限这个查询参数
    cur.execute(sql, args)  # 执行匿名化更新
    return cur.rowcount  # 返回本次修改的日志条数


def redact_deleted_account_logs() -> int:  # 补处理旧版删除账号时留下的个人信息
    """旧版删除日志的一次性回填。可重复执行，不按当前账号是否存在推测归属。"""  # 按历史删除记录确定范围，避免误伤重新注册的账号
    with cursor(commit=True) as cur:  # 将这批匿名化处理一起提交
        cur.execute("SELECT target, MAX(id) AS last_id FROM admin_logs "  # 找出每个邮箱最后一次删除的日志编号
                    "WHERE action IN ('delete_account','account_deleted') AND target LIKE '%@%' "  # 只取仍然带邮箱的两种删除记录
                    "GROUP BY target")  # 同一邮箱合并统计
        return sum(_redact_account_logs(cur, row["target"], row["last_id"])  # 按邮箱和最后删除编号处理并累加修改数
                   for row in cur.fetchall())  # 遍历刚查到的所有删除记录


def delete_account(account_id: int, *, operator: str | None = None) -> bool:  # 删除指定账号，按操作者区分管理员删除和本人注销
    """在同一事务里清除账号及关联数据，审计写入失败也会回滚。"""  # 清理数据和写入审计必须一起成功
    with cursor(commit=True) as cur:  # 以下删除操作放在同一笔事务中
        cur.execute("SELECT email FROM accounts WHERE id=%s FOR UPDATE", (account_id,))  # 先锁定账号并取回邮箱，避免清理时资料被改动
        row = cur.fetchone()  # 读取锁定的账号
        if not row:  # 账号已经不存在就无需继续
            return False  # 告诉调用方这次没有删除账号
        email = row["email"]  # 其他几张表需要按邮箱清理
        # 网页状态以设备和挑战值的组合为键，必须在票据级联删除之前定位。
        cur.execute("SELECT device_id, challenge, client_ip FROM login_tickets WHERE account_id=%s",  # 先找出票据对应的登录请求信息
                    (account_id,))  # 只取待删账号的票据
        for ticket in cur.fetchall():  # 按票据逐个清理两端的登录状态
            cur.execute("DELETE FROM desktop_logins WHERE attempt=%s",  # 清除桌面端的等待记录
                        (_desktop_attempt(ticket["device_id"], ticket["challenge"], ticket["client_ip"] or ""),))  # 用票据里的设备、验证参数和地址还原标识
            cur.execute("DELETE FROM login_pages WHERE attempt=%s",  # 清除浏览器的页面状态
                        (_login_attempt(ticket["device_id"], ticket["challenge"]),))  # 浏览器记录只用设备和验证参数定位
        for table in ("login_attempts", "email_codes", "pending_registrations"):  # 这些记录通过邮箱关联到账号
            cur.execute(f"DELETE FROM {table} WHERE email=%s", (email,))  # 按邮箱删除每张表里的相关数据
        for table in ("model_logs", "audit_events"):  # 模型日志和账号事件用编号关联
            cur.execute(f"DELETE FROM {table} WHERE account_id=%s", (account_id,))  # 按账号编号清理这两类记录
        # 保留库存和防二次兑换状态，清除兑换人和兑换时间。
        cur.execute("UPDATE license_cards SET used_by=NULL, used_at=NULL, "  # 清空卡密上的兑换人和使用时间，保留原有兑换状态
                    "ban_reason=IF(ban_reason IS NULL,NULL,'该卡已停用') WHERE used_by=%s",  # 把旧封禁说明换成通用提示，未封禁的卡仍留空
                    (account_id,))  # 只清理这个账号用过的卡
        _redact_account_logs(cur, email)  # 从相关管理员操作记录中去掉个人信息
        # 外键级联清除设备、登录票据、会话、封禁记录和授权。
        cur.execute("DELETE FROM accounts WHERE id=%s", (account_id,))  # 删除账号，关联表按外键规则一并清理
        cur.execute("INSERT INTO admin_logs (admin_name, action, target) VALUES (%s,%s,%s)",  # 留下一条不含邮箱的删除记录
                    (operator or "system", "delete_account" if operator else "account_deleted",  # 区分管理员删除和用户自行注销
                     REMOVED_TARGET))  # 操作对象统一记为已删除账号
        return True  # 删除和审计都已完成


def list_accounts(keyword: str = "", limit: int = 200) -> list[dict]:  # 供后台按邮箱或昵称查找账号，默认取最近两百条
    like = f"%{keyword}%"  # 前后加通配符，允许关键词只匹配一部分
    with cursor() as cur:  # 读取符合条件的账号
        cur.execute(  # 一次取齐列表页需要的信息
            "SELECT id, email, username, status, violation_count, ban_until, ban_reason, "  # 取账号基本资料和封禁情况
            "active_device_id, active_device_name, "  # 附上当前绑定设备的编号和名称
            "COALESCE(last_login_at, (SELECT MAX(s.created_at) FROM sessions s "  # 没有最近登录时间时，尝试从会话里找最近一次登录
            "WHERE s.account_id=accounts.id AND s.device_id='web' AND s.token_type='access')) "  # 只参考这个账号在网页端的访问令牌
            "AS last_login_at, created_at "  # 把结果统一叫最近登录时间，同时保留注册时间
            "FROM accounts WHERE email LIKE %s OR username LIKE %s "  # 邮箱或昵称命中任意一项即可
            "ORDER BY id DESC LIMIT %s",  # 新账号排在前面，限制返回数量
            (like, like, limit),  # 邮箱和昵称共用同一个搜索词
        )  # 账号列表查询结束
        return cur.fetchall()  # 一次返回所有匹配的列表行


def count_accounts() -> dict:  # 统计后台总览的账号数量
    with cursor() as cur:  # 直接在数据库中统计
        cur.execute(  # 一次查出三项数字
            "SELECT COUNT(*) AS total, "  # 统计注册账号总数
            "SUM(status='banned') AS banned, "  # 只累计被封禁的账号
            "SUM(status='active') AS active "  # 只累计正常账号
            "FROM accounts"  # 统计范围是整张账号表
        )  # 统计语句结束
        return cur.fetchone()  # 三项汇总都在同一行


# ---------------------------------------------------------------------------
# 封禁 & 多设备
# ---------------------------------------------------------------------------
def _ban_days_for(violation_count: int) -> int | None:  # 按累计违规次数算这次应封禁几天
    if violation_count < config.BAN_TRIGGER_COUNT:  # 检查是否达到开始封禁的门槛
        return None  # 未达门槛就不封禁
    index = min(violation_count - config.BAN_TRIGGER_COUNT, len(config.BAN_LADDER_DAYS) - 1)  # 从第一档开始递增，超过最高档仍用最后一档
    return config.BAN_LADDER_DAYS[index]  # 取出对应档位的天数


def ban_account(account_id: int, days: int, reason: str, note: str = "", operator: str = "system",  # 记录封禁期限、理由、补充说明和操作人
                ban_type: str = "multi_device", violation_no: int = 0) -> datetime:  # 默认按多设备违规处理，结果返回解封时间
    end_at = _now() + timedelta(days=days)  # 从当前时刻往后推指定天数
    with cursor(commit=True) as cur:  # 封禁、作废凭据和写历史记录一起提交
        cur.execute(  # 先更新账号本身
            "UPDATE accounts SET status='banned', ban_until=%s, ban_reason=%s, ban_note=%s WHERE id=%s",  # 改为封禁状态并写上期限与原因
            (end_at, reason, note, account_id),  # 按顺序传入解封时间、理由、备注和目标账号
        )  # 账号状态更新结束
        cur.execute("UPDATE email_codes SET used=1 WHERE purpose='login' AND used=0 "  # 让还没使用的登录验证码失效
                    "AND email=(SELECT email FROM accounts WHERE id=%s)", (account_id,))  # 只作废本账号邮箱收到的登录码
        # 封禁与撤销授权在同一事务提交，解封后旧令牌和未兑换票据也不能复用。
        cur.execute("UPDATE sessions SET revoked=1 WHERE account_id=%s AND revoked=0", (account_id,))  # 撤销这个账号尚未失效的会话
        cur.execute("UPDATE login_tickets SET used_at=NOW() WHERE account_id=%s AND used_at IS NULL",  # 把还没兑换的登录票据也标为已用
                    (account_id,))  # 只处理被封禁账号的票据
        cur.execute(  # 单独保留一条封禁历史
            "INSERT INTO ban_records (account_id, violation_no, ban_type, reason, note, start_at, end_at, operator) "  # 记录账号、违规次数、类型、原因、期限和处理人
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",  # 八项资料分别用参数传入
            (account_id, violation_no, ban_type, reason, note, _now(), end_at, operator),  # 封禁起点取当前时间，截止时间沿用刚才的计算结果
        )  # 封禁记录写入结束
    return end_at  # 把解封时间交给调用方


def unban_account(account_id: int, operator: str = "admin", note: str = "") -> None:  # 管理员手动解除封禁，可以附上备注
    with cursor(commit=True) as cur:  # 解封、记录历史和撤销旧会话一起提交
        cur.execute(  # 先恢复账号的使用状态
            "UPDATE accounts SET status='active', ban_until=NULL, ban_reason=NULL, ban_note=NULL WHERE id=%s",  # 清空封禁信息，保留累计违规次数
            (account_id,),  # 指定要解封的账号
        )  # 账号状态更新结束
        cur.execute(  # 再写入一条解封历史
            "INSERT INTO ban_records (account_id, violation_no, ban_type, reason, note, start_at, end_at, operator) "  # 解封和封禁共用同一张历史表
            "VALUES (%s, 0, 'manual', '管理员解封', %s, %s, %s, %s)",  # 手动解封本身不计违规
            (account_id, note, _now(), _now(), operator),  # 开始和结束都取当前时间，同时保留备注和操作人
        )  # 解封记录写入结束
        cur.execute("UPDATE sessions SET revoked=1 WHERE account_id=%s", (account_id,))  # 让旧会话保持失效，解封后需要重新登录


def unbind_device(account_id: int, operator: str = "admin") -> None:  # 解除账号和原设备的绑定
    with cursor(commit=True) as cur:  # 解绑、撤销登录和审计放在同一笔事务里
        cur.execute(  # 先清空账号上的绑定信息
            "UPDATE accounts SET active_device_id=NULL, active_device_name=NULL WHERE id=%s",  # 同时清除设备编号和名称
            (account_id,),  # 只解绑当前账号
        )  # 账号解绑语句结束
        cur.execute(  # 再更新设备历史
            "UPDATE devices SET revoked=1 WHERE account_id=%s AND revoked=0", (account_id,)  # 把这个账号尚未撤销的设备都标为失效
        )  # 设备记录更新结束
        cur.execute("UPDATE sessions SET revoked=1 WHERE account_id=%s", (account_id,))  # 使账号现有的所有会话失效
        _audit(cur, account_id, "admin_unbind_device", f"by {operator}")  # 记录执行解绑的管理员


def record_violation(account_id: int) -> tuple[int, int | None, datetime | None]:  # 记录本次多设备违规，达到门槛就自动封禁
    """记录一次多设备登录违规。返回 (累计次数, 封禁天数或 None, 封禁结束时间或 None)。"""  # 调用方可据此提示累计次数和封禁期限
    with cursor(commit=True) as cur:  # 先单独保存这次违规计数
        cur.execute(  # 让数据库直接增加计数
            "UPDATE accounts SET violation_count = violation_count + 1 WHERE id = %s", (account_id,)  # 给当前账号的累计次数加一
        )  # 计数更新结束
        cur.execute("SELECT violation_count FROM accounts WHERE id = %s", (account_id,))  # 读回更新后的总次数
        count = int(cur.fetchone()["violation_count"])  # 取出数值供后面判断
    days = _ban_days_for(count)  # 按累计次数找对应的封禁档位
    if days is None:  # 还不需要封禁时提前返回
        return count, None, None  # 只返回次数，期限和截止时间都留空
    reason = f"单账号多设备登录，累计违规 {count} 次"  # 用实际累计次数说明封禁理由
    note = (  # 准备给用户看的详细说明
        f"检测到账号在非绑定设备上重复登录。第 {count} 次累计违规，"  # 说明检测到非绑定设备重复登录和累计次数
        f"封禁 {days} 天。如有疑问请联系客服 {config.CONTACT_EMAIL}。"  # 补上本次封禁天数和联系邮箱
    )  # 封禁说明拼接完成
    end_at = ban_account(  # 按上面算出的期限执行封禁
        account_id, days, reason, note, ban_type="multi_device", violation_no=count  # 记为多设备违规，并附上这次的累计次数
    )  # 拿到实际解封时间
    with cursor(commit=True) as cur:  # 另存一次自动封禁事件
        _audit(cur, account_id, "auto_ban", f"violation={count} days={days}")  # 写下触发时的次数和封禁天数
    return count, days, end_at  # 把次数、天数和截止时间一起返回


def expire_ban_if_needed(account: dict) -> dict:  # 检查封禁是否到期，并返回最新账号资料
    """封禁到期自动恢复（保留违规累计次数）。"""  # 到期恢复使用权，原有的违规次数继续保留
    if account["status"] == "banned" and account["ban_until"] and account["ban_until"] <= _now():  # 只处理仍处于封禁且已到截止时间的账号
        with cursor(commit=True) as cur:  # 恢复账号和记录事件一起提交
            cur.execute(  # 只解除之前读到的那次封禁
                "UPDATE accounts SET status='active', ban_until=NULL, ban_reason=NULL, ban_note=NULL "  # 恢复正常状态并清空封禁信息
                "WHERE id=%s AND status='banned' AND ban_until=%s",  # 核对原来的状态和期限，避免误解刚续上的封禁
                (account["id"], account["ban_until"]),  # 传入账号编号和之前读到的截止时间
            )  # 解封更新结束
            if cur.rowcount:  # 确实改到了记录才写事件
                _audit(cur, account["id"], "ban_expired", f"was until {account['ban_until']}")  # 在日志里保留原定解封时间
        account = get_account(account["id"])  # 重新查询，拿到当前实际状态
    return account  # 把账号资料交还调用方


def ban_payload(account: dict) -> dict | None:  # 整理账号被封禁时要展示的说明
    if account["status"] != "banned":  # 没有封禁就无需拼提示
        return None  # 让调用方跳过封禁提示
    until = account["ban_until"]  # 取出解封时间
    seconds = max(0, int((until - _now()).total_seconds())) if until else 0  # 计算还差多少整秒，缺少期限或已经到期都按零算
    return {  # 把封禁信息整理成一组字段
        "reason": account["ban_reason"] or "违反平台使用规则",  # 没有具体理由时用通用提示
        "note": account["ban_note"] or "",  # 补充说明没填就用空串
        "until": until.strftime("%Y-%m-%d %H:%M:%S") if until else None,  # 截止时间精确到秒，没有则留空
        "remaining_seconds": seconds,  # 供客户端显示倒计时
        "contact": config.CONTACT_EMAIL,  # 附上客服联系邮箱
        "message": (  # 拼出可以直接展示给用户的文字
            f"账号已被封禁至 {until.strftime('%Y-%m-%d %H:%M:%S') if until else '未知'}。"  # 先说明何时解封，时间缺失时标成未知
            f"原因：{account['ban_reason'] or '违反平台使用规则'}。"  # 写明封禁理由
            f"如果有疑问，请联系客服邮箱 {config.CONTACT_EMAIL} 并讲诉情况，官方会在两天之内给予回复。"  # 告诉用户如何联系和预计回复时间
        ),  # 提示文字结束
    }  # 封禁信息整理完毕


# ---------------------------------------------------------------------------
# 登录票据 / 会话
# ---------------------------------------------------------------------------
def create_ticket(account_id: int, device_id: str, challenge: str, client_ip: str) -> str | None:  # 在客户端仍然等待时签发一次性登录票据
    ticket = secrets.token_urlsafe(32)  # 生成适合通过网址传递的随机票据
    expires = _now() + timedelta(seconds=config.LOGIN_TICKET_TTL)  # 按设置的有效秒数计算过期时间
    with cursor(commit=True) as cur:  # 签发票据和结束等待必须一起成功
        # 与签发票据一起提交，防止相同登录请求被重复提交。
        cur.execute("UPDATE desktop_logins SET finished=1 WHERE attempt=%s AND finished=0 "  # 只把还在等待的这次请求改为已结束
                    "AND seen_at >= NOW(3) - INTERVAL 15 SECOND",  # 客户端必须在最近 15 秒内轮询过
                    (_desktop_attempt(device_id, challenge, client_ip),))  # 按设备、验证参数和来源地址定位这次请求
        if not cur.rowcount:  # 没更新到记录说明等待条件不再满足
            return None  # 不再为这次请求签发票据
        cur.execute(  # 把新票据保存到数据库
            "INSERT INTO login_tickets (ticket, account_id, device_id, challenge, client_ip, expires_at) "  # 记下票据属于哪个账号、设备和登录请求
            "VALUES (%s,%s,%s,%s,%s,%s)",  # 六个字段分别使用参数传入
            (ticket, account_id, device_id, challenge, client_ip, expires),  # 同时保存请求来源和刚算出的有效期
        )  # 票据写入结束
    return ticket  # 把新票据返回给调用方


def find_ticket(device_id: str, challenge: str, client_ip: str) -> str | None:  # 为轮询中的客户端查找可兑换的票据
    with cursor() as cur:  # 只查询，不在这里核销
        cur.execute(  # 查找与本次登录相符的记录
            "SELECT ticket FROM login_tickets WHERE device_id=%s AND challenge=%s "  # 先匹配设备和验证参数
            "AND client_ip=%s AND used_at IS NULL AND expires_at > NOW() ORDER BY expires_at DESC LIMIT 1",  # 地址也要一致，只取未使用且最晚到期的有效票据
            (device_id, challenge, client_ip),  # 三个条件都取自当前客户端请求
        )  # 票据查询结束
        row = cur.fetchone()  # 查询最多返回一行
        return row["ticket"] if row else None  # 找到就给出票据，没找到就返回空值


def redeem_ticket(ticket: str, device_id: str, challenge: str) -> dict | None:  # 核对客户端提交的票据并记下使用时间
    with cursor(commit=True) as cur:  # 校验和使用标记在同一笔事务里处理
        cur.execute("SELECT * FROM login_tickets WHERE ticket = %s", (ticket,))  # 按票据内容查找原记录
        row = cur.fetchone()  # 读出这张票据
        if not row or row["used_at"] or row["expires_at"] < _now():  # 拒绝不存在、用过或已过期的票据
            return None  # 这张票据无法兑换
        if row["device_id"] != device_id or row["challenge"] != challenge:  # 设备和本次验证参数都必须与签发时一致
            return None  # 不匹配时终止兑换
        cur.execute("UPDATE login_tickets SET used_at=%s WHERE ticket=%s", (_now(), ticket))  # 记下兑换时间，后续再查就知道已经用过
        return row  # 把兑换前的票据资料交给调用方


def create_session(jti: str, account_id: int, device_id: str, token_type: str, ttl: int,  # 记录令牌编号、所属账号、设备、种类和有效秒数
                   *, login_ip: str | None = None) -> None:  # 登录地址可省略，需要时按参数名传入
    with cursor(commit=True) as cur:  # 登录信息与会话记录一起保存
        # 网页登录包含无卡密的客户端授权。刷新令牌不会刷新登录时间。
        if login_ip is not None:  # 传入登录地址时才更新最近登录信息
            cur.execute("UPDATE accounts SET last_login_at=NOW(), last_login_ip=%s WHERE id=%s",  # 同时记录数据库当前时间和这次登录的地址
                        (login_ip, account_id))  # 地址写入对应的账号
        cur.execute(  # 为本次令牌新建会话
            "INSERT INTO sessions (jti, account_id, device_id, token_type, expires_at) "  # 记录以后核验会话需要的五项资料
            "VALUES (%s,%s,%s,%s,%s)",  # 每项值单独传入
            (jti, account_id, device_id, token_type, _now() + timedelta(seconds=ttl)),  # 用有效秒数算出会话到期时间
        )  # 会话写入结束


def session_valid(jti: str, account_id: int, device_id: str) -> bool:  # 判断令牌对应的会话还能否使用
    with cursor() as cur:  # 只查看会话状态
        cur.execute(  # 一次取出撤销标记和截止时间
            "SELECT revoked, expires_at FROM sessions WHERE jti=%s AND account_id=%s AND device_id=%s",  # 令牌编号、账号和设备都要匹配
            (jti, account_id, device_id),  # 用本次请求的三个标识查询
        )  # 会话查询结束
        row = cur.fetchone()  # 取回匹配记录
        return bool(row and not row["revoked"] and row["expires_at"] > _now())  # 查得到、没有撤销且未到期才有效


def revoke_session(jti: str) -> None:  # 仅撤销一个指定会话
    with cursor(commit=True) as cur:  # 保存这次撤销操作
        cur.execute("UPDATE sessions SET revoked=1 WHERE jti=%s", (jti,))  # 用令牌编号标记对应会话失效


def revoke_all_sessions(account_id: int) -> None:  # 一次撤销某个账号的所有会话
    with cursor(commit=True) as cur:  # 把撤销结果写入数据库
        cur.execute("UPDATE sessions SET revoked=1 WHERE account_id=%s", (account_id,))  # 按账号编号统一标为失效


# ---------------------------------------------------------------------------
# 设备
# ---------------------------------------------------------------------------
def upsert_device(account_id: int, device_id: str, device_name: str) -> None:  # 新设备新增记录，老设备刷新使用信息
    with cursor(commit=True) as cur:  # 保存这台设备的最新状态
        cur.execute(  # 尝试添加设备
            "INSERT INTO devices (account_id, device_id, device_name) VALUES (%s,%s,%s) "  # 首用时记下账号、设备编号和名称
            "ON DUPLICATE KEY UPDATE last_seen=NOW(), revoked=0, device_name=VALUES(device_name)",  # 设备已存在就更新最近使用时间和名称，并恢复有效状态
            (account_id, device_id, device_name),  # 传入当前账号和设备资料
        )  # 设备保存结束


def bind_device(account_id: int, device_id: str, device_name: str, ip: str) -> None:  # 绑定当前设备，同时更新登录记录
    with cursor(commit=True) as cur:  # 将账号、设备和审计信息一起保存
        cur.execute(  # 先把设备写入账号资料
            "UPDATE accounts SET active_device_id=%s, active_device_name=%s, last_login_at=NOW(), "  # 更新当前绑定的设备和最近登录时间
            "last_login_ip=%s WHERE id=%s",  # 记录这次登录地址，只改指定账号
            (device_id, device_name, ip, account_id),  # 依次提供设备、地址和账号信息
        )  # 账号资料更新结束
        cur.execute(  # 同步维护设备列表
            "INSERT INTO devices (account_id, device_id, device_name) VALUES (%s,%s,%s) "  # 首次绑定就将这台设备加入列表
            "ON DUPLICATE KEY UPDATE last_seen=NOW(), revoked=0, device_name=VALUES(device_name)",  # 再次绑定时刷新名称和最近使用时间，清掉撤销标记
            (account_id, device_id, device_name),  # 传入要绑定的设备资料
        )  # 设备列表已更新
        _audit(cur, account_id, "device_login", f"device={device_id} name={device_name}")  # 在账号事件里记录此次登录的设备


def list_devices(account_id: int) -> list[dict]:  # 列出账号使用过的设备
    with cursor() as cur:  # 查询这个账号的设备历史
        cur.execute(  # 取出账号页展示所需的设备资料
            "SELECT device_id, device_name, first_seen, last_seen, revoked "  # 读取编号、名称、首次和最近使用时间及撤销状态
            "FROM devices WHERE account_id=%s ORDER BY last_seen DESC",  # 最近用过的设备排在前面
            (account_id,),  # 只取当前账号的设备
        )  # 设备查询结束
        return cur.fetchall()  # 返回整个设备列表


# ---------------------------------------------------------------------------
# 卡密 & 授权
# ---------------------------------------------------------------------------
def normalize_card(code: str) -> str:  # 把用户输入的卡密统一成便于比对的形式
    return "".join(ch for ch in code.upper() if ch.isalnum())  # 转为大写，只留下字母和数字，忽略分隔符等字符


def hash_card(code: str) -> str:  # 算出可用于查找卡密的哈希值
    return hashlib.sha256(normalize_card(code).encode("utf-8")).hexdigest()  # 统一格式后按 UTF-8 编码，再把摘要转成十六进制文字


_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 排除容易混淆的 I、O、0 和 1


def generate_card_code() -> str:  # 生成一张带分组的随机卡密
    groups = ["".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(4)]  # 随机选出四组字符，每组四位
    return "AIA-" + "-".join(groups)  # 加上产品前缀，用短横线分组方便抄写


def create_cards(plan: str, days: int, count: int, created_by: str) -> list[str]:  # 按卡种和时长批量生成卡密
    codes = []  # 临时收集成功生成的完整卡密
    with cursor(commit=True) as cur:  # 整批数据一起提交
        for _ in range(count):  # 按要求的数量逐张生成
            for _try in range(5):  # 每张卡最多试五次
                code = generate_card_code()  # 先生成一个候选卡号
                if code in codes:  # 检查它是否和本批已生成的卡重复
                    continue  # 本批重复就重新生成
                try:  # 还要防止与库里已有的卡冲突
                    cur.execute(  # 将卡密信息保存到数据库
                        "INSERT INTO license_cards (code_hash, code_tail, plan, duration_days, created_by) "  # 记录摘要、尾号、卡种、天数和创建人
                        "VALUES (%s,%s,%s,%s,%s)",  # 五项资料分别传入
                        (hash_card(code), normalize_card(code)[-4:], plan, days, created_by),  # 完整卡密只在内存中保留，数据库存哈希和末四位
                    )  # 卡密写入结束
                    codes.append(code)  # 写入后再把原始卡密放进结果
                    break  # 这张已生成，继续下一张
                except mysql.connector.IntegrityError:  # 数据库发现唯一性等约束冲突时
                    continue  # 换一个候选卡号再试
    return codes  # 只返回实际生成成功的卡密


def redeem_card(code: str, account_id: int) -> dict:  # 将一张卡兑换到指定账号
    """返回 {ok, message, license?}。卡密只能使用一次。"""  # 结果会说明兑换是否成功以及失败原因
    code_hash = hash_card(code)  # 用整理过的卡密计算查表用的摘要
    now = _now()  # 本次兑换统一使用同一个时间
    with cursor(commit=True) as cur:  # 更新授权和核销卡密必须一起成功
        cur.execute("SELECT id FROM accounts WHERE id=%s FOR UPDATE", (account_id,))  # 先锁住账号，避免同一账号的兑换相互覆盖
        if not cur.fetchone():  # 检查账号有没有被删除
            return {"ok": False, "message": "账号不存在"}  # 账号不存在就停止兑换
        cur.execute("SELECT * FROM license_cards WHERE code_hash=%s FOR UPDATE", (code_hash,))  # 再锁住这张卡，避免同时被两人兑换
        card = cur.fetchone()  # 读取卡密和使用状态
        if not card:  # 检查是否查到对应的卡
            return {"ok": False, "message": "卡密不存在，请核对后重试"}  # 提示用户核对输入
        if card["ban_reason"]:  # 优先检查是否封禁
            return {"ok": False, "message": "卡密已被封禁，原因：" + card["ban_reason"]}  # 将封禁理由一起告诉用户
        if card["status"] == "used":  # 识别已兑换的卡
            return {"ok": False, "message": "该卡密已被使用"}  # 用过的卡不能再给账号续期
        if card["status"] == "disabled":  # 再检查卡密是否已被停用
            return {"ok": False, "message": "该卡密已被停用，请联系客服"}  # 提示用户联系客户服务人员
        cur.execute("SELECT * FROM licenses WHERE account_id=%s FOR UPDATE", (account_id,))  # 锁定该账号当前的授权记录
        lic = cur.fetchone()  # 读取旧授权，首次兑换时可能为空
        base = now  # 默认从本次兑换时刻起算
        if lic and lic["status"] == "active" and lic["expires_at"] > now:  # 旧授权仍然有效且有剩余时间，才考虑顺延
            # 新卡不能继承被封禁卡的剩余时间。
            cur.execute("SELECT ban_reason FROM license_cards WHERE id=%s FOR UPDATE", (lic["card_id"],))  # 锁住原卡并检查它是否被封禁
            previous = cur.fetchone()  # 取出旧卡的封禁理由
            if previous and not previous["ban_reason"]:  # 只有原卡存在且未封禁才能保留剩余时间
                base = lic["expires_at"]  # 从旧授权的截止时间接着往后算
        expires_at = base + timedelta(days=card["duration_days"])  # 把新卡的天数加到选好的起点
        if lic:  # 已有授权时复用原记录
            cur.execute(  # 更新原有授权的套餐和期限
                "UPDATE licenses SET plan=%s, expires_at=%s, status='active', card_id=%s WHERE account_id=%s",  # 改用本次卡密，并把授权恢复为有效状态
                (card["plan"], expires_at, card["id"], account_id),  # 传入新卡类型、截止时间、卡号和账号
            )  # 续期更新结束
        else:  # 首次兑换时另建授权
            cur.execute(  # 创建账号的第一条授权
                "INSERT INTO licenses (account_id, card_id, plan, started_at, expires_at) "  # 保存账号、卡密、卡种和起止时间
                "VALUES (%s,%s,%s,%s,%s)",  # 给这五项资料分别留出位置
                (account_id, card["id"], card["plan"], now, expires_at),  # 首次授权从本次兑换时间开始
            )  # 新授权已写入
        cur.execute(  # 把本次兑换的卡标记为已用
            "UPDATE license_cards SET status='used', used_by=%s, used_at=%s WHERE id=%s",  # 同时记录谁在什么时候使用了它
            (account_id, now, card["id"]),  # 只核销当前这张卡
        )  # 核销语句结束
        # 绑定卡密后，下一次登录以当前设备为准重新绑定
        cur.execute(  # 清除账号原来的设备绑定
            "UPDATE accounts SET active_device_id=NULL, active_device_name=NULL WHERE id=%s",  # 同时清掉设备编号和名称
            (account_id,),  # 只改这个兑换账号
        )  # 解绑语句结束
        _audit(cur, account_id, "card_redeem", f"card_id={card['id']} plan={card['plan']}")  # 日志只写卡号和卡种，避免记录完整卡密
    return {  # 提交完成后整理返回值
        "ok": True,  # 标记兑换成功
        "message": f"卡密兑换成功，有效期至 {expires_at.strftime('%Y-%m-%d %H:%M')}",  # 提示里把有效期显示到分钟
        "expires_at": expires_at.strftime("%Y-%m-%d %H:%M:%S"),  # 单独提供精确到秒的截止时间
    }  # 兑换结果结束


def get_license(account_id: int) -> dict | None:  # 获取当前授权，并根据时间和来源卡修正状态
    with cursor(commit=True) as cur:  # 读取时可能需要把到期状态写回数据库
        cur.execute("SELECT l.*, c.ban_reason, c.code_tail, c.id AS source_card FROM licenses l "  # 授权查询同时带出当前绑定卡的尾号
                    "LEFT JOIN license_cards c ON c.id=l.card_id AND c.used_by=l.account_id "  # 卡号和兑换账号都一致才算找到来源卡
                    "AND c.status='used' WHERE l.account_id=%s", (account_id,))  # 来源卡必须已兑换，只查询指定账号
        lic = cur.fetchone()  # 每个账号最多有一份授权
        if not lic:  # 还没有授权记录时
            return None  # 让调用方按未绑定处理
        if lic["status"] == "active" and lic["expires_at"] <= _now():  # 有效授权到达截止时间后需要标记过期
            cur.execute("UPDATE licenses SET status='expired' WHERE id=%s AND expires_at<=%s "  # 再次核对编号和截止时间，避免把刚续期的授权改为过期
                        "AND status='active'", (lic["id"], _now()))  # 只更新数据库里仍标为有效的那条记录
            lic["status"] = "expired"  # 同步修正刚读到的结果
        if lic["ban_reason"]:  # 来源卡有封禁原因时优先提示封禁
            lic["status"] = "banned"  # 只在本次返回值中标为封禁
        elif not lic["source_card"]:  # 找不到对应的已兑换卡时
            lic["status"] = "revoked"  # 在返回结果里标为已撤销
        return lic  # 交给调用方判断可用线路


def license_payload(account_id: int) -> dict:  # 整理给客户端看的授权状态和提示
    lic = get_license(account_id)  # 先取得按当前时间核对过的授权
    if not lic:  # 处理没有绑定卡密的账号
        return {"status": "none", "card_providers": [], "plan": None, "code_tail": None,  # 未绑定授权时保留统一的返回结构
                "expires_at": None, "days_left": None,  # 没有到期时间，剩余天数也按零处理
                "expiring_soon": False, "message": "未绑定卡密，当前使用自带 API Key 线路"}  # 提示可使用个人密钥，无需临期提醒
    seconds_left = int((lic["expires_at"] - _now()).total_seconds())  # 把剩余有效期换成整秒
    days_left = max(0, (seconds_left + 86399) // 86400)  # 剩余不足一天也算一天，过期后按零天算
    status = lic["status"]  # 取出已核对的状态
    return {  # 把授权详情整理成客户端需要的字段
        "status": status,  # 告诉客户端当前授权状态
        "ban_reason": lic.get("ban_reason") or "",  # 有封禁理由就附上，没有则留空
        # 只下发可用厂商标识，不返回密钥或其片段。
        "card_providers": [p for p in config.PROVIDER_KEYS if config.provider_key(p)]  # 列出服务端已配置密钥的厂商编号
                          if status == "active" else [],  # 只有授权有效时才给出厂商列表
        "plan": lic["plan"],  # 返回当前卡种
        "code_tail": lic.get("code_tail") if lic.get("source_card") else None,  # 只把卡密尾号交给客户端核对
        "expires_at": lic["expires_at"].strftime("%Y-%m-%d %H:%M:%S"),  # 把到期时间格式化到秒
        "days_left": days_left,  # 提供刚算出的剩余天数
        "expiring_soon": status == "active" and 0 < seconds_left <= 86400,  # 有效期不足或等于一天且尚未过期时提醒
        "message": (  # 按状态选择用户看到的文字
            "卡密已被封禁，原因：" + lic["ban_reason"] if status == "banned"  # 封禁时写明原因
            else "卡密已过期，可使用个人 API Key 或续费" if status == "expired"  # 过期时提示续费或使用个人密钥
            else f"卡密有效期剩余 {days_left} 天" if status == "active"  # 有效时列出剩余天数
            else "卡密已停用"  # 其余情况提示已停用
        ),  # 状态提示选择结束
    }  # 授权详情整理完毕


def _card_revision(card: dict) -> str:  # 给当前卡密状态做一个标记
    """标记管理员看到的卡密状态，避免在兑换、续卡或加时后沿用旧确认。"""  # 管理员开着旧页面时能识别出卡密已经变动
    return (f"{card['status']}:{card['duration_days']}:{card['used_by'] or 0}:"  # 把卡密状态和已累计天数算进标记
            f"{card['current_license'] or 0}:{int(bool(card['ban_reason']))}")  # 当前授权发生变化也要让旧表单失效


def list_cards(keyword: str = "", limit: int = 200) -> list[dict]:  # 后台查看卡密，可以按尾号筛选
    with cursor() as cur:  # 只读取卡密和关联资料
        sql = ("SELECT c.*, a.email AS used_by_email, l.id AS current_license, "  # 查卡密时同时带上使用者邮箱
               "l.expires_at, l.status AS license_status FROM license_cards c "  # 取出当前授权的到期时间和状态
               "LEFT JOIN licenses l ON l.card_id=c.id AND l.account_id=c.used_by "  # 没兑换过的卡也保留在列表里
               "LEFT JOIN accounts a ON a.id=c.used_by ")  # 通过使用者编号找到对应账号
        params = []  # 没有搜索条件时不需要额外参数
        if keyword:  # 填写了尾号才筛选
            sql += "WHERE c.code_tail=%s "  # 尾号作为查询参数传入
            params.append(keyword.upper()[-4:])  # 统一转成大写再比对
        cur.execute(sql + "ORDER BY c.id DESC LIMIT %s", (*params, limit))  # 最新添加的卡先显示
        cards = cur.fetchall()  # 取回符合条件的卡密记录
        for card in cards:  # 每条记录都要随表单带回自己的状态
            card["delete_revision"] = _card_revision(card)  # 后续加时和删除都用这个标记核对
        return cards  # 把处理过的记录交给后台列表


def list_licenses(limit: int = 200) -> list[dict]:  # 列出后台授权记录，默认最多两百条
    with cursor() as cur:  # 读取授权和账号信息
        cur.execute(  # 把账号、授权和卡密信息放在一起查询
            "SELECT l.*, a.email, c.ban_reason, c.code_tail FROM licenses l JOIN accounts a ON a.id=l.account_id "  # 把授权、邮箱和卡密信息放在一行里
            "LEFT JOIN license_cards c ON c.id=l.card_id AND c.used_by=l.account_id "  # 按授权当前关联的卡查找尾号
            "ORDER BY l.expires_at DESC LIMIT %s",  # 截止日期越晚越靠前
            (limit,),  # 传入列表的条数上限
        )  # 授权列表查询结束
        return cur.fetchall()  # 返回查到的所有授权


CARD_EXTENSIONS = (1, 30, 365)  # 后台只接受这三档加时天数


def _lock_card(cur, card_id: int) -> dict | None:  # 修改卡密前先锁定涉及的记录
    """按兑换和注销时的顺序锁账号、卡密，再核对当前授权。"""  # 和兑换、注销共用同一加锁顺序，减少相互等待
    cur.execute("SELECT used_by FROM license_cards WHERE id=%s", (card_id,))  # 先查这张卡由哪个账号使用
    initial = cur.fetchone()  # 读取当前绑定关系
    if not initial:  # 卡密可能已被另一位管理员删除
        return None  # 找不到就停止后面的操作
    owner = initial["used_by"]  # 记住第一次查询时的使用者
    if owner is not None:  # 未兑换的卡不用锁定账号
        cur.execute("SELECT id FROM accounts WHERE id=%s FOR UPDATE", (owner,))  # 先锁住正在使用这张卡的账号
        if not cur.fetchone():  # 账号可能已经注销
            return None  # 没有对应账号就不能继续
    cur.execute("SELECT status, duration_days, used_by, ban_reason, code_tail "  # 锁定卡密前重新读取状态和时长
                "FROM license_cards WHERE id=%s FOR UPDATE", (card_id,))  # 只锁住指定编号的卡
    card = cur.fetchone()  # 后面都使用加锁后得到的最新记录
    if not card or card["used_by"] != owner:  # 等待锁时卡可能已被删除或换了使用者
        return None  # 放弃这次操作，让管理员刷新后再试
    card["current_license"] = None  # 先按没有当前授权处理
    if owner is not None:  # 有使用者才继续核对授权
        cur.execute("SELECT id AS current_license, status AS license_status, expires_at "  # 读取当前授权的编号、状态和到期时间
                    "FROM licenses WHERE account_id=%s AND card_id=%s FOR UPDATE", (owner, card_id))  # 只取仍然由这张卡提供的授权
        card.update(cur.fetchone() or {})  # 历史卡找不到对应授权时保留原值
    return card  # 把核对后的卡密交给当前事务


def delete_card(card_id: int, tail: str, revision: str, operator: str, ip: str) -> tuple[bool, str]:  # 管理员删除指定卡密
    """仅清除选中的卡及仍由它提供的授权。审计失败时一起回滚。"""  # 授权处理、删卡和写日志必须一起成功
    with cursor(commit=True) as cur:  # 同一个事务里完成所有操作
        card = _lock_card(cur, card_id)  # 先锁定当前卡和关联账号
        if not card or revision != _card_revision(card):  # 对照管理员打开页面时看到的状态
            return False, "卡密已不存在或状态已变化，本次未删除，请重新核对"  # 卡密已变化就让管理员重新核对
        if not tail or tail != card["code_tail"]:  # 删除前要求手动输入正确尾号
            return False, "卡密尾号不匹配，本次未删除"  # 防止删错同一账号下的另一张卡
        detail = "删除卡密，未影响其他授权"  # 默认记录这次没动到其他授权
        if card["current_license"]:  # 这张卡仍在提供当前授权时才处理授权
            cur.execute("DELETE FROM licenses WHERE id=%s AND account_id=%s AND card_id=%s",  # 按授权编号和绑定关系删除
                        (card["current_license"], card["used_by"], card_id))  # 带入刚核对过的授权及卡密编号
            detail = "删除卡密并终止当前授权"  # 在日志里标明这次还终止了授权
        cur.execute("DELETE FROM license_cards WHERE id=%s", (card_id,))  # 删除核对过的那条卡密记录
        cur.execute("INSERT INTO admin_logs (admin_name, action, target, detail, ip) VALUES (%s,%s,%s,%s,%s)",  # 把操作写入管理员日志
                    (operator, "delete_card", str(card_id), detail, ip))  # 留下操作者、目标编号和实际影响
        return True, f"卡密 #{card_id}（尾号 {tail}）已删除" + ("，当前授权已终止" if card["current_license"] else "")  # 返回本次删除结果


def extend_card(card_id: int, days: int, revision: str, operator: str, ip: str) -> tuple[bool, str]:  # 给指定卡密增加可用天数
    """用卡状态和累计天数识别过期表单。加时、授权变更和操作日志一起提交。"""  # 通过状态标记防止旧表单重复加时
    if type(days) is not int or days not in CARD_EXTENSIONS:  # 只接受约定的整数档位
        raise ValueError("加时天数无效")  # 拒绝表单以外的天数
    with cursor(commit=True) as cur:  # 卡密、授权和日志一起提交
        card = _lock_card(cur, card_id)  # 锁住本次操作依赖的记录
        if not card or revision != f"{card['status']}:{card['duration_days']}":  # 核对页面上的时长是否仍然有效
            return False, "卡密状态或时长已变化，本次未加时，请核对后再操作"  # 已有人改过就先刷新页面
        if card["ban_reason"] or card["status"] == "disabled":  # 封禁或已停用的卡不能延长使用期
            return False, "卡密已封禁或停用，无法加时"  # 把无法加时的原因告诉管理员
        total = card["duration_days"] + days  # 原有累计时长加上这次的天数
        if card["status"] == "unused" and card["used_by"] is None:  # 还没兑换就只增加将来能用的天数
            result = f"兑换后可用 {total} 天"  # 说明兑换之后的总时长
        elif card["status"] == "used" and card["used_by"] is not None:  # 已经兑换的卡还要更新对应授权
            if not card["current_license"] or card["license_status"] not in ("active", "expired"):  # 先确认是当前且允许续期的授权
                return False, "该卡不是当前有效或已过期的授权卡，无法加时"  # 历史卡不能替代用户后来兑换的新卡
            now = _now().replace(microsecond=0)  # 去掉微秒，跟数据库时间精度对齐
            expires = max(card["expires_at"], now) + timedelta(days=days)  # 过期从现在算，没过期从到期日顺延
            cur.execute("UPDATE licenses SET expires_at=%s, status='active' WHERE id=%s",  # 更新到期时间和授权状态
                        (expires, card["current_license"]))  # 限定为刚才锁住的那条授权
            result = f"新到期时间 {expires:%Y-%m-%d %H:%M:%S}"  # 把新的截止时间显示给管理员
        else:  # 其余状态不支持加时
            return False, "该卡没有可加时的授权"  # 不修改数据库就返回原因
        cur.execute("UPDATE license_cards SET duration_days=%s WHERE id=%s", (total, card_id))  # 写回累计天数，原套餐类型不变
        cur.execute("INSERT INTO admin_logs (admin_name, action, target, detail, ip) VALUES (%s,%s,%s,%s,%s)",  # 记录这次加时操作
                    (operator, "extend_card", str(card_id), f"增加 {days} 天，{result}", ip))  # 写清操作者、卡密编号和变动天数
        return True, f"卡密 #{card_id}（尾号 {card['code_tail']}）已增加 {days} 天，{result}"  # 返回本次加时后的具体结果


def set_card_ban(card_id: int, reason: str | None, operator: str, ip: str) -> bool:  # 有理由就封禁卡密，传入空值则解除封禁
    """封禁与兑换状态正交，解封不能让已使用的卡重新兑换。"""  # 封禁状态改变时保留原来的使用记录
    if reason is not None and (not reason.strip() or len(reason) > 160):  # 封禁理由不能只有空白，长度最多 160 个字符
        raise ValueError("请填写 1 至 160 字的封禁原因")  # 把填写要求告诉调用方
    with cursor(commit=True) as cur:  # 修改状态和写管理员日志一起提交
        cur.execute("SELECT id FROM license_cards WHERE id=%s FOR UPDATE", (card_id,))  # 先按编号锁定卡密，避免与兑换同时修改
        if not cur.fetchone():  # 确认这张卡仍然存在
            return False  # 找不到卡时不做修改
        cur.execute("UPDATE license_cards SET ban_reason=%s WHERE id=%s", (reason, card_id))  # 只改封禁理由，解封时清空
        # 审计日志只保存卡号 ID，避免在多处留存用户可见的原因。
        cur.execute("INSERT INTO admin_logs (admin_name, action, target, ip) VALUES (%s,%s,%s,%s)",  # 留下本次操作的审计记录
                    (operator, "ban_card" if reason else "unban_card", str(card_id), ip))  # 按是否有理由记录封禁或解封，并附上卡号和来源地址
        return True  # 告诉调用方已经处理成功


def set_card_status(card_id: int, status: str) -> None:  # 切换卡密的启用和停用状态
    with cursor(commit=True) as cur:  # 提交状态变化
        cur.execute("UPDATE license_cards SET status=%s WHERE id=%s AND status!='used' "  # 用过的卡不允许切换状态
                    "AND used_by IS NULL AND ban_reason IS NULL", (status, card_id))  # 还必须没有兑换人且未被封禁


def count_cards() -> dict:  # 统计卡密总量和使用情况
    with cursor() as cur:  # 只查询汇总数字
        cur.execute(  # 一次计算三项数量
            "SELECT COUNT(*) AS total, SUM(status='unused' AND ban_reason IS NULL) AS unused, "  # 统计全部卡密和仍可兑换的未封禁卡密
            "SUM(status='used') AS used FROM license_cards"  # 再统计已经兑换的卡密
        )  # 汇总查询结束
        return cur.fetchone()  # 三项统计放在同一行返回


# ---------------------------------------------------------------------------
# 封禁记录 / 日志 / 版本
# ---------------------------------------------------------------------------
def list_ban_records(limit: int = 200) -> list[dict]:  # 按时间顺序从新到旧列出封禁历史
    with cursor() as cur:  # 只读取历史记录
        cur.execute(  # 同时查询封禁记录和相关账号
            "SELECT b.*, a.email FROM ban_records b JOIN accounts a ON a.id=b.account_id "  # 通过账号编号找到对应邮箱
            "ORDER BY b.id DESC LIMIT %s",  # 最新记录排在前面
            (limit,),  # 传入最多显示多少条
        )  # 封禁历史查询结束
        return cur.fetchall()  # 返回所有命中的记录


def add_model_log(account_id: int, route: str, model: str, status: str,  # 记下哪个账号通过哪条线路调用模型以及调用结果
                  prompt_tokens: int = 0, completion_tokens: int = 0, ip: str = "") -> None:  # 输入输出用量默认记零，来源地址可留空
    with cursor(commit=True) as cur:  # 在同一笔事务里检查账号并写入日志
        cur.execute(  # 先确认请求结束时账号还在
            "SELECT id FROM accounts WHERE id=%s FOR UPDATE", (account_id,)  # 按账号编号加锁，与删除操作错开
        )  # 账号查询结束
        # 上游请求可能在管理员删除账号后才返回。
        if not cur.fetchone():  # 已经找不到账号时
            return  # 跳过这条迟到的调用记录
        cur.execute(  # 记录本次调用
            "INSERT INTO model_logs (account_id, route, model, status, prompt_tokens, "  # 先列出账号、线路、模型、结果和输入用量
            "completion_tokens, client_ip) VALUES (%s,%s,%s,%s,%s,%s,%s)",  # 再加上输出用量和来源地址
            (account_id, route, model, status, prompt_tokens, completion_tokens, ip),  # 按字段顺序绑定这七项信息
        )  # 模型调用日志写入结束


def list_model_logs(limit: int = 200) -> list[dict]:  # 为后台列出最近的模型调用
    with cursor() as cur:  # 只读调用记录
        cur.execute(  # 把调用信息和账号邮箱一起查出
            "SELECT m.*, a.email FROM model_logs m LEFT JOIN accounts a ON a.id=m.account_id "  # 即使没有对应邮箱也保留调用日志
            "ORDER BY m.id DESC LIMIT %s",  # 新请求排在前面
            (limit,),  # 传入最多要取的记录数
        )  # 模型日志查询结束
        return cur.fetchall()  # 返回本次查出的全部调用记录


def list_admin_logs(limit: int = 300) -> list[dict]:  # 查看最近的管理员操作，默认取三百条
    with cursor() as cur:  # 只读操作历史
        cur.execute("SELECT * FROM admin_logs ORDER BY id DESC LIMIT %s", (limit,))  # 按日志编号倒序取指定条数
        return cur.fetchall()  # 返回管理员操作列表


def add_admin_log(admin_name: str, action: str, target: str, detail: str, ip: str,  # 记录管理员对哪个对象做了什么以及请求来源
                  *, account_id: int | None = None) -> None:  # 涉及账号时可按名称额外传入原账号编号
    with cursor(commit=True) as cur:  # 核对操作对象和写入日志一起完成
        if action in ACCOUNT_ACTIONS:  # 只有涉及账号的操作需要确认身份
            # 与删除串行，防止迟到的日志把旧账号信息写回同邮箱的新账号。
            cur.execute("SELECT id FROM accounts WHERE email=%s FOR UPDATE", (target,))  # 按邮箱锁定当前账号，防止核对期间被删除
            row = cur.fetchone()  # 取出现在使用这个邮箱的账号编号
            if not row or row["id"] != account_id:  # 账号已删或同一邮箱已经重新注册时
                target, detail, ip = REMOVED_TARGET, None, None  # 隐去邮箱、详情和地址，避免关联到新账号
        cur.execute(  # 写入处理过的日志
            "INSERT INTO admin_logs (admin_name, action, target, detail, ip) VALUES (%s,%s,%s,%s,%s)",  # 分别保存管理员、动作、目标、详情和来源地址
            (admin_name, action, target, detail, ip),  # 按字段顺序传入最终要保留的内容
        )  # 管理员日志写入结束


def _audit(cur, account_id, event, detail=""):  # 借用调用方的游标，让账号事件和原操作一起提交
    cur.execute(  # 从仍然存在的账号生成事件
        "INSERT INTO audit_events (account_id, event, detail) "  # 事件记录包括账号、类型和详情
        "SELECT id, %s, %s FROM accounts WHERE id=%s",  # 查不到账号就不会新增记录
        (event, detail, account_id),  # 先传事件和详情，再指定要查的账号
    )  # 账号事件写入结束


def get_active_version() -> dict | None:  # 读取后台当前启用的发行版本
    with cursor() as cur:  # 只读发布信息
        cur.execute("SELECT * FROM app_versions WHERE is_active=1 ORDER BY id DESC LIMIT 1")  # 有多个启用版本时取记录编号最大的一条
        return cur.fetchone()  # 没有启用的版本就返回空值


def list_versions() -> list[dict]:  # 获取所有后台发布记录
    with cursor() as cur:  # 读取版本历史
        cur.execute("SELECT * FROM app_versions ORDER BY id DESC")  # 按记录编号把最近发布的放在前面
        return cur.fetchall()  # 返回整份版本列表


def upsert_version(version: str, min_version: str, download_url: str,  # 发布新版本或更新同一版本号的资料
                   sha256: str, notes: str) -> None:  # 同时提供安装包校验值和更新说明
    with cursor(commit=True) as cur:  # 切换版本和保存资料一起提交
        cur.execute("UPDATE app_versions SET is_active=0")  # 先取消所有版本的当前标记
        cur.execute(  # 把本次发布的版本设为当前版本
            "INSERT INTO app_versions (version, min_version, download_url, sha256, notes, is_active) "  # 保存版本要求、下载信息和更新说明
            "VALUES (%s,%s,%s,%s,%s,1) "  # 新记录直接标为启用
            "ON DUPLICATE KEY UPDATE min_version=VALUES(min_version), "  # 版本号已存在就更新最低版本要求
            "download_url=VALUES(download_url), sha256=VALUES(sha256), notes=VALUES(notes), is_active=1",  # 一并更新安装包地址、校验值和说明，恢复启用标记
            (version, min_version, download_url, sha256, notes),  # 按顺序提供这次发布的具体信息
        )  # 版本发布语句结束


def recent_events(limit: int = 200) -> list[dict]:  # 获取最近的账号事件
    with cursor() as cur:  # 只读审计记录
        cur.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT %s", (limit,))  # 按编号倒序取指定条数
        return cur.fetchall()  # 把事件列表交给后台


# ---------------------------------------------------------------------------
# 登录失败风控（高频请求验证码）
# ---------------------------------------------------------------------------
def record_login_attempt(ip: str, email: str, success: bool) -> None:  # 无论成功或失败都记录一次登录尝试
    with cursor(commit=True) as cur:  # 保存这次登录结果
        cur.execute(  # 写入登录尝试表
            "INSERT INTO login_attempts (ip, email, success) VALUES (%s,%s,%s)",  # 记录来源地址、邮箱和结果
            (ip, email.lower(), 1 if success else 0),  # 统一用小写邮箱，成功记 1，失败记 0
        )  # 本次登录记录写入结束


def login_failures(ip: str, email: str = "", minutes: int = 10) -> int:  # 统计近期登录失败次数，默认看最近十分钟
    with cursor() as cur:  # 只查询失败次数
        if email:  # 传了邮箱就同时限制账号和地址
            cur.execute(  # 统计这对地址和邮箱的失败次数
                "SELECT COUNT(*) AS n FROM login_attempts WHERE ip=%s AND email=%s "  # 同一地址下只查指定邮箱
                "AND success=0 AND created_at > NOW() - INTERVAL %s MINUTE",  # 只算指定分钟数内的失败登录
                (ip, email.lower(), minutes),  # 将邮箱统一成小写并传入统计时长
            )  # 按账号和地址统计结束
        else:  # 没有邮箱时统计整个来源地址
            cur.execute(  # 汇总此地址下所有账号的失败尝试
                "SELECT COUNT(*) AS n FROM login_attempts WHERE ip=%s "  # 按来源地址筛选登录记录
                "AND success=0 AND created_at > NOW() - INTERVAL %s MINUTE",  # 只统计最近这段时间的失败记录
                (ip, minutes),  # 传入来源地址和分钟数
            )  # 按地址统计结束
        return int(cur.fetchone()["n"])  # 把数据库返回的计数转为整数


def clear_login_attempts(ip: str, email: str) -> None:  # 清掉指定地址上这个邮箱的登录尝试
    with cursor(commit=True) as cur:  # 保存清理结果
        cur.execute("DELETE FROM login_attempts WHERE ip=%s AND email=%s",  # 地址和邮箱都匹配才删除
                    (ip, email.lower()))  # 按记录时的小写邮箱进行匹配


# ---------------------------------------------------------------------------
# 管理员账号（后台可改用户名 / 密码）
# ---------------------------------------------------------------------------
def ensure_admin_sessions():  # 准备存放后台登录状态的表
    """新旧数据库共用同一建表入口，不落盘保存原始会话令牌。"""  # 管理员会话只保存摘要
    with cursor(commit=True) as cur:  # 确保这张表可供后续登录使用
        cur.execute("""
            CREATE TABLE IF NOT EXISTS admin_sessions (
                sid_hash BINARY(32) PRIMARY KEY,
                admin_id INT NOT NULL,
                expires_at DATETIME NOT NULL,
                KEY idx_expiry (expires_at),
                FOREIGN KEY (admin_id) REFERENCES admin_users(id) ON DELETE CASCADE
            ) ENGINE=InnoDB
        """)  # 执行管理员会话建表语句


def create_admin_session(sid_hash, admin_id, ttl, revoke_all=False):  # 为管理员创建会话，可选择让旧登录一起失效
    with cursor(commit=True) as cur:  # 清理旧会话和添加新会话一起提交
        cur.execute("DELETE FROM admin_sessions WHERE expires_at<=NOW()")  # 先清理所有已经过期的后台会话
        if revoke_all:  # 按需撤掉该管理员之前的登录
            cur.execute("DELETE FROM admin_sessions WHERE admin_id=%s", (admin_id,))  # 只清理这个管理员的会话
        cur.execute("INSERT INTO admin_sessions (sid_hash,admin_id,expires_at) "  # 保存新会话的摘要、管理员编号和有效期
                    "VALUES (%s,%s,DATE_ADD(NOW(), INTERVAL %s SECOND))", (sid_hash, admin_id, ttl))  # 从数据库当前时间起按秒计算过期时刻


def touch_admin_session(sid_hash, admin_id, ttl):  # 在管理员继续操作时延长有效会话
    # 先锁定有效记录再延长，不能让过期或已注销的会话重新生效。
    with cursor(commit=True) as cur:  # 检查有效性和续期放在同一笔事务里
        cur.execute("SELECT 1 FROM admin_sessions WHERE sid_hash=%s AND admin_id=%s "  # 同时核对会话摘要和所属管理员
                    "AND expires_at>NOW() FOR UPDATE", (sid_hash, admin_id))  # 只锁定尚未过期的会话
        if not cur.fetchone():  # 没有找到仍有效的会话时
            return False  # 通知调用方续期失败
        cur.execute("UPDATE admin_sessions SET expires_at=DATE_ADD(NOW(), INTERVAL %s SECOND) "  # 从当前时刻重新计算有效期
                    "WHERE sid_hash=%s", (ttl, sid_hash))  # 只更新找到的这条会话
        return True  # 表示续期成功


def revoke_admin_session(sid_hash):  # 管理员退出时撤掉当前会话
    with cursor(commit=True) as cur:  # 保存退出操作
        cur.execute("DELETE FROM admin_sessions WHERE sid_hash=%s", (sid_hash,))  # 按摘要删除指定会话


def ensure_admin(username: str, password_hash: str) -> None:  # 在还没有管理员时创建首个后台账号
    with cursor(commit=True) as cur:  # 检查数量后按需写入
        cur.execute("SELECT COUNT(*) AS n FROM admin_users")  # 统计现有管理员人数
        if int(cur.fetchone()["n"]) == 0:  # 仅在管理员表为空时执行
            cur.execute(  # 创建第一个管理员
                "INSERT INTO admin_users (username, password_hash) VALUES (%s,%s)",  # 只存用户名和密码哈希
                (username, password_hash),  # 传入初始化时准备好的登录资料
            )  # 管理员账号创建结束


def get_admin(username: str) -> dict | None:  # 按登录名查找管理员
    with cursor() as cur:  # 读取后台账号资料
        cur.execute("SELECT * FROM admin_users WHERE username=%s", (username,))  # 按用户名精确匹配
        return cur.fetchone()  # 返回管理员记录，找不到则返回空值


def get_admin_by_id(admin_id: int) -> dict | None:  # 用固定编号查找管理员
    with cursor() as cur:  # 读取对应账号资料
        cur.execute("SELECT * FROM admin_users WHERE id=%s", (admin_id,))  # 按管理员编号精确匹配
        return cur.fetchone()  # 返回匹配记录或空值


def update_admin(admin_id: int, username: str, password_hash: str) -> None:  # 更改管理员凭据并使原有会话失效
    with cursor(commit=True) as cur:  # 凭据修改和会话清理一起生效
        cur.execute(  # 更新指定管理员的资料
            "UPDATE admin_users SET username=%s, password_hash=%s WHERE id=%s",  # 同时写入用户名和密码哈希
            (username, password_hash, admin_id),  # 按编号确定要修改的管理员
        )  # 管理员资料更新结束
        cur.execute("DELETE FROM admin_sessions WHERE admin_id=%s", (admin_id,))  # 让该管理员在所有地方重新登录


def update_first_admin_password(password_hash: str) -> bool:  # 重置最早创建且仍存在的管理员密码
    with cursor(commit=True) as cur:  # 改密和清理旧登录一起提交
        cur.execute("SELECT id FROM admin_users ORDER BY id LIMIT 1")  # 按编号从小到大取第一位管理员
        row = cur.fetchone()  # 读出该管理员编号
        if not row:  # 管理员表为空时无法改密
            return False  # 告诉调用方需要先创建管理员
        cur.execute("UPDATE admin_users SET password_hash=%s WHERE id=%s",  # 用新哈希替换原密码哈希
                    (password_hash, row["id"]))  # 只更新刚选出的第一位管理员
        cur.execute("DELETE FROM admin_sessions WHERE admin_id=%s", (row["id"],))  # 撤销该管理员原来的全部登录
        return True  # 通知调用方已完成密码重置


# ---------------------------------------------------------------------------
# 邮箱验证码 / 待注册账号 / 密码失败锁定
# ---------------------------------------------------------------------------
def create_pending_registration(email: str, username: str, password_hash: str,  # 在用户验证邮箱前暂存注册资料
                                minutes: int = 20) -> None:  # 等待验证的时间默认是二十分钟
    with cursor(commit=True) as cur:  # 把最新一次提交的资料保存下来
        cur.execute(  # 新增或更新同一邮箱的待验证资料
            "INSERT INTO pending_registrations (email, username, password_hash, expires_at) "  # 记录邮箱、昵称、密码哈希和有效期
            "VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE username=VALUES(username), "  # 邮箱已存在时替换昵称
            "password_hash=VALUES(password_hash), expires_at=VALUES(expires_at), "  # 同时使用最新的密码哈希和有效期
            "created_at=NOW()",  # 重新记下此次提交的时间
            (email.lower(), username, password_hash, _now() + timedelta(minutes=minutes)),  # 邮箱转小写，用申请时间加等待分钟数计算期限
        )  # 待验证资料写入结束


def get_pending_registration(email: str) -> dict | None:  # 查找尚未完成邮箱验证的注册资料
    with cursor() as cur:  # 只读暂存信息
        cur.execute("SELECT * FROM pending_registrations WHERE email=%s", (email.lower(),))  # 用小写邮箱匹配注册记录
        return cur.fetchone()  # 返回暂存资料，找不到时返回空值


def delete_pending_registration(email: str) -> None:  # 清理指定邮箱的待验证注册资料
    with cursor(commit=True) as cur:  # 保存本次清理
        cur.execute("DELETE FROM pending_registrations WHERE email=%s", (email.lower(),))  # 只移除这个邮箱的临时记录


def issue_email_code(email: str, purpose: str, client_ip: str = "",  # 为指定邮箱和用途签发验证码，可附带请求来源
                     minutes: int = 10) -> tuple[int, str] | None:  # 验证码默认十分钟有效，未签发时返回空值
    code = f"{secrets.randbelow(1_000_000):06d}"  # 生成六位随机数字，位数不够就在左边补零
    with cursor(commit=True) as cur:  # 校验、旧码作废和发放新码一起提交
        # 与封禁事务按相同顺序锁定账号，避免并发请求在封禁后写入新验证码。
        if purpose == "login":  # 只有登录验证码需要先查账号状态
            cur.execute("SELECT status FROM accounts WHERE email=%s FOR UPDATE", (email.lower(),))  # 按邮箱锁住账号，防止检查期间状态被改动
            account = cur.fetchone()  # 读取当前账号状态
            if not account or account["status"] != "active":  # 账号不存在或不能正常使用时
                return None  # 不签发登录验证码
        # 密码登录和主动重发共用同一邮箱额度。
        cur.execute(  # 先统计最近一小时的发码次数
            "SELECT COUNT(*) AS total FROM email_codes WHERE email=%s AND purpose=%s "  # 同一邮箱的不同验证码用途分别计数
            "AND created_at >= NOW() - INTERVAL 1 HOUR",  # 只统计过去一小时内生成的记录
            (email.lower(), purpose),  # 传入小写邮箱和本次用途
        )  # 发码次数统计结束
        if cur.fetchone()["total"] >= config.EMAIL_CODE_RESEND_PER_HOUR:  # 检查是否已达到每小时上限
            return None  # 达到上限就不再生成记录
        cur.execute(  # 让之前发出的同类验证码失效
            "UPDATE email_codes SET used=1 WHERE email=%s AND purpose=%s AND used=0",  # 把还没用的旧码统一标为已用
            (email.lower(), purpose),  # 只处理同一个邮箱和用途
        )  # 旧码处理完成
        cur.execute(  # 保存这次的新验证码
            "INSERT INTO email_codes (email, purpose, code, client_ip, expires_at) "  # 记下收件邮箱、用途、验证码、来源地址和到期时间
            "VALUES (%s,%s,%s,%s,%s)",  # 为五项信息分别预留参数
            (email.lower(), purpose, code, client_ip, _now() + timedelta(minutes=minutes)),  # 按配置的分钟数计算新验证码的截止时间
        )  # 新验证码已写入
        return cur.lastrowid, code  # 返回新记录的编号和要发送的验证码


def get_email_code(email: str, purpose: str) -> dict | None:  # 获取某个邮箱和用途下最新的未使用验证码
    with cursor() as cur:  # 读取验证码记录
        cur.execute(  # 在同一用途下找最新的一条
            "SELECT * FROM email_codes WHERE email=%s AND purpose=%s AND used=0 "  # 只挑尚未使用的记录，有效期另行判断
            "ORDER BY id DESC LIMIT 1",  # 按编号从新到旧只取第一条
            (email.lower(), purpose),  # 邮箱统一转小写并区分用途
        )  # 验证码查询结束
        return cur.fetchone()  # 找不到未使用的验证码就返回空值


def bump_email_code_attempts(code_id: int) -> int:  # 核验失败时累计次数，并返回已用次数
    with cursor(commit=True) as cur:  # 计数和读取新值放在同一事务中
        cur.execute("UPDATE email_codes SET attempts=attempts+1 "  # 由数据库直接把次数加一
                    "WHERE id=%s AND used=0 AND expires_at>NOW() AND attempts<%s",  # 必须还没用过、没过期且次数没用完
                    (code_id, config.EMAIL_CODE_MAX_ATTEMPTS))  # 指定验证码编号和最大尝试次数
        if not cur.rowcount:  # 未能增加次数说明已不满足使用条件
            return config.EMAIL_CODE_MAX_ATTEMPTS  # 按次数已用完处理
        cur.execute("SELECT attempts FROM email_codes WHERE id=%s", (code_id,))  # 再读一次更新后的累计次数
        return int(cur.fetchone()["attempts"])  # 把次数以整数形式返回


def consume_email_code(code_id: int) -> bool:  # 核验通过后将验证码标记为已使用
    """消费时原子检查有效期和剩余次数，避免并发校验使用过时的查询结果。"""  # 写入时再检查使用条件，防止并发重复使用
    with cursor(commit=True) as cur:  # 一次完成校验和核销
        cur.execute("UPDATE email_codes SET used=1 WHERE id=%s AND used=0 "  # 只操作仍然未使用的这条验证码
                    "AND expires_at>NOW() AND attempts<%s", (code_id, config.EMAIL_CODE_MAX_ATTEMPTS))  # 同时核对有效期和尝试次数上限
        return cur.rowcount == 1  # 确实改到一条记录才算核销成功


def mark_email_code_used(code_id: int) -> bool:  # 直接作废一条尚未使用的验证码
    with cursor(commit=True) as cur:  # 把作废标记保存下来
        cur.execute("UPDATE email_codes SET used=1 WHERE id=%s AND used=0", (code_id,))  # 按编号修改，已用过的验证码保持原样
        return cur.rowcount == 1  # 返回这次是否把验证码改为已用


def list_email_codes(include_used: bool = False, limit: int = 100) -> list[dict]:  # 供后台浏览验证码，默认只看最近一百条未用且未过期的记录
    with cursor() as cur:  # 只读验证码列表
        if include_used:  # 管理员选择查看历史时
            cur.execute(  # 读取所有状态的验证码
                "SELECT id,email,purpose,code,client_ip,attempts,used,expires_at,created_at "  # 取出后台要展示的验证码资料和尝试次数
                "FROM email_codes ORDER BY id DESC LIMIT %s", (limit,))  # 新记录排在前面，最多返回指定条数
        else:  # 默认只列仍在有效期内的未用验证码
            cur.execute(  # 筛选尚未使用的验证码
                "SELECT id,email,purpose,code,client_ip,attempts,used,expires_at,created_at "  # 取出邮箱、用途、验证码以及时间和状态信息
                "FROM email_codes WHERE used=0 AND expires_at > NOW() "  # 排除用过和已到期的记录
                "ORDER BY id DESC LIMIT %s", (limit,))  # 从最新一条开始，限制列表长度
        return cur.fetchall()  # 把本次筛选出的记录一起返回


def record_password_failure(account_id: int, threshold: int = 10,  # 密码输错就累加失败次数，默认十次触发锁定
                            lock_minutes: int = 60) -> tuple[int, datetime | None]:  # 默认锁定一小时，返回次数和可选的解锁时间
    with cursor(commit=True) as cur:  # 计数、检查和锁定放在同一事务里
        cur.execute(  # 先把本次失败算进去
            "UPDATE accounts SET failed_login_attempts = failed_login_attempts + 1 "  # 让数据库直接增加失败次数
            "WHERE id=%s", (account_id,))  # 只更新当前账号
        cur.execute("SELECT failed_login_attempts FROM accounts WHERE id=%s", (account_id,))  # 读回该账号最新的失败计数
        attempts = int(cur.fetchone()["failed_login_attempts"])  # 取整数方便与门槛比较
        if attempts >= threshold:  # 达到或超过门槛时开始锁定
            until = _now() + timedelta(minutes=lock_minutes)  # 用当前时间加上锁定分钟数算出解锁时间
            cur.execute(  # 将这轮失败次数清零并设置解锁时间
                "UPDATE accounts SET failed_login_attempts=0, locked_until=%s WHERE id=%s",  # 下轮从零开始，锁定期间由截止时间控制
                (until, account_id),  # 传入刚算出的时间和账号编号
            )  # 账号锁定设置完成
            return attempts, until  # 返回触发锁定时的次数及截止时间
    return attempts, None  # 未触发锁定时只带回累计次数


def clear_password_failures(account_id: int) -> None:  # 同时清除账号的密码错误计数和临时锁定
    with cursor(commit=True) as cur:  # 保存重置后的状态
        cur.execute(  # 把失败次数和锁定时间一起恢复到初始值
            "UPDATE accounts SET failed_login_attempts=0, locked_until=NULL WHERE id=%s",  # 计数归零，取消锁定截止时间
            (account_id,),  # 只影响指定账号
        )  # 失败计数和锁定状态已重置
