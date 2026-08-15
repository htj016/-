# 云端部署指引（腾讯云轻量服务器 · 前后端同机 Docker）

架构：一台轻量服务器跑两个容器——nginx 托管前端静态文件并把
`/api`、`/exports` 反代给后端（Node + Python）。浏览器只访问一个
`http://服务器IP`，国内直连，无冷启动，无跨域。

## 一、购买与初始化服务器

1. 腾讯云轻量应用服务器，地域选离你近的（如广州），镜像选
   **Docker CE 应用模板**（开箱即用，免装 Docker）
   - 配置 2C2G 起步；学生认证有优惠价
2. 控制台 → 防火墙 → 添加规则：放行 TCP 80 端口

## 二、部署（服务器上执行）

```bash
# 1. 拿代码（私有仓库需配 SSH key 或 Personal Access Token）
git clone https://github.com/<你的用户名>/<仓库名>.git
cd <仓库名>

# 2. 构建并启动（首次约 5~10 分钟）
docker compose up -d --build

# 3. 查看状态与日志
docker compose ps
docker compose logs -f web backend
```

浏览器打开 `http://<服务器IP>` 即可使用。

## 三、日常更新

本地改完代码 push 后，服务器上：

```bash
cd <仓库名> && git pull && docker compose up -d --build
```

## 四、数据与备份

- DXF 上传（`uploads/`）与导出的 3dm（`exports/`）存在 Docker
  named volume 里，重建容器不丢；换服务器时用
  `docker run --rm -v campus-layout_backend-exports:/data -v $PWD:/backup alpine tar czf /backup/exports.tgz /data` 打包迁移
- 生成的 3dm 建议及时下载，重要方案同时保留本地副本

## 五、域名（可选）

- IP 访问不需要备案；若要绑定域名，国内服务器必须先完成
  ICP 备案（约 2 周），再在轻量控制台关联域名、防火墙放行 80/443

## 六、回退与备选

- GitHub Pages 自动部署流水线（`.github/workflows/pages.yml`）
  仍保留，可作海外备用入口（需按 workflow 内注释配置 `API_BASE` 变量
  指向服务器 IP）
- 单独调试后端：`cd backend && npm run dev`（本机需 Python 3 +
  `pip install ezdxf shapely`）

## 已知事项

- 首次 `docker compose build` 需拉取 node/python 基础镜像，
  服务器在国内可能较慢，可配置 Docker 镜像加速器
- 前端产物约 750KB（gzip 后 240KB），加载一次后浏览器有缓存
- `rhino/App.jsx`、`App_gen1.jsx` 为历史文件，不影响运行
