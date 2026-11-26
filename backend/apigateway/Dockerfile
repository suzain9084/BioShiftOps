FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY preflight.conf /etc/nginx/includes/preflight.conf
RUN mkdir -p /var/cache/nginx/api && chown -R nginx:nginx /var/cache/nginx
