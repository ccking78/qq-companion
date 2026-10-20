FROM node:22-bookworm-slim@sha256:efd0ab5780c2d9ab1f0f869571a00d5edb17793bff4cce4a2792e3eb0ffc7562
ENV NODE_ENV=production
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund && npm cache clean --force
COPY src ./src
COPY ui ./ui
COPY assets ./assets
COPY local-companion ./local-companion
COPY start-cloud.mjs ./
USER node
CMD ["node", "--max-old-space-size=128", "start-cloud.mjs"]
