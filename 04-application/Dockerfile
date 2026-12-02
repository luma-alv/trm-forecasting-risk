# Web app (Vue + Vite): build stage
FROM node:24-bookworm-slim AS build

WORKDIR /app

ARG VITE_API_URL=/api/
ENV VITE_API_URL=$VITE_API_URL

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build-only

# Serve stage: static files plus a proxy from /api/ to the API service
FROM nginx:alpine

COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
