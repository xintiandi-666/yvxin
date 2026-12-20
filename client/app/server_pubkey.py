"""由 server-api/setup_secrets.py 自动生成，用于校验服务端响应签名。"""  # 服务端初始化时会重写这个文件

# 客户端仅包含验签公钥；服务端私钥不应复制到此处或随客户端分发。

SERVER_PUBLIC_KEY_PEM = '-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEAE5oY0+m4XwwGp/AtIfaPexvtv67TwOcpW8ULjNweFpk=\n-----END PUBLIC KEY-----\n'  # 验证响应时用这把公钥
