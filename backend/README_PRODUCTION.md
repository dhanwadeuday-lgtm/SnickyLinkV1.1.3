# SNICKYLINK production backend

Architecture: Flutter → FastAPI → PostgreSQL, with Redis as an optional job wake-up/acceleration layer, durable DB jobs, private media storage, WebSocket realtime, OpenAI Vision and FCM HTTP v1.

## Required production variables
See root `.env.example`. Never commit `.env`, service-account JSON files, API keys or signing keys.

## External services
- PostgreSQL 16+
- Redis 7+
- Private persistent media volume/object-storage adapter
- OpenAI API key for AI verification
- Firebase project + service account for Android push

The application can run locally without Redis/FCM; DB-backed jobs and in-app notifications remain functional. Production refuses SQLite, wildcard CORS and mock AI.
