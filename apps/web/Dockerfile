FROM node:22-alpine AS dependencies
WORKDIR /app
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci

FROM node:22-alpine AS builder
WORKDIR /app/apps/web
ARG NEXT_PUBLIC_TESTOS_API_URL=http://localhost:8000
ARG TESTOS_API_UPSTREAM=
ENV NEXT_PUBLIC_TESTOS_API_URL=$NEXT_PUBLIC_TESTOS_API_URL
ENV TESTOS_API_UPSTREAM=$TESTOS_API_UPSTREAM
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=dependencies /app/node_modules ./node_modules
COPY packages/ui /app/packages/ui
COPY packages/features /app/packages/features
COPY packages/platform /app/packages/platform
COPY packages/i18n /app/packages/i18n
COPY apps/web/ ./
RUN npm run build

FROM node:22-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
RUN addgroup --system --gid 1001 nodejs && adduser --system --uid 1001 nextjs
COPY --from=builder --chown=nextjs:nodejs /app/apps/web/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/apps/web/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/apps/web/.next/static ./.next/static
USER nextjs
EXPOSE 3000
CMD ["node", "server.js"]
