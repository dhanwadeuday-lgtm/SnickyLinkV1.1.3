# SNICKYLINK final production checklist

- [x] 5 independent 2-hour Snick windows
- [x] Personalization V2
- [x] AI provider abstraction + OpenAI Vision
- [x] AI review fallback
- [x] Private media + signed URLs
- [x] WebSocket realtime + event replay
- [x] E2EE client encryption architecture
- [x] Disappearing messages/media
- [x] Infinite Legendary progression
- [x] Diamond Vault
- [x] Leaderboard privacy
- [x] Community moderation
- [x] Notification preferences + push registration
- [x] Durable background jobs + optional Redis dispatcher
- [x] PostgreSQL production guard/config
- [x] Refresh-token rotation
- [x] Secure token/key storage on Flutter
- [x] Security headers/rate limiting/session revocation
- [x] Automated backend test suite

## Before release
1. Fill `.env` with real secrets.
2. Provision PostgreSQL/Redis/private storage.
3. Configure Firebase Android project and add its platform config.
4. Configure OpenAI API key and verify model availability.
5. Run database migrations against a backup.
6. Run backend tests and a real Android device smoke test.
7. Enable HTTPS/WSS and production CORS origins.
8. Verify push delivery, AI verification, deletion and backup/restore.
