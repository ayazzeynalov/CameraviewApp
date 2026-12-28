FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
# Exactly the locked versions, and without running scripts of the packages.
RUN npm ci --ignore-scripts

FROM node:24-alpine AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN mkdir -p public
RUN npm run build

FROM node:24-alpine AS runner
# Alpine publishes security fixes before the Node image is rebuilt with them.
# The app starts with "node" directly, so the package managers of the base image
# are not needed at runtime. Removing them also removes their vulnerable packages.
RUN apk upgrade --no-cache \
    && rm -rf /usr/local/lib/node_modules /opt/yarn-* \
    && rm -f /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
        /usr/local/bin/yarn /usr/local/bin/yarnpkg
WORKDIR /app
ENV NODE_ENV=production
COPY --from=builder /app/public ./public
# "next start" writes to .next/cache, so the runtime user has to own this directory.
COPY --from=builder --chown=node:node /app/.next ./.next
COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/package.json ./package.json
# "next start" reads it again. Without the file it silently uses the defaults.
COPY --from=builder /app/next.config.mjs ./next.config.mjs
USER node
EXPOSE 3000
CMD ["node", "node_modules/next/dist/bin/next", "start"]
