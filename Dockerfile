FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -e .
ENV ODIN_ENV=production
EXPOSE 8765
# Set ODIN_API_KEY on the host; PORT is honoured automatically.
CMD ["sh", "-c", "odin serve --host 0.0.0.0 --require-key"]
