FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY odin ./odin
RUN pip install --no-cache-dir . \
 && useradd --create-home odin \
 && mkdir -p /home/odin/.odin \
 && chown -R odin:odin /home/odin
USER odin
ENV ODIN_ENV=production
EXPOSE 8765
# Set ODIN_API_KEY on the host; PORT is honoured automatically.
CMD ["sh", "-c", "odin serve --host 0.0.0.0 --require-key"]
