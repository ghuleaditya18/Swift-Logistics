

## Milestone 5 – AI Integration (AI-1 to AI-5)

### Architecture & Features
- **AI-1 Customer Summary** (`POST /api/ai/customers/{customer_id}/summary`): Grounded narrative summary (overview, recent contact, open issues, pending/overdue follow-ups, risk indicator, clickable source links).
- **AI-2 Suggested Next Follow-up** (`POST /api/ai/customers/{customer_id}/suggest-follow-up`, `POST /api/ai/pending-actions/{action_id}/confirm`, `POST /api/ai/pending-actions/{action_id}/reject`): Persisted one-time pending actions in PostgreSQL (`settings` table with `ai_pending:` prefix, `SELECT ... FOR UPDATE`, 15-min TTL, user-bound).
- **AI-3 AI Complaint Classification** (`POST /api/ai/complaints/classify`): Read-only classification suggesting category, urgency, confidence, and reason inside the New Complaint modal.
- **AI-4 Natural Language Customer Search** (`POST /api/ai/customers/search`): Converts plain-language queries into strictly allowlisted filters (`ConfigDict(extra="forbid")`), executed through `customer_service.list_customers`.
- **AI-5 Central Conversational AI Assistant** (`GET /api/ai/tools`, `POST /api/ai/chat`): Floating right-side panel (`AiAssistantPanel.jsx`) supporting English and Hinglish queries, source links, and confirmation cards.

### Environment Variables (LM Studio / OpenAI-Compatible)
```env
AI_PROVIDER=lm_studio        # lm_studio | openai_compatible | mock | disabled
AI_BASE_URL=http://localhost:1234/v1
AI_API_KEY=lm-studio
AI_MODEL=<your-loaded-model-id>
AI_TIMEOUT_SECONDS=30
AI_DAILY_TOKEN_LIMIT=100000
AI_RATE_LIMIT_PER_MINUTE=20
```

### Verification & 40-Case Evaluation Suite
```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe eval/ai_eval.py
```

### Known Limitations
- Rate limiting and daily token tracking are per-worker in-memory; for multi-worker production deployments, move them to Redis or PostgreSQL.
- `AI_PROVIDER=mock` is intended strictly for offline development/testing and is clearly labeled in responses and UI (`Mock Preview`).
