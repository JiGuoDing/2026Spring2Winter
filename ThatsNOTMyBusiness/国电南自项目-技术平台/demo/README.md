# 睿思数智底座 · 多租户平台企业控制台演示原型 v2（`demo/`）

本目录是面向领导汇报与可行性验证的企业级多租户平台演示原型 v2，部署在公用服务器 `gpu04`（`/data1/jgd/tenant-platform-demo/`），采用旁路业务库 `tenant_platform_v2`（旧版 `tenant_platform` 完整保留供随时回退），独立审计库 `tenant_audit` 原地保留全部历史哈希链。全程显式禁用 GPU（`CUDA_VISIBLE_DEVICES=""`），数据库仅监听本人私有 Unix Socket，Web 服务仅监听回环地址 `127.0.0.1:18090`，通过 SSH 加密隧道在本机浏览器演示，无需申请公网域名或额外安装系统组件。

---

## 一、架构组成与真实/模拟边界

| 层次 | 组件与实现 | 边界标注 |
| :--- | :--- | :--- |
| 双门户企业控制台 | 单一固定域名路径前缀（`/admin/...` 7 项菜单 + `/t/{tenant_id}/...` 5 项菜单），纯 Vue 3 + 语义 CSS 变量 + 内联 SVG，零外网 CDN 依赖；顶栏标注「演示样例」角标，显式选择登录身份 | **真实运行（离线安全）** |
| 统一入口与安全防线 | FastAPI 校验 JWT `aud` 双受众分离、CSRF 与 JWT 绑定、路径租户一致性、伪造请求头忽略、滑动窗口限流（`次/10秒`，触发 `429`）、冻结即时拦截及成员动态授权（`resolve_effective_authz`） | **真实运行** |
| 演示控制面保护 | 启动生成 `run/demo_access.key`（权限 `600`），经 `POST /api/demo/unlock` 签发独立 `HttpOnly` JWT Cookie；重置仅限平台超管；`/api/xray` 区分管理端与租户端（`?audience=portal` 防双 Cookie 误透视）并按当前有效授权裁剪敏感轨迹 | **真实运行** |
| 控制面与业务数据层 | 用户态 PostgreSQL 16.4（`listen_addresses = ''`），受限账号 `biz_app_user`（`NOSUPERUSER`、`NOBYPASSRLS`），二级业务租户（7 个基线 + 新建二级）独立 Schema + 双表（`work_orders` 与 `equipment_assets`）`FORCE RLS`（`USING` + `WITH CHECK`）与敏感列脱敏；一级省公司不建业务表 | **真实运行** |
| 独立审计库 | 独立数据库 `tenant_audit` 与只增账号 `audit_writer`（无 `UPDATE`/`DELETE`/`TRUNCATE` 权限），按租户分链 SHA-256 哈希链，支持 `all / current / historical / platform` SQL 过滤，保留全部 v1 历史记录 | **真实运行** |
| 服务交付模式 B | 订购时仅登记权益与预占配额；首次复算按需启动真实独立 Python 子进程（零 GPU），演示环境同一时间仅允许一个单位运行测点复算实例（互斥返回 `409`），异常与退出自动回收 | **真实进程 + 模拟测点数据** |
| 服务交付模式 C | 集团办公系统（OA）（门户单点跳转）、集团财务查询（受控代理），以及数据查询服务、智能推理与知识检索（服务接入检查，未调用下游专业引擎） | **模拟外围/接入预览** |
| 底座创建流水线 | 命名空间基线、Capsule、Keycloak、Harbor、Ceph、Git 快照六个步骤仅作状态与时序模拟；建档事务、独立 Schema 创建、必选服务就绪与依赖拓扑分流均为真实执行 | **底座步骤模拟 + 数据层真实** |
| 用量与成本 | 按演示单价估算成本占比（CPU 按申请量与样例用量中的较大值折算）；接口调用次数与独占复算实例运行时长真实累计，不扣款、不冻结预算 | **基线样例 + 实测累计** |

---

## 二、任意电脑快速接入指南与运维命令

服务默认仅监听 `gpu04` 本机回环地址 `127.0.0.1:18090` 与本人私有 Unix Socket（不向公网明文暴露端口）。切换任意电脑后，只要具备登录跳板机/`gpu04` 的 SSH 权限，按以下任一方式即可快速访问。

### 方式 A：一键脚本（推荐，自动检测 `~/.ssh/config` 与远端健康；远端未就绪时自动尝试启动）

- **Windows（PowerShell）**：
  ```powershell
  # 静默复制口令到剪贴板并建立隧道（推荐投屏使用，口令不显示在屏幕）
  powershell -ExecutionPolicy Bypass -File demo/scripts/connect_demo.ps1 -CopyKey

  # 如需在终端直接查看口令，改用 -ShowKey；本地端口冲突可加 -LocalPort 18091
  powershell -ExecutionPolicy Bypass -File demo/scripts/connect_demo.ps1 -ShowKey -LocalPort 18091
  ```
- **macOS / Linux**：
  ```bash
  bash demo/scripts/connect_demo.sh               # 默认检查并在需要时启动远端服务后建立隧道（不显示口令，投屏安全）
  bash demo/scripts/connect_demo.sh --show-key    # 建隧道并显示口令
  LOCAL_PORT=18091 bash demo/scripts/connect_demo.sh
  ```

### 方式 B：新电脑零配置单条命令（无需提前配置 `~/.ssh/config`）

```bash
# 1. 建立 SSH 加密隧道（保持此窗口开启）
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -J jiguoding@114.212.10.38 -L 127.0.0.1:18090:127.0.0.1:18090 jgd@10.0.0.15

# 2. 另开窗口获取演示口令（投屏前完成，口令文件权限 600，切勿写入文档或仓库）
ssh -J jiguoding@114.212.10.38 jgd@10.0.0.15 "cat /data1/jgd/tenant-platform-demo/run/demo_access.key"
```

### 方式 C：在新电脑配置 `~/.ssh/config` 别名（长期免输跳板机参数）

```text
Host gpu04
    HostName 10.0.0.15
    User jgd
    ProxyJump jiguoding@114.212.10.38
```

之后直接使用 `ssh -N -L 127.0.0.1:18090:127.0.0.1:18090 gpu04` 即可。

### 访问入口与常用运维（`gpu04`）

在浏览器打开 `http://127.0.0.1:18090/admin/`，输入演示口令解锁后进入显式 6 角色选择页（不执行隐式自动登录）：

- 平台管理门户（7 项菜单）：平台总览（`/admin`）、租户管理（`/admin/tenants`）、服务目录（`/admin/catalog`）、订购与审批（`/admin/subscriptions`，含「变更申请与工单」「租户订购明细」「复算实例运行状态」）、配额与资源池（`/admin/quotas`）、用量与成本（`/admin/metering`）、审计日志（`/admin/governance`）
- 租户业务门户（5 项菜单）：工作台（`/t/{tenant_id}`）、工单与设备（`/t/{tenant_id}/work-orders`）、服务订购（`/t/{tenant_id}/subscriptions`）、组织与成员（`/t/{tenant_id}/members`）、配额与用量（`/t/{tenant_id}/quotas`）

- **端口占用**：换用 `-LocalPort 18091` 或 `-L 127.0.0.1:18091:127.0.0.1:18090`，浏览器改开 `http://127.0.0.1:18091/admin/`。
- **连接超时 / banner exchange 失败**：等待数秒重试，建立长连接后保持终端窗口开启即可。

```bash
cd /data1/jgd/tenant-platform-demo
bash scripts/democtl.sh start     # 启动 PostgreSQL（校验库名与受限角色）与 FastAPI
bash scripts/democtl.sh status    # 查看运行状态（不打印口令明文）
bash scripts/democtl.sh restart   # 精确重启 FastAPI（保留运行期扩容池/冻结/模板状态）
bash scripts/democtl.sh health    # 输出最小化健康检查 JSON（version: v2）
bash scripts/democtl.sh stop      # 身份核验后精确停止 FastAPI 与 PostgreSQL
env/bin/python scripts/verify_e2e_v2.py   # 运行 24 组增强版全链路自动化验收（会重置 v2 业务数据，保留审计历史）
```

---

## 三、真实省份基线、6 个预设身份与 13 项服务目录（`7 / 3 / 1 / 2`）

### 1. 两级租户与 6 个物理资源池

- **江苏省公司**（`js01000000`，L1，`48 核 / 100 次/10秒`）：下辖 `js01ne0001` 江苏新能源板块（`16/20`）、`js01th0001` 江苏煤电板块（`10/20`）及 L2 例外自管 `js01ip0001` 靖江独立电厂（`12/20`）。
- **山东省公司**（`sd02000000`，L1，`30 核 / 60 次/10秒`）：下辖 `sd02ne0001` 山东新能源板块（`12/20`）、`sd02th0001` 山东煤电板块（`10/20`）。
- **四川省公司**（`sc03000000`，L1，`36 核 / 80 次/10秒`）：下辖 `sc03hy0001` 四川水电板块（`14/30`）、`sc03ne0001` 四川新能源板块（`12/20`）。
- **物理资源池**（独立于行政总额，共 6 个）：`pool-js-l1 (34 核)`、`pool-js-l2 (16 核)`、`pool-sd-l1 (30 核)`、`pool-sd-l2 (16 核)`、`pool-sc-l1 (36 核)`、`pool-sc-l2 (16 核)`；配套 12 套标准配额模板。

### 2. 六个预设演示身份（另含 3 名普通目录人员仅供成员管理使用）

| 账号标识 | 身份定位 | 权限与视角 |
| :--- | :--- | :--- |
| 管理员A | 平台超级管理员 | 管理端 `aud=admin` 完整写权限（建档、审批、冻结、运维回调、回收模式 B、重置基线） |
| 审计员A | 安全审计员 | 管理端 `aud=admin` 只读权限（写操作返回 `403`） |
| 管理员B | 江苏省公司管理员 | 业务门户 `aud=portal`，可受控切换江苏新能源/煤电，无权直入靖江独立电厂 |
| 管理员C | 靖江电厂管理员 | 业务门户 `aud=portal`，L2 独立自管视角 |
| 用户A | 如东运维员 | 业务门户 `aud=portal`，仅可见如东海上风电场数据（2/4 行），敏感字段脱敏 |
| 用户B | 集团跨省专家 | 业务门户 `aud=portal`，可在江苏新能源、山东新能源与四川水电间受控换签 |

### 3. 13 项服务目录（按提供平台正交划分，共 50 条基线订购记录）

- **技术平台（7 项）**：2 项默认必选（业务门户、待办事项）、4 项模式 A 共享应用（流程与消息、设备档案、检修工单、工单统计）、1 项技术平台侧托管模式 B 示例（燃料管理）。
- **数据平台（3 项）**：测点批量复算（模式 B `4.0` 核，按需启动独立 Python 子进程）、发电出力情景推演（模式 B `6.0` 核，需运维准备独立数据库）、数据查询服务（`svc-data-query`，模式 C 受控代理 `0.0` 核，服务接入检查）。
- **人工智能平台（1 项）**：智能推理与知识检索（`svc-ai-assist`，模式 C 受控代理 `0.0` 核，服务接入检查与 Token 用量限制说明）。
- **既有及外部系统（2 项）**：集团办公系统（OA）（模式 C 单点跳转 `0.0` 核）、集团财务查询（模式 C 受控代理 `0.0` 核）。

`js01ne0001` 基线订购 `10` 项（含两项跨平台代理服务，管理员B可用 `8` 项业务入口、用户B可用 `7` 项、用户A仍 `2` 项）；因新增项均为 `0.0` 核，既有 CPU 账本（江苏 `38/48`、共享池 `26/34`、`js01ne0001` `5.8/16`、向导默认 `5.8/6`、四川 L2 `6.2/8`）保持零变化。存量 `tenant_platform_v2` 通过 `schema_migrations` 一次性迁移 `v2_three_platform_v1` 平滑升级，重复启动绝不覆盖用户主动退订或撤权。

新增只读资源核验接口：`GET /admin/api/tenants/{tenant_id}/resource-bindings`（管理端与只读安全审计员均可调用；读取租户、配额、资源池与订购等治理表及 `pg_catalog` 系统目录，返回治理白名单元数据与方案映射，不读取业务数据、不返回凭据）。

新增受控代理接口：`GET /t/{tenant_id}/api/mode-c/data-platform` 与 `GET /t/{tenant_id}/api/mode-c/ai-platform`（仅执行平台侧真实鉴权、限流、审计与上下文预览，未调用下游引擎，不产生虚假 Token 消耗）。

---

## 四、单窗口“三详三略”汇报剧本（详见讲解手册 v0.2）

完整口播、演前检查、建档后状态变化、10 秒急救卡与按需追问加演模块请直接使用现行手册 [多租户平台原型系统实战演示讲解手册-v0.2.md](../交付物/多租户平台原型系统实战演示讲解手册-v0.2.md)（保留 `v0.1` 作为历史记录）。推荐主线（精简版约 6 分 30 秒，完整版约 13 分钟）：

1. **平台总览（略讲①）**：管理员A查看 10 租户、跨平台服务分布横条（`7/3/1/2`）及江苏 `38/48` 与共享池 `26/34`。
2. **新单位建档与防超配（详讲①）**：三步向导展示 `B/D/R/S` 定档、依赖展开 `5.8/6` 核，对比 `9` 核超池（`35/34`）与 `5` 核缺口拦截，再提交 `6` 核等待 6 项服务全部就绪（模拟编排步骤默认折叠）。
3. **用量与成本（略讲②，完整版）**：建档后立即查看盐城已按 `5.8` 核预占自动入账（`¥696.00`，仅作演示参考、不扣款）。
4. **省公司下钻与多模式应用（略讲③）**：切管理员B查看 4 张下属单位卡片与靖江独立自管边界，按名称进入江苏新能源板块（完整版演 1 次测点批量复算独立进程结果卡并立即停止实例）。
5. **同套应用、隔离与越权拦截（详讲②）**：对比管理员B明文 `WO-JS-0186`（`4/6`）与用户A同单脱敏（`2/3`，正常加载无误触发 `SERVICE_RBAC_DENIED`），打开双表 `FORCE RLS` 简洁实证卡并验证跨租户访问限制复制请求 ID。
6. **请求 ID 查询与审计链校验（详讲③）**：切只读安全审计员「审计员A」，在审计日志页输入请求 ID 直接找到 `CROSS_TENANT_PATH_DENIED` 并校验全部审计链。

---

## 五、目录说明

```text
demo/
├── backend/app/          # FastAPI 主应用、安全网关、模式 A/B/C、PG 双表 RLS、只增审计与治理引擎
├── frontend/
│   ├── src/              # Vue 3 + TypeScript 双门户（7+5 视图、通用弹窗/抽屉/向导、离线设计系统）
│   └── dist/             # 预构建静态产物（gpu04 无需 Node.js，零外网 CDN）
├── scripts/
│   ├── democtl.sh        # gpu04 用户态服务启停与边界保护脚本
│   ├── connect_demo.ps1  # Windows 一键 SSH 隧道接入脚本
│   ├── connect_demo.sh   # macOS/Linux 一键 SSH 隧道接入脚本
│   └── verify_e2e_v2.py  # 24 组增强版全链路自动化验收脚本（含双表 RLS、请求 ID 对账与 9/5/6 预检诊断）
└── README.md
```
