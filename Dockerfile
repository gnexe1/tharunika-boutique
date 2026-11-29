FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt server.py ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY public ./public

ENV PORT=8000
ENV APP_ENV=production
EXPOSE 8000

CMD ["python3", "server.py"]
