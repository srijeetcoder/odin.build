FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install -e .
EXPOSE 8765
CMD ["odin", "serve", "--host", "0.0.0.0", "--port", "8765"]
