# Web image: Node build of the Angular app -> unprivileged nginx serving it and proxying /api. Build context: web/.
FROM node:24.22.1-alpine3.24@sha256:06d7adf3e0ef61a13f1d28682726366f97a15aa1888c934d3ecec86c33918b53 AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm CYPRESS_INSTALL_BINARY=0 npm ci --no-audit --no-fund --ignore-scripts
COPY . .
RUN npx ng build --configuration production

FROM nginxinc/nginx-unprivileged:1.30.6-alpine3.24@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
# nginx-unprivileged runs as uid 101 and renders /etc/nginx/templates/*.template with envsubst at start.
COPY --chown=101:101 nginx/default.conf.template nginx/templates/security-headers.inc.template /etc/nginx/templates/
COPY --from=build --chown=101:101 /src/dist/web/browser /usr/share/nginx/html
ENV NGINX_PORT=8081 \
    API_UPSTREAM=127.0.0.1:8080 \
    HSTS_HEADER=""
EXPOSE 8081
USER 101
HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD wget -q -O /dev/null http://127.0.0.1:${NGINX_PORT}/healthz || exit 1
