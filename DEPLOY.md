# 云端部署指引（GitHub Pages + Render）

架构：前端（GitHub Pages，静态）→ 后端（Render Docker，Node + Python）。
本仓库已包含全部部署配置，按下面顺序操作即可。

## 一、推送到 GitHub

1. 在 GitHub 新建一个空仓库（名字自定，如 `campus-layout`，不要勾选初始化 README）
2. 本地执行：

```bash
cd "<本仓库路径>"
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
```

## 二、部署后端到 Render（免费档）

1. 打开 https://render.com ，用 GitHub 账号登录
2. New → Blueprint → 选择刚推送的仓库（会自动读取根目录 `render.yaml`）
3. 确认创建，等待构建完成（首次约 5~10 分钟）
4. 得到后端地址，形如 `https://campus-layout-backend.onrender.com`
5. 验证：浏览器打开 `<后端地址>/api/health`，返回 ok 即成功

免费档说明：15 分钟无访问会休眠，下次访问约需 30 秒唤醒，答辩前先点一次预热。

## 三、让前端找到后端

1. GitHub 仓库 → Settings → Secrets and variables → Actions → Variables
2. New repository variable：
   - Name: `API_BASE`
   - Value: `<后端地址>`（如 `https://campus-layout-backend.onrender.com`）
3. Actions 页手动 Re-run 一次 `Deploy frontend to GitHub Pages` 工作流

## 四、开启 GitHub Pages

1. 仓库 Settings → Pages → Build and deployment → Source 选 **GitHub Actions**
2. 工作流跑完后，访问 `https://<用户名>.github.io/<仓库名>/`

注意：如果仓库名是 `<用户名>.github.io`，需把 `.github/workflows/pages.yml`
里的 `BASE_PATH` 改成 `/` 再推送。

## 五、本地开发不受影响

- 前端未设置 `VITE_API_BASE` 时自动回落到 `http://127.0.0.1:5000`
- 本地照旧：`backend: npm run dev`，`frontend: npm run dev`

## 日常更新

改完代码后：

```bash
git add -A && git commit -m "描述" && git push
```

前端会自动重新部署；后端（Render autoDeploy）也会自动重建。

## 已知限制

- Render 免费档容器文件系统是临时的：`uploads/`、`exports/` 会在重启后清空
  （对演示无影响，生成的 3dm 请及时下载）
- 前端产物约 750KB（gzip 后 240KB），如后续变慢可做代码分割
- `rhino/App.jsx`、`App_gen1.jsx` 为历史版本文件，未清理，不影响运行
