FROM node:20-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .

ARG VITE_SCHOOL_NAME="Iqra English Medium School"
ARG VITE_SCHOOL_SHORT_NAME="Iqra School"
ARG VITE_CONTACT_EMAIL=""
ENV VITE_SCHOOL_NAME=$VITE_SCHOOL_NAME \
    VITE_SCHOOL_SHORT_NAME=$VITE_SCHOOL_SHORT_NAME \
    VITE_CONTACT_EMAIL=$VITE_CONTACT_EMAIL

RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
