# 部署与加固清单

## 一、局域网阶段（当前）

1. 服务端机器运行 MySQL 与 `python app.py`，监听 `0.0.0.0:47821`。
2. 防火墙放行 47821；客户端服务器地址填写 `http://<局域网IP>:47821`。
3. 官网、登录页、后台都在同一个 Flask 服务上：
   - `/` 官网
   - `/login` 登录
   - `/admin/` 后台（默认仅本机 IP 可访问）
4. 版本发布：后台「版本管理」填写版本号、最低版本、下载地址
   （例如 `http://<局域网IP>:47821/download/YvxinAgent-Setup.exe`）。
5. 下载文件放在 `installer/dist/`，服务端 `/download/<文件名>` 直接提供。

## 二、公网部署前必须完成

### 1. HTTPS
用 Caddy / Nginx 反向代理到 127.0.0.1:47821，强制 HTTPS，然后：

```python
# server-api/app.py
SESSION_COOKIE_SECURE = True
```

并把 `PUBLIC_BASE_URL` 改为正式域名。客户端 API 已做 Ed25519 验签，但令牌与登录表单必须走 TLS。

### 2. 网络隔离
- MySQL 只监听 `127.0.0.1`，不要暴露 3306。
- Flask 只监听 `127.0.0.1`，由反向代理对外。
- 管理后台只接受本机直连，通过 127.0.0.1 或 localhost 访问。反向代理不要转发 /admin 和 /admin/ 下的请求。局域网用户可访问下载、登录和版本校验。

### 3. 限流存储
当前 `Flask-Limiter` 使用 `memory://`，多进程或多机部署时计数不共享。
生产环境换 Redis：

```python
limiter = Limiter(key_func=get_remote_address, storage_uri="redis://127.0.0.1:6379/0")
```

### 4. 密钥管理
- `secrets.enc` 依赖 Windows DPAPI，**不能直接拷到 Linux**。
  公网服务器改用环境变量或 Vault 类服务，注入同名变量：
  `DB_PASSWORD`、`FLASK_SECRET_KEY`、`SIGNING_PRIVATE_KEY`、`ADMIN_PASSWORD_HASH`、`UPSTREAM_API_KEY`。
- 私钥文件 `server-api/keys/` 不得进入代码仓库或打包产物。
- 更换签名密钥后，所有旧令牌立即失效（客户端会要求重新登录），这是预期行为。

### 5. 卡密线路
- `setup_secrets.py --set-upstream` 配置服务端上游 Key。
- 上游 Key 建议使用单独账号与额度上限，避免与个人账号混用。
- `/api/v1/chat` 的 SSE 为逐块透传，未做逐块签名；公网阶段建议：
  - 仅允许 HTTPS；
  - 或改为服务端聚合完毕后一次性签名返回（牺牲流式体验）。
- 当前卡密线路固定单一上游（`UPSTREAM_BASE_URL`），若要支持多厂商，
  需要在 `routes/api.py` 增加「模型 → 上游」映射与各自的 Key。

### 6. 账号安全
- 已实现邮箱验证码注册 / 验证码登录 / 连续 10 次密码错误锁定 1 小时 / 高频算术验证码。
- 配置 SMTP：在 `.env` 填 `SMTP_HOST/SMTP_PORT/SMTP_USER`，再运行
  `python setup_secrets.py --set-smtp` 保存授权码；QQ 邮箱需开启 SMTP 并使用授权码。
- 未配置 SMTP 时验证码写入 `email_codes` 表并在后台「验证码」页显示，
  公网环境务必配置 SMTP，并定期清理过期验证码（`DELETE FROM email_codes WHERE expires_at < NOW() - INTERVAL 1 DAY`）。
- 验证码在库中为明文（便于后台转达），请限制后台访问并做好数据库权限隔离。
- 管理后台密码定期更换：`python setup_secrets.py --set-admin`。
- 所有登录、封禁、解封、卡密操作已写入 `admin_logs` / `audit_events`，定期备份。

### 7. 客户端防逆向
- 使用 `installer/build.py` 打包，Python 源码不会直接暴露为 `.py`。
- 进一步可接入 PyArmor / Nuitka 编译，并用代码签名证书签名安装包，减少 SmartScreen 拦截。
- 客户端不内置任何模型 Key、卡密或数据库口令；签名公钥可以公开。

### 8. 数据备份
需要备份的表：`accounts`、`license_cards`、`licenses`、`ban_records`、`admin_logs`、`audit_events`、`app_versions`。
建议每日 `mysqldump`，保留 14 天。

## 三、上线检查表

- [ ] HTTPS 生效，HTTP 自动跳转
- [ ] `SESSION_COOKIE_SECURE=True`
- [ ] MySQL / Flask 仅内网可达
- [ ] 管理后台来源限制已改为真实 IP 或 VPN
- [ ] 限流切换 Redis
- [ ] 上游 Key 配置并限额
- [ ] 初始管理员密码已修改
- [ ] 版本接口与下载地址可在公网访问
- [ ] 安装包已签名
- [ ] 数据库备份任务已配置
- [ ] 用非管理员账号完整走一遍：注册 → 登录 → 换设备触发警告 → 后台封禁 → 解封 → 兑换卡密
