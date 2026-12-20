"""共享 Flask 扩展对象在此创建，应用工厂中再绑定，避免路由与入口循环导入。"""  # 路由在应用创建前就能引用同一个限流器

from limits import parse  # 把限流规则转换成程序能用的格式
from limits.storage import MemoryStorage  # 把请求计数暂存在内存里
from limits.strategies import FixedWindowRateLimiter  # 按固定时间段统计请求次数
from flask_limiter import Limiter  # 给路由加上访问次数限制
from flask_limiter.util import get_remote_address  # 按请求来源 IP 区分访客

limiter = Limiter(  # 准备路由通用的限流设置
    key_func=get_remote_address,  # 按访客来源 IP 计数
    default_limits=[],  # 具体上限由各路由自己指定
    storage_uri="memory://",  # 请求计数只存在当前进程内
)  # 应用启动时再接到 Flask 上


# 仅在认证成功后使用服务端确认的账号 ID。与入口已有的 IP 限流并行。
_account_limits = FixedWindowRateLimiter(MemoryStorage())  # 同一个账号换 IP 也要按账号计数
_rules = {"redeem": parse("5/minute"), "chat": parse("30/minute")}  # 每分钟最多兑换 5 次、聊天 30 次


def allow_account_request(action, account_id):  # 看这个账号还能不能进行指定操作
    return _account_limits.hit(_rules[action], action, str(account_id))  # 给本次操作记一次数，返回是否放行
