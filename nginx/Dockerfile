# syntax=docker/dockerfile:1
FROM nginx:1.27-alpine

LABEL org.opencontainers.image.title="shipscale-nginx" \
      org.opencontainers.image.description="ShipScale Reverse Proxy and Swarm Load Balancer"

COPY nginx.conf /etc/nginx/nginx.conf

# Validate Nginx syntax during image build
RUN nginx -t

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:80/health >/dev/null || exit 1
