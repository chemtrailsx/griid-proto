# =============================================================================
# frontend/Dockerfile  — ATVDS Next.js 14 frontend
#
# Multi-stage build:
#   deps     — install node_modules (production + dev)
#   build    — run `next build` to produce the standalone output bundle
#   runner   — minimal Node.js image serving the standalone Next.js app
#
# Requires next.config.js to set `output: 'standalone'`.
# =============================================================================

# ---------------------------------------------------------------------------
# Stage 1: deps
# Install ALL dependencies (dev deps needed by the build step).
# ---------------------------------------------------------------------------
FROM node:20.14-alpine AS deps

# libc6-compat is required by some native Node addons on Alpine
RUN apk add --no-cache libc6-compat

WORKDIR /app

# Copy package manifests first for better layer caching
COPY package.json package-lock.json* yarn.lock* pnpm-lock.yaml* ./

# Install with the lock file that exists in the project
RUN \
    if [ -f package-lock.json ]; then npm ci --frozen-lockfile; \
    elif [ -f yarn.lock ]; then yarn install --frozen-lockfile; \
    elif [ -f pnpm-lock.yaml ]; then corepack enable pnpm && pnpm install --frozen-lockfile; \
    else npm install; \
    fi

# ---------------------------------------------------------------------------
# Stage 2: build
# Run `next build` — produces .next/standalone for a minimal self-contained
# server, .next/static for static assets, and public/ for public assets.
# ---------------------------------------------------------------------------
FROM node:20.14-alpine AS build

RUN apk add --no-cache libc6-compat

WORKDIR /app

# Copy installed node_modules from deps stage
COPY --from=deps /app/node_modules ./node_modules

# Copy the rest of the application source
COPY . .

# Build-time environment variables (overridable via docker-compose build args)
ARG NEXT_PUBLIC_API_URL=/api
ARG NEXT_PUBLIC_WS_URL=/ws
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}
ENV NEXT_PUBLIC_WS_URL=${NEXT_PUBLIC_WS_URL}
ENV NEXT_TELEMETRY_DISABLED=1

# Produce the standalone Next.js build
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 3: runner
# Minimal production image — only the standalone bundle and static assets.
# Non-root user for security.
# ---------------------------------------------------------------------------
FROM node:20.14-alpine AS runner

RUN apk add --no-cache libc6-compat

WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

# Non-root user / group
RUN addgroup --system --gid 1001 nodejs \
    && adduser  --system --uid 1001 nextjs

# Copy standalone server bundle from build stage
COPY --from=build --chown=nextjs:nodejs /app/.next/standalone ./

# Copy static assets — served by the standalone server directly
COPY --from=build --chown=nextjs:nodejs /app/.next/static ./.next/static

# Copy public directory (favicon, robots.txt, etc.)
COPY --from=build --chown=nextjs:nodejs /app/public ./public

USER nextjs

EXPOSE 3000

# The standalone bundle outputs a `server.js` at the root of the standalone dir
CMD ["node", "server.js"]
