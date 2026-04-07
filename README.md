# 播客转写助手 - 后端服务

基于 Render 免费部署的分段播客转写服务。

## 部署步骤

### 1. 创建 GitHub 仓库

```bash
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/podcast-transcriber-server.git
git push -u origin main
```

### 2. 在 Render 上部署

1. 访问 https://render.com 并注册账号
2. 点击 "New +" → "Web Service"
3. 连接你的 GitHub 仓库
4. 配置如下：
   - **Name**: podcast-transcriber
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn server_segmented:app --bind 0.0.0.0:$PORT --timeout 900`
5. 添加环境变量：
   - `SEGMENT_DURATION`: 120 (每段2分钟)
6. 点击 "Create Web Service"

### 3. 获取部署地址

部署完成后，Render 会提供一个类似 `https://podcast-transcriber-xxx.onrender.com` 的 URL。

### 4. 更新小程序配置

将小程序中的 `API_BASE_URL` 更新为 Render 提供的 URL。

## 特点

- 支持任意时长音频转写
- 自动分段处理，适配 Render 15分钟限制
- 实时进度反馈
- 完全免费

## 注意事项

- Render 免费版有 15 分钟运行时间限制，使用 2 分钟分段可确保稳定运行
- 免费版会在 15 分钟不活动后休眠，首次访问可能需要等待唤醒（约 30 秒）
