FROM node:20-alpine AS dependencies
WORKDIR /workspace
COPY package.json package-lock.json* ./
COPY apps/web/package.json ./apps/web/package.json
COPY packages/shared-types/package.json ./packages/shared-types/package.json
RUN npm ci

FROM node:20-alpine AS builder
WORKDIR /workspace
COPY --from=dependencies /workspace/node_modules ./node_modules
COPY . .
ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL
ARG NEXT_PUBLIC_WS_BASE_URL=ws://localhost:8000/api/v1/realtime/ws
ENV NEXT_PUBLIC_WS_BASE_URL=$NEXT_PUBLIC_WS_BASE_URL
ARG NEXT_PUBLIC_WS_HEARTBEAT_MS=15000
ENV NEXT_PUBLIC_WS_HEARTBEAT_MS=$NEXT_PUBLIC_WS_HEARTBEAT_MS
ARG API_INTERNAL_URL=http://api:8000
ENV API_INTERNAL_URL=$API_INTERNAL_URL
RUN npm run build --workspace @classbridge/web

FROM node:20-alpine AS runner
WORKDIR /workspace
ENV NODE_ENV=production
ENV API_INTERNAL_URL=http://api:8000
COPY --from=builder /workspace ./
EXPOSE 3000
CMD ["npm", "run", "start", "--workspace", "@classbridge/web"]
