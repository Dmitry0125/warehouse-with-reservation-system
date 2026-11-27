FROM node:20-alpine

WORKDIR /app

# Сначала копируем только файлы зависимостей для кэширования слоев Docker
COPY package*.json ./
RUN npm install

# Копируем остальной код фронтенда
COPY . .

# Флаг --host обязателен, чтобы Vite был доступен снаружи Docker-контейнера
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
