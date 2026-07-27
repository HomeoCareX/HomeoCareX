FROM node:20-alpine

WORKDIR /app

# Install dependencies first for better caching
COPY package.json package-lock.json ./
RUN npm install

# Copy application source
COPY . .

# Expose port and run Vite server in host mode
EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
