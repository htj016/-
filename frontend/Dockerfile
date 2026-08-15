# 前端镜像：构建静态产物并用 nginx 托管，/api 与 /exports 反代到 backend 服务
FROM node:20-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
# VITE_API_BASE 设为空 = 同源相对路径，由 nginx 反代转发
ENV VITE_API_BASE=""
ENV BASE_PATH=/
RUN npm run build

FROM nginx:1.27-alpine
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
