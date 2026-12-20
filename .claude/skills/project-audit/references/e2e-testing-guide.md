# E2E 测试指南（Chrome DevTools MCP）

> 使用 Chrome DevTools MCP 进行端对端测试。

---

## 准备工作

```bash
# 启动服务
docker compose up -d
cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
cd frontend && npm run dev

# 确认 MCP 可用
mcp__chrome-devtools__list_pages
```

---

## 核心测试流程

### 1. 用户注册登入

```bash
mcp__chrome-devtools__navigate_page url="http://localhost:5173/register"
mcp__chrome-devtools__take_snapshot
mcp__chrome-devtools__fill_form elements=[...]
mcp__chrome-devtools__click uid="register-button"
mcp__chrome-devtools__wait_for text="注册成功"
```

### 2. 个人档案

```bash
mcp__chrome-devtools__navigate_page url="http://localhost:5173/profile"
mcp__chrome-devtools__fill uid="display-name" value="测试用户"
mcp__chrome-devtools__click uid="save-button"
mcp__chrome-devtools__wait_for text="储存成功"
```

### 3. 探索配对

```bash
mcp__chrome-devtools__navigate_page url="http://localhost:5173/discovery"
mcp__chrome-devtools__click uid="like-button"
mcp__chrome-devtools__click uid="pass-button"
```

### 4. 聊天功能

```bash
mcp__chrome-devtools__navigate_page url="http://localhost:5173/messages"
mcp__chrome-devtools__click uid="match-item-0"
mcp__chrome-devtools__fill uid="message-input" value="你好！"
mcp__chrome-devtools__click uid="send-button"
```

---

## 错误检测

```bash
# 控制台错误
mcp__chrome-devtools__list_console_messages types=["error", "warn"]

# 网路请求
mcp__chrome-devtools__list_network_requests
mcp__chrome-devtools__get_network_request reqid=123

# 截图
mcp__chrome-devtools__take_screenshot fullPage=true filePath="./screenshot.png"
```

---

## 测试检查清单

| 流程 | 验证点 |
|------|--------|
| 注册 | 表单验证、成功跳转、API 201 |
| 登入 | 错误讯息、Cookie 设置 |
| 档案 | 必填验证、储存成功 |
| 探索 | 卡片显示、操作正常 |
| 聊天 | 讯息发送、即时接收 |
