FROM node:24-alpine AS build

WORKDIR /app

COPY package*.json ./

RUN npm ci

COPY . .

ARG VITE_API_BASE_URL=""
ARG VITE_GEOAPIFY_API_KEY=""

ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
ENV VITE_GEOAPIFY_API_KEY=${VITE_GEOAPIFY_API_KEY}

RUN npm run build


FROM nginx:alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf

COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80