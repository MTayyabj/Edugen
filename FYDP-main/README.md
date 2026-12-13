# Edu Gen — Mathematics Learning Companion

Edu Gen is an Expo / React Native frontend backed by a FastAPI service and PostgreSQL database. The learning catalog has one subject, Mathematics, with topics, units, lessons, and assessments beneath it.

## Backend on Windows

1. Create a PostgreSQL database named `edugen` using SQL Shell or `createdb edugen`.
2. Open PowerShell in `FYDP-main\backend` and create/activate a virtual environment:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```
```command prompt
   cd /d D:\FYDP-APP\FYDP-main\backend
   .venv\Scripts\activate.bat
   python -m pip install -r requirements.txt
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```

3. Edit `.env` and set `DATABASE_URL` to your local PostgreSQL username and password. Replace `JWT_SECRET_KEY` with a long random value. Add the Google OAuth client IDs from the configuration section below. Credentials belong only in `.env`, which is ignored by Git.
4. Apply the versioned schema and start the API:

   ```powershell
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```

5. Open [http://localhost:8000/docs](http://localhost:8000/docs) for Swagger UI. The health endpoint is `GET /health`.

The initial schema migration creates five topic catalog entries (Algebra, Geometry, Trigonometry, Calculus, Probability) and one labeled Algebra starter unit, lesson, and assessment. Migration `0002_google_auth` adds Google account linking and optional local passwords. Other topics intentionally have no fabricated lesson content yet. Downgrading the initial schema removes its starter catalog.

## Frontend

In another PowerShell window, open `FYDP-main`, copy `.env.example` to `.env`, then run:

```powershell
npm install
npm run dev
```

Set `EXPO_PUBLIC_API_URL` to `http://localhost:8000/api/v1`. For a physical phone, use the development computer's LAN IP instead of `localhost`. The frontend service layer uses the bearer token from secure app storage, rotates refresh tokens after a 401, and retries the original request once.

### Google sign-in configuration

1. Create Google OAuth client IDs for the platforms you will use (Web, iOS, and Android) in the same Google Cloud project. The app identifiers currently set in `app.json` are `com.edugen.app` for both iOS and Android; use these when creating the mobile clients, or change them to your final identifiers first. Android OAuth setup also needs the signing certificate SHA-1 fingerprint.
2. Add the IDs to the backend `backend/.env` as a comma-separated value, for example `GOOGLE_CLIENT_IDS=web-id,ios-id,android-id`. The backend verifies the Google ID token signature, issuer, expiry, email verification, and audience before creating or linking an account.
3. Add the matching IDs to the frontend `.env` as `EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID`, `EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID`, and `EXPO_PUBLIC_GOOGLE_ANDROID_CLIENT_ID`. Leave IDs for unused platforms blank. Restart Expo after changing these values.
4. Apply the new database migration with `alembic upgrade head` from `backend` before starting the API.

Native Google sign-in uses Google's iOS and Android SDKs; web sign-in uses the Web OAuth client through Expo AuthSession. Native sign-in requires an Expo development build or installed app because Expo Go does not include the Google native module. After setting the iOS ID, `app.config.js` derives the required reversed iOS URL scheme; rebuild the app so the native configuration takes effect. For web, configure the Web client's authorized origin and redirect URI for the URL where Expo is running.

## Schema and scoring

The initial PostgreSQL schema has:

- `users` and `refresh_sessions` for learner profiles and revocable refresh-token IDs;
- `math_topics`, `math_units`, `math_lessons`, `math_questions`, and `math_assessments` for the single Mathematics catalog;
- `assessment_attempts`, `submitted_answers`, `lesson_completions`, and `topic_mastery` for server-scored work, completion, progress, and a rolling accuracy baseline;
- `tutor_messages`, `friend_requests`, and `friend_links` for current frontend flows.

Questions keep answer keys in `math_questions.answer_key`. Lesson and assessment GET responses serialize only prompt/options/points. Submitted answers are checked inside the API, attempts are stored, and official pass status is calculated on the server. Assessment submissions require an `Idempotency-Key`; retrying the same submission key cannot grant XP twice. Lesson completion also has a unique `(user_id, lesson_id)` constraint.

The adaptive baseline uses the mean accuracy of up to the latest five attempts for a topic: below 60% recommends easy review, 60–84% recommends medium practice, and 85% or higher recommends a harder activity. The `/learner-model/recommendation` response includes this rule so it can be explained and evaluated in the FYP.

## API outline

Protected endpoints require a bearer access token. `/health`, `/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/auth/google`, and `/api/v1/auth/refresh` are public; `/api/v1/auth/logout` requires authentication.

| Method and path | Purpose |
|---|---|
| `POST /api/v1/auth/register`, `/auth/login`, `/auth/google` | Register or sign in with email/password or a verified Google ID token; returns user and token pair |
| `POST /api/v1/auth/refresh`, `/auth/logout` | Rotate or revoke the supplied refresh token |
| `GET/PATCH /api/v1/users/me` | Read or update the signed-in profile, preferences, privacy, and character |
| `GET /api/v1/users/{id}` and `/users/{id}/stats` | Read public profile summaries; private profiles return 404 to other users |
| `GET /api/v1/topics`, `/topics/{id}`, `/topics/{id}/units` | Mathematics topics and learner progress, organized as the frontend's topic/unit cards |
| `GET /api/v1/lessons/{id}`, `/units/{id}/lessons` | Lesson content and questions without answer keys |
| `POST /api/v1/lessons/{id}/submit` | Submit lesson responses and receive server-scored result/reward |
| `GET /api/v1/units/{id}/assessment` | Retrieve assessment questions without answer keys |
| `POST /api/v1/assessments/{id}/attempts` | Submit `{ "answers": { "<question-uuid>": "x = 4" }, "timeTakenSeconds": 15 }`; send `Idempotency-Key` header |
| `GET /api/v1/users/me/stats`, `/progress`, `/mastery` | Private learning summary, recent attempts/completions, and topic mastery |
| `GET /api/v1/learner-model/recommendation?topic_id=<uuid>` | Rule-based difficulty suggestion and explanation |
| `GET /api/v1/tutor/conversation`, `POST /api/v1/tutor/messages` | User-isolated tutor history and message flow |
| `POST /api/v1/learning-content/generations`, `GET /learning-content/generations/{jobId}` | Start a user-owned mathematics lesson job and retrieve its result/status |
| `GET /api/v1/learning-content/search?query=...` | Search embedded book passages and expert-approved chunks without text generation |
| `GET /api/v1/learning-content/lessons/{lessonId}` | Retrieve a saved generated lesson and backend-attached source references |
| `POST /api/v1/admin/knowledge-base/documents` | Upload approved-source material for chunking, embedding, and pending-triple extraction |
| `GET /api/v1/admin/knowledge-base/triples`, `POST /.../triples/{id}/review` | Inspect provenance and approve/reject extracted triples with review scores |
| `GET /api/v1/learning-content/health` | Check LLM/embedding availability and indexed knowledge counts |
| `/api/v1/friends`, `/friends/requests`, `/friends/search` | Friend lists, public-user search, and request actions |
| `GET /api/v1/leaderboard?tab=global\|friends\|weekly\|monthly` | Public XP or dated assessment reward rankings |

Example login response contains `accessToken`, `refreshToken`, and `user`. Example assessment response contains `attemptId`, `score`, `correctAnswers`, `accuracy`, `passed`, `xpEarned`, and `areasForImprovement`; it never contains answer keys.

## KG-RAG mathematics content generation

The feature uses the existing FastAPI backend, PostgreSQL database, JWT authentication, SQLAlchemy models, and Alembic migrations. The backend owns retrieval and all database access. BGE embeddings run inside the backend process; an OpenAI-compatible text-generation endpoint is still required for generated lessons and personalized tutor replies. The LLM never connects to PostgreSQL.

### Pipeline

1. An authenticated learner selects a Mathematics topic from the existing catalog. The request also carries `englishProficiency`, `applicationField`, and `difficulty` using the values already stored by the preference screen.
2. An expert uploads PDF, TXT, Markdown, RST, or CSV course material through the authenticated admin endpoint. The backend extracts text, creates approximately 1,000-token chunks with a configurable 100-token overlap, records source/page metadata, and asks the configured LLM to extract supported `[Entity1, Relationship, Entity2]` triples.
3. Extracted triples remain `pending`. An expert can inspect the supporting excerpt and source page, then score precision, completeness, and pedagogical relevance from 1–5 and approve or reject the triple. Only approval creates/upserts normalized nodes and an approved directed edge. Rejected and pending triples are excluded from retrieval.
4. The backend embeds the request and retrieves matching rows from the existing `books_embeddings` corpus. When expert-reviewed graph nodes are available, it also seeds graph traversal from those nodes, follows approved edges, and includes the related approved chunks. The default graph depth is 2 and maximum expanded node count is 40.
5. The response prompt receives the learner's preferences, retrieved book passages and citations, plus any available graph context. The backend validates generated JSON against a Pydantic schema and persists the lesson, retrieval trace, model names, and prompt version. Invalid or failed generations are never saved as completed lessons.

### Paper method and implementation choices

The implementation follows the paper's core KG-RAG sequence: chunk course material, automatically extract graph triples, require domain-expert validation, embed the query, retrieve seed concepts, expand context through the knowledge graph, and synthesize from both retrieved text and graph relationships. See the [paper on arXiv](https://arxiv.org/abs/2311.17696).

Engineering choices for this app are: PostgreSQL/pgvector instead of a separate graph store; HNSW cosine indexes; a configurable initial `top-k` of 5; depth 2 and 40 expanded-node defaults; bidirectional BFS that records whether each directed edge was traversed forward or backward; 100-token overlap; prompt/schema versioning; and a persisted retrieval trace for FYP demonstrations. Chunk sizing uses a lightweight word/punctuation token estimate and does not claim to reproduce a model tokenizer. No learning-gain or user-study results are claimed.

### Database and API

Migration `0004_kg_rag_content` adds the reviewable knowledge-graph tables and generated-content jobs. Migration `0007_bge_base_embeddings` aligns the app's chunk and node vectors to 768 dimensions. Migration `0008_books_embedding_search` keeps the existing `books_embeddings` corpus and adds its cosine HNSW index. The book corpus stores 768-dimensional BGE vectors and source metadata (chapter/section/page) for citations.

Example generation request (bearer authentication required):

```json
{
  "topic": "Linear Equations",
  "englishProficiency": "intermediate",
  "applicationField": "computer-science",
  "difficulty": "easy"
}
```

`POST /api/v1/learning-content/generations` returns `202` with `{ "jobId": "…", "status": "queued" }`. Poll `GET /api/v1/learning-content/generations/{jobId}` for `queued`, `processing`, `completed`, or `failed`. Completed responses include validated `content`, backend-attached `sources`, and `retrievalTrace`. Users can only read their own jobs and lessons. A configured `books_embeddings` corpus is sufficient to ground retrieval; graph expansion is optional. Jobs are stored in PostgreSQL, atomically claimed, and run by FastAPI background tasks; set `GENERATION_WORKER_ENABLED=true` in production to enable the poller that resumes queued and stale work after restarts. No Redis service is added.

Admin reviewer access is an explicit user-ID allowlist. Register/sign in the reviewer, set `KG_ADMIN_USER_IDS` to the account UUID(s) in the backend `.env`, then restart the backend. Upload multipart fields `title`, optional `description`, and `file` to `/api/v1/admin/knowledge-base/documents`. Review with JSON such as:

```json
{
  "status": "approved",
  "notes": "The source supports this prerequisite relationship.",
  "precision": 5,
  "completeness": 4,
  "pedagogicalRelevance": 5
}
```

### Google Colab Mathematics textbook ingestion

Use `notebooks/mathematics_textbook_colab_ingestion.ipynb` to extract and chunk a textbook in Colab, embed batches using the exact model reported by the backend, and send them through authenticated FastAPI routes. The Colab endpoints are `GET /api/v1/admin/knowledge-base/colab/config`, `POST /api/v1/admin/knowledge-base/colab/batches`, and `GET /api/v1/admin/knowledge-base/colab/documents/{documentId}`. They use the existing `content_documents`, `content_chunks`, and `extracted_triples` tables and do not require a migration.

Set the `KNOWLEDGE_API_URL`, `KNOWLEDGE_EMAIL`, and `KNOWLEDGE_PASSWORD` values in Colab Secrets. The signed-in account must be in `KG_ADMIN_USER_IDS`. The notebook stops if the backend uses mock embeddings or reports a different embedding dimension. Each batch validates model identity and vector dimensions; repeated chunk indices update/reuse existing rows. The final notebook check confirms the stored chunk count from the database through the authenticated API. Review pending triples using the existing admin review endpoints.

### PostgreSQL and pgvector

The configured development PostgreSQL database is at migration `0008_books_embedding_search`; its pgvector extension and the books HNSW index are installed. Check the target production server and extension before migrating:

```sql
SELECT version();
SELECT name, default_version, installed_version
FROM pg_available_extensions WHERE name = 'vector';
SELECT extversion FROM pg_extension WHERE extname = 'vector';
```

The server-side extension files must be installed for the same PostgreSQL major version before `alembic upgrade head`. On Windows, the official [pgvector installation guide](https://github.com/pgvector/pgvector#installation) uses Visual Studio C++ tools and the matching `PGROOT`, then `nmake /F Makefile.win` and `nmake /F Makefile.win install`. On Linux, install the pgvector package matching the PostgreSQL major version. The migration runs `CREATE EXTENSION IF NOT EXISTS vector`; it cannot install missing server files. It creates HNSW indexes with `vector_cosine_ops` for the book, chunk, and node embeddings. The application query uses `<=>` cosine distance in ascending order.

### Backend embedding model

The backend runs `BAAI/bge-base-en-v1.5` in its own Python process through Sentence Transformers. Query embeddings use the model card's retrieval instruction prefix; passage embeddings remain unprefixed. The default device is `auto`: CUDA is used when the installed PyTorch build and server provide it, otherwise inference runs on CPU. The model is downloaded from Hugging Face on first use and cached under `backend/model-cache`; mount that path to persistent storage on the production backend host so restarts and deployments can reuse it. To run without network access, pre-populate that cache and set `EMBEDDING_LOCAL_FILES_ONLY=true`.

Install backend dependencies from `backend/requirements.txt`, then apply `alembic upgrade head` from `backend`. Migration `0007_bge_base_embeddings` changes both app-owned pgvector columns from 384 to 768 dimensions and clears vectors created by the previous embedding model. Migration `0008_books_embedding_search` adds the HNSW cosine index to `books_embeddings` while preserving its rows. If `content_chunks` or graph nodes already contain source material, regenerate their vectors with `python -m scripts.reembed_knowledge_base`. New document ingests and graph approvals embed through the backend automatically.

Configure production with `EMBEDDING_PROVIDER=local`, `EMBEDDING_MODEL_NAME=BAAI/bge-base-en-v1.5`, and `EMBEDDING_DIMENSIONS=768`. Optional settings are `EMBEDDING_DEVICE` (`auto`, `cpu`, or a PyTorch device), `EMBEDDING_CACHE_DIR`, `EMBEDDING_LOCAL_FILES_ONLY`, and `EMBEDDING_BATCH_SIZE`. Production also needs sufficient RAM/CPU or a CUDA-capable PyTorch runtime and GPU; the model does not call a separate embedding server. For generated lessons and personalized tutor replies, configure the hosted OpenAI-compatible text provider with `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL_NAME`, and `LLM_API_KEY` in the backend `.env`. Do not put model settings or inference credentials in Expo variables or frontend code.

Apply migrations from `FYDP-main\\backend` after server-side pgvector is installed:

```powershell
alembic upgrade head
```

### Existing project status

- Email verification and password recovery are not complete: email delivery, token issuance, deep-link callback, and reset endpoint are not configured. The frontend reports this instead of accepting a mock token.
- Google sign-in is implemented for login and registration. It requires platform OAuth client IDs to be configured in both `.env` files; verified Google emails link to existing accounts. Facebook sign-in has been removed.
- Tutor messages use the configured OpenAI-compatible text model when available and keep an explicit development fallback when it is disabled. Automated quizzes, activities, and knowledge tracing are still not implemented.
- Achievement rules and daily study-minute tracking are not implemented; the achievements endpoint currently returns an empty list and activity minutes remain zero. Streaks use UTC dates. Leaderboard global/friends/weekly/monthly views use server data.
- Social-provider contact imports are not implemented. Lesson and assessment XP are backend-owned.
- The starter content is a small Algebra example for integration demonstration, not a completed curriculum. Geometry, Trigonometry, Calculus, and Probability need authored content.

## Tests

From `FYDP-main\backend` with the virtual environment active:

```powershell
pytest
```

API tests override the database with an isolated in-memory SQLite database; they do not connect to or clear the configured development PostgreSQL database. The production/application database remains PostgreSQL.
