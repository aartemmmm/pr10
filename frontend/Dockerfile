FROM node:22-alpine
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Сборка выполняется после старта API и подготовки демо-меню.
CMD ["sh", "-c", "npm run build && npm run start -- --hostname 0.0.0.0"]
