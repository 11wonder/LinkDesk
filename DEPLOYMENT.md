# LinkDesk 0.5.0 外网试点方案（待批准）

试点域名为 `linkdesk.example.com`。先验证两台电脑和一台安卓手机。暂不开放全员接入，不需要公司账号系统或管理后台。

## 上线前

- 确认云主机的出站带宽、月流量计费、现有业务峰值及可恢复备份。CentOS 7 已结束维护，见 [CentOS 公告](https://www.centos.org/centos-linux/)。如果仍使用该系统，建议先安排迁移或使用独立的受支持环境。系统迁移单独审批。先处理面板风险提示，轮换曾通过聊天传递的管理密码。
- 确认域名归属和 DNS 修改权限。仅为该子域添加指向获批公网地址的 A 记录，核对解析，申请涵盖该名称的可信 HTTPS 证书并配置续期。不要覆盖已使用的记录、证书或默认站点。
- 备份 Nginx 及站点配置，确认回环端口 18745 空闲。仅使用独立 HTTPS 站点的 TCP 443。不要对公网开放 18745、8742、8743。禁止在站点中注入统计脚本或第三方代码，控制页面和授权由该域名承载。

## 协调服务

在已获批准、受维护且有 systemd 和 Python 3.12 的环境使用。解压到 /opt/linkdesk，代码及虚拟环境仅管理员可写。创建无登录权限的 linkdesk 用户和同名组。创建 /var/lib/linkdesk，属主 linkdesk，权限 0700。从 /opt/linkdesk 执行以下安装步骤。

```sh
python3.12 -m venv venv
venv/bin/python -m pip install -r deploy/requirements.txt
install -d -m 0700 /etc/linkdesk
install -m 0600 deploy/gateway.env.example /etc/linkdesk/gateway.env
```

以上仅供首次安装。核对 gateway.env 指向正确域名且无末尾斜线。安装 deploy/linkdesk.service 到 /etc/systemd/system，执行 `systemctl daemon-reload` 和 `systemctl start linkdesk`。本机访问 http://127.0.0.1:18745/ 验证。仅运行一个实例，在线列表在内存中。

在独立 HTTPS 站点内使用 deploy/nginx.inc，避免重复 location，保留证书验证路径。参见 [Nginx WebSocket 代理](https://nginx.org/en/docs/http/websocket.html)。先通过配置检查，再平滑重载并复查原业务站点及新站点。验证成功后再决定是否随系统启动服务。

### 授权与撤销

在每台被控电脑选择「公司外网」，填写公司地址。通过可信渠道核对并复制本机登记码，替换下面的占位文字。登记仅保存 ID 与公钥。冲突时先查明原因。

```sh
sudo -u linkdesk env LINKDESK_DB=/var/lib/linkdesk/devices.sqlite /opt/linkdesk/venv/bin/python /opt/linkdesk/gateway.py allow '完整登记码'
```

撤销时将末尾的 allow 和登记码改为 remove 和 9 位 ID。立即断开需同时在电脑端停止共享，或重启协调服务（影响所有会话）。改固定密码会重置邀请并撤销快捷授权。邀请可重复使用，请勿公开。浏览器记住的凭据最长有效 30 天。

## 穿透与中继

先验证 HTTPS 和设备登记。跨网络试用建议配套 STUN，直连失败时再启用 [TURN 中继](https://webrtc.org/getting-started/turn-server)。未配置 STUN 或 TURN 时，部分网络可能无法连接。参照 [coturn 配置](https://github.com/coturn/coturn/wiki/turnserver) 单独审批和配置。

- 在受维护的主机使用专用地址，配置公网地址映射和 realm。仅 STUN 时使用 stun-only，开放 UDP 3478，设置 LINKDESK_TURN 为域名加端口。
- 中继模式使用 use-auth-secret，随机生成至少 32 字节共享密钥，分别写入受限的 static-auth-secret 和 LINKDESK_TURN_SECRET。启用前限制并发和带宽，禁止匿名、回环、内网、云元数据和组播目标，并验证拒绝规则。设置 UDP 中继范围 49160–49259，仅额外放行该范围。服务时钟需同步。当前客户端仅请求 UDP 中继，禁用 UDP 的网络仍可能失败。
- 重启协调服务后分别验证直连和中继。使用流畅画质，记录实际出站带宽和延迟。若 10 路全部中继，每路平均出站 2 Mbps，每天 4 小时、每月 22 天，约需 20 Mbps 和 792 GB 出站流量，未计协议开销及原网站。按实际余量决定是否分离中继。

## 验收与回滚

用公司网络、家庭宽带和手机流量交叉验证。测试错误密码、首次扫码、常用设备一键连接、停止共享、密码变更后旧授权失效及断网恢复。观察业务网站响应、CPU、内存、流量和中继比例，再逐步验证 10 路并发。不记录密码、邀请链接、桌面画面和输入内容。

出现异常时先停止试点共享和独立服务，恢复原站点配置，检查通过后重新加载，核验业务站点。仅撤销本次新增的域名解析和防火墙规则，保留受限的登记库备份。
