FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir .
EXPOSE 8766
CMD ["sarfwazn", "serve", "--db", "/data/sarfwazn.db", "--offers", "examples/offers_2025q3.csv", "--host", "0.0.0.0", "--port", "8766"]
