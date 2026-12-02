# Infrastructure

Local deployment is `docker-compose.yml` at the repo root (batch, API and web app). An AWS
deployment should run the same three images: the batch on a daily schedule (it writes
`daily_forecast.json` to shared storage such as S3), the API reading that file, and the web app as
static files, with `FRED_API_KEY` in a secrets store and never in an image. Not done yet.
