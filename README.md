# 胃安 · 最终部署包（患者端 + 医生端 + 后端，一个仓库）

这个文件夹可以直接上传成一个 GitHub 仓库，然后开 **Codespaces** 跑起来：
手机用流量、医生用另一个 Wi-Fi，两端都能连到同一个公网地址面诊，**不需要在同一个 Wi-Fi**。

```
patient/        患者端网页（含新的 2D 分区人体图）
doctor/         医生端网页
backend/        问诊服务（Python，零依赖；订单 / 候诊 / 视频信令 / 病例库 / 分诊引擎）
server/ice.json STUN 配置（国内可用的 STUN 已放前面）
.devcontainer/  Codespaces 配置（自动转发 8080）
setup.sh        一键启动（同时托管两端）
```

---

## 一、上传到 GitHub

1. 打开 https://github.com/new 新建仓库，比如 `weisafety`
2. 把**这个文件夹里的全部内容**（`patient/ doctor/ backend/ server/ .devcontainer/ setup.sh` 等）上传进去
   - 网页上传时把文件直接拖进仓库页面即可；`.devcontainer` 这种点开头的文件夹也要传
   - `.gitignore` 已排除数据库文件，`backend/data/clinic.db` 会在首次启动自动生成

## 二、开 Codespaces

1. 仓库页 → 绿色 **`Code ▾`** → **`Codespaces`** 标签 → **`Create codespace on main`**
2. 等 VS Code 界面打开（1–2 分钟）
3. 在下方终端里输入：

   ```bash
   bash setup.sh
   ```

   看到 `胃安 · 在线问诊服务已启动` 就成功了。脚本会打印你的两个地址：

   ```
   患者端： https://xxxxx-8080.app.github.dev/
   医生端： https://xxxxx-8080.app.github.dev/doctor/
   ```

4. 底部 **`Ports`** 面板 → 找到 `8080` → 右键 → **`Port Visibility` → `Public`**
   （不设 Public，手机和其他网络打不开）

## 三、开始用

| 端 | 地址 | 设备 |
|---|---|---|
| 患者端 | `https://xxxxx-8080.app.github.dev/` | 手机（流量或任意 Wi-Fi） |
| 医生端 | `https://xxxxx-8080.app.github.dev/doctor/` | 医生电脑/平板（任意网络） |

- 手机评估 → 结果页 / 在线医生 tab → 选医生 → 支付 → 拿 6 位诊室号 → 进诊室
- 医生端候诊台看到订单 → 接诊 → 进入通话
- 两端都在 https 下，摄像头/麦克风可用
- 患者端页面是同一个服务托管的，`js/clinic.js` 的 `base` 留空即可（同源），不用改

## 四、跨网络视频说明

- 两端都连 Codespaces 的 **公网 https 地址**，所以不再受“必须同一 Wi-Fi”限制
- 视频是浏览器点对点（WebRTC），服务端只做信令
- STUN 已配置：`stun.miwifi.com` / `stun.qq.com` / `stun.chat.bilibili.com`（国内可达）+ Google 备用
- **大部分网络**（手机流量 + 家用 Wi-Fi）能直接打通；如果双方都是**严格 NAT/公司内网**，可能打不通，这时需要 TURN 中继：
  - Codespaces 不开放 UDP 端口，不能在里面跑 coturn
  - 需要另找一台有公网 IP 的机器跑 TURN（仓库外 `deploy/` 里有 `turnserver.conf`），或使用商业 TURN
  - 配置好后把地址/账号密码填进 `server/ice.json` 的 `turn` 数组即可

## 五、注意

- Codespaces 免费额度：**120 核·小时/月**（2 核 = 60 小时），30 分钟无操作自动休眠
- 休眠/重建后地址可能变化 → 重新 `bash setup.sh`，刷新页面即可（页面是同一个地址，不用改配置）
- 长时间稳定演示：用云服务器跑同一个文件夹（`python backend/main.py`），或给 Codespaces 定时保活
- 病例库：首次启动自动导入 36 条自建 + 73 条公开数据集；`backend/data/cases_public.jsonl` 随包携带
- 数据库：`backend/data/clinic.db` 会自动生成，不要提交到仓库

## 六、常用命令

```bash
bash setup.sh                 # 启动
pkill -f 'backend/main.py'    # 停止
tail -f /tmp/clinic.log       # 看日志
python backend/import_public.py   # 重新导入公开病例（需要 CSV 时加 --csv 路径）
```
