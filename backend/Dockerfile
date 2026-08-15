# backend: Node.js + Python 双运行时镜像
# node:20-bookworm 自带 python3.11 与 pip，满足 dxf_to_json.py 的运行需求
FROM node:20-bookworm

WORKDIR /repo

# 先装 Python 依赖（利用层缓存）
COPY backend/requirements.txt /repo/backend/requirements.txt
RUN apt-get update \
  && apt-get install -y --no-install-recommends python3-pip python3-venv \
  && python3 -m pip install --no-cache-dir --break-system-packages -r /repo/backend/requirements.txt \
  && ln -sf /usr/bin/python3 /usr/local/bin/python \
  && apt-get clean && rm -rf /var/lib/apt/lists/*

# 再装 Node 依赖与业务代码
COPY backend/package.json backend/package-lock.json /repo/backend/
RUN cd /repo/backend && npm ci --omit=dev

COPY backend /repo/backend
COPY dt.dxf /repo/dt.dxf
COPY rhino /repo/rhino

ENV NODE_ENV=production
EXPOSE 5000
WORKDIR /repo/backend
CMD ["node", "src/index.js"]
