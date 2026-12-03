# syntax=docker/dockerfile:1
FROM nginx:1.27-alpine

LABEL org.opencontainers.image.title="shipscale-frontend" \
      org.opencontainers.image.description="ShipScale Dark DevOps Dashboard UI"

# Clean default Nginx welcome assets and copy ShipScale static frontend
RUN rm -rf /usr/share/nginx/html/*

COPY index.html /usr/share/nginx/html/index.html
COPY css /usr/share/nginx/html/css
COPY js /usr/share/nginx/html/js

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:80/index.html >/dev/null || exit 1
