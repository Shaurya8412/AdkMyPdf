# Engineering Decisions

Legend: **Fact** = documented library behaviour. **Judgment** = my engineering reasoning.
**Measured** = tested in this project. Nothing below is marked Measured unless stated.

---

## D1. Web framework: FastAPI (Phase 1)

1. **Context:** Phase 1. We need a REST API with request validation, typed schemas, and
   auth/DB injection, serving mostly I/O-bound work (uploads, LLM HTTP calls).
2. **Decision:** FastAPI served by Uvicorn.
3. **Reasoning:** Pydantic validation and automatic OpenAPI docs (`/docs`) come built in.
   `Depends()` gives clean injection for DB sessions and the current user (used in Phase 2).
   Async support suits waiting on an LLM API. (Fact + judgment)
4. **Alternatives:** Flask, Django REST Framework.
5. **Comparison:** Flask is simpler and very mature, but validation and API docs need extra
   libraries (e.g. marshmallow, flask-smorest). DRF gives auth, ORM and admin out of the box,
   but is a heavier framework with its own ORM and conventions.
6. **Why not:** Flask would mean assembling pieces FastAPI includes. Django/DRF's ORM and
   admin are more than this project needs, and we already chose SQLAlchemy.
7. **Trade-offs:** Younger ecosystem than Flask/Django; async code has pitfalls (a blocking
   call inside an `async def` route blocks the event loop). CPU-heavy work (embedding) must
   not run carelessly inside async routes.
8. **System impact:** Pydantic schemas become the API contract in every later phase.
   Blocking work (PDF parsing, embedding) will use plain `def` routes, which FastAPI runs in a
   threadpool.
9. **Reconsider if:** The team standardises on Django, or we need built-in admin/ORM features.
10. **Verification:** `/docs` loads and `/health` responds (pending your confirmation).
11. **Interview Q:** *Why FastAPI over Flask?* Built-in validation via Pydantic, automatic
    OpenAPI docs, dependency injection, and async support, without assembling extensions.
    *What's the async pitfall?* Calling blocking code inside `async def` stalls the event loop;
    use `def` routes (threadpool) or offload blocking work.
12. **Status:** Implemented (not yet confirmed by running).

---

## D2. Database: SQLite + SQLAlchemy, created with `create_all` (Phase 1)

1. **Context:** Phase 1. We need storage for users, document metadata and (later) chunk text.
2. **Decision:** SQLite file at `storage/app.db`, accessed through SQLAlchemy 2.x
   (`DeclarativeBase`, per-request sessions via `get_db`). Tables created at startup with
   `Base.metadata.create_all`.
3. **Reasoning:** Zero setup, one file, no server to run; ideal for a learning project
   and a single-instance deployment. SQLAlchemy lets us switch databases by changing
   `DATABASE_URL`, with limited code changes. (Judgment)
4. **Alternatives:** PostgreSQL; SQLModel instead of raw SQLAlchemy; Alembic migrations from day one.
5. **Comparison:** PostgreSQL supports many concurrent writers, richer types, and managed
   hosting. SQLite allows one writer at a time (Fact). Alembic tracks schema changes;
   `create_all` only creates *missing tables* and never alters existing ones (Fact).
6. **Why not:** Our expected load (one instance, few users) doesn't need Postgres concurrency.
   Alembic adds setup overhead before the schema has stabilised.
7. **Trade-offs:** If a model gains a column after the DB exists, `create_all` will not add
   it; during development we delete `storage/app.db` and restart. SQLite on an ephemeral
   cloud disk can be lost on redeploy. `check_same_thread=False` is required because FastAPI
   may use a connection across threads; safe here because each request gets its own session.
8. **System impact:** Chunk text and metadata live here; FAISS holds only vectors (Phase 4).
   Deployment must use a persistent volume (Phase 7) or a hosted DB.
9. **Reconsider if:** Multiple server replicas, noticeable write contention/"database is
   locked" errors, or deployment to a platform with no persistent disk. Add Alembic before the
   first schema change we cannot afford to reset.
10. **Verification:** `/ready` runs `SELECT 1`; `storage/app.db` is created (pending your run).
    Concurrency limits are documented behaviour, not measured here.
11. **Interview Q:** *SQLite vs PostgreSQL here?* SQLite is enough for single-instance and
    zero-ops; Postgres is needed for concurrent writers, replicas, and production durability.
    *What does `create_all` not do?* It doesn't migrate existing tables; use Alembic for that.
12. **Status:** Implemented (not yet confirmed by running).

---

## D3. Configuration: pydantic-settings + `.env` (Phase 1)

1. **Context:** Phase 1. Secrets (JWT key, LLM API key later) and paths must not be hard-coded.
2. **Decision:** `Settings` class in `app/core/config.py` reading environment variables /
   `.env`. `.env` is gitignored; `.env.example` is committed as a template.
3. **Reasoning:** Typed, validated settings with defaults, and the same code works locally
   and in Docker/cloud (where env vars are injected). (Fact + judgment)
4. **Alternatives:** `os.environ` directly; `python-dotenv`; a YAML/JSON config file.
5. **Comparison:** `os.environ` has no types or validation. `python-dotenv` loads `.env` but
   gives no validation. Config files risk committed secrets and are less cloud-native.
6. **Why not:** pydantic-settings is already in the Pydantic family we use and covers both needs.
7. **Trade-offs:** One more dependency. Env vars are not a secrets manager; real production
   secrets should come from the platform's secret store.
8. **System impact:** Every later phase adds settings here (JWT secret, chunk size, model name,
   LLM key). Config errors surface at startup rather than at request time.
9. **Reconsider if:** We need rotating secrets or per-environment config layering.
10. **Verification:** App starts using defaults and with `.env` present (pending your run).
11. **Interview Q:** *Why not hard-code secrets?* They leak via version control and can't differ
    per environment. *Why `.env.example`?* Documents required variables without exposing values.
12. **Status:** Implemented (not yet confirmed by running).

---

## D4. Separate `/health` (liveness) and `/ready` (readiness) (Phase 1)

1. **Context:** Phase 1. Deployment platforms need to know if the app is alive and usable.
2. **Decision:** `/health` returns 200 if the process runs. `/ready` runs `SELECT 1` and returns
   503 if the database is unreachable.
3. **Reasoning:** Liveness failure typically means restart; readiness failure means stop routing
   traffic but don't kill the process. Keeping them separate avoids restart loops during a
   temporary DB problem. (Judgment, standard orchestration convention)
4. **Alternatives:** A single `/health` doing everything; no checks until deployment.
5. **Comparison:** One combined endpoint is simpler but conflates "dead" with "not ready".
6. **Why not:** The extra endpoint is tiny and gives the right signals in Phase 7.
7. **Trade-offs:** `/ready` currently checks only the DB. Later it should also check the
   storage directory, and possibly the embedding model load, but not call the paid LLM API on
   every probe.
8. **System impact:** Docker `HEALTHCHECK` and cloud probes (Phase 7) will use these.
9. **Reconsider if:** Readiness checks become slow or costly.
10. **Verification:** Both endpoints return expected JSON (pending your run). The 503 path is
    untested; a test comes in Phase 6.
11. **Interview Q:** *Liveness vs readiness?* Liveness: should the process be restarted?
    Readiness: should it receive traffic right now?
12. **Status:** Implemented (503 path untested).

---

## D5. Staged dependency installation (Phase 1)

1. **Context:** Phase 1. `sentence-transformers` pulls in PyTorch, a very large install.
2. **Decision:** Install only what Phases 1-3 need now; add `sentence-transformers` and
   `faiss-cpu` in Phase 4. Target Python 3.10-3.12.
3. **Reasoning:** Faster setup, fewer install failures early, and each dependency is added when
   we can explain why it is needed. (Judgment)
4. **Alternatives:** Install everything up front; use a hosted embeddings API instead of local.
5. **Comparison:** Up-front install fails earlier on incompatible platforms but wastes time.
   Hosted embeddings avoid PyTorch entirely but add cost, latency, and send document text to a
   third party. That choice is decided in Phase 4, not now.
6. **Why not:** Nothing requires the heavy packages before Phase 4.
7. **Trade-offs:** Any platform/version incompatibility with PyTorch or FAISS is discovered
   later (Phase 4) instead of now. Versions are unpinned for now.
8. **System impact:** Pin exact versions (`pip freeze`) before Docker in Phase 7 for
   reproducible builds.
9. **Reconsider if:** Phase 4 install fails on the chosen Python version.
10. **Verification:** `pip install -r requirements.txt` succeeds (pending your run). Python
    version compatibility for later packages is an assumption, not verified.
11. **Interview Q:** *Why defer heavy dependencies?* Reduce setup friction and add each
    dependency only when it's justified; it also keeps Docker image size decisions deliberate.
12. **Status:** Implemented.
---

## D6. Password hashing: Argon2id via pwdlib (Phase 2)

1. **Context:** Phase 2. Passwords must never be stored in plaintext, and a database leak should not
   make them cheap to crack.
2. **Decision:** `PasswordHash.recommended()` from pwdlib (Argon2id, library default parameters,
   not tuned). Salt is generated per hash and stored inside the hash string.
3. **Reasoning:** Argon2 won the Password Hashing Competition and is memory-hard, which raises the
   cost of GPU/ASIC cracking. Matches your spec. (Fact + judgment)
4. **Alternatives:** bcrypt, scrypt, PBKDF2.
5. **Comparison:** bcrypt is battle-tested but only CPU-hard and truncates input at 72 bytes
   (Fact). scrypt is memory-hard but has less library support in Python web stacks. PBKDF2 is
   standards-approved (FIPS) but not memory-hard.
6. **Why not:** No compliance requirement forces PBKDF2/FIPS, and bcrypt's advantages (maturity)
   don't outweigh Argon2's stronger resistance to hardware cracking.
7. **Trade-offs:** Each hash/verify takes noticeable CPU time and memory (a few tens of ms, not
   measured here). That slows tests slightly and makes login a CPU-DoS target without rate
   limiting (planned Phase 6). Default parameters are not tuned to our hardware.
8. **System impact:** Hashing runs in `def` routes so it uses the threadpool. `max_length=128` on
   passwords bounds the work per request. Hashes embed their parameters, so we can raise cost
   later and old hashes still verify.
9. **Reconsider if:** Compliance requires FIPS algorithms, login latency becomes a measured
   problem on the deployment hardware, or parameters need tuning.
10. **Verification:** Test asserts the stored value starts with `$argon2` and does not contain the
    plaintext. Pending your `pytest` run. Resistance to cracking is documented behaviour, not
    measured by us.
11. **Interview Q:** *Why not SHA-256 or MD5?* They are fast by design, so attackers can try
    billions of guesses per second; password hashes must be deliberately slow. *Why a salt?* It
    makes identical passwords hash differently and defeats precomputed (rainbow) tables.
12. **Status:** Implemented (tests pending your run).

---

## D7. Authentication: stateless JWT (PyJWT, HS256, Bearer header, 60 min, no refresh token) (Phase 2)

1. **Context:** Phase 2. API clients need to prove identity on every request without the server
   storing sessions.
2. **Decision:** Access token containing `sub` (user id), `iat`, `exp`, signed with HS256 using
   `JWT_SECRET_KEY`. Sent as `Authorization: Bearer`. Lifetime 60 minutes
   (`ACCESS_TOKEN_EXPIRE_MINUTES`). Decode pins `algorithms=[HS256]`. No refresh token.
3. **Reasoning:** Stateless verification means no session table or store; works unchanged if the
   app is later run on several instances sharing the secret. A header fits API clients and
   avoids cookie CSRF concerns. (Judgment)
4. **Alternatives:** Server-side sessions/cookies; RS256 (asymmetric JWT); refresh tokens;
   `python-jose`; third-party auth (Auth0, Firebase, etc.).
5. **Comparison:** Sessions allow instant revocation but need shared storage. RS256 lets other
   services verify tokens without holding the signing secret, which we have no need for.
   Refresh tokens give shorter-lived access tokens plus smooth UX, but need storage, rotation
   and revocation logic. `python-jose` is a comparable library but less actively maintained
   (judgment; verify before relying on it). Hosted auth gives MFA/reset/verification
   but adds an external dependency and vendor lock-in.
6. **Why not:** Our single-service app has no need for asymmetric signing, and the added
   complexity of refresh tokens and hosted auth isn't justified for the current scope.
7. **Trade-offs:** Tokens cannot be revoked before expiry, so a stolen token works for up to
   60 minutes; there is no real "logout". Users must log in again hourly. If the secret leaks,
   anyone can mint tokens. Secret rotation invalidates all tokens.
8. **System impact:** `get_current_user` is the single gate used by Phases 3-5; every document
   and query will be filtered by `current_user.id`. Secret lives in env config, never in code.
9. **Reconsider if:** We need instant revocation or logout, other services must verify tokens
   (move to RS256), or the hourly re-login hurts usability (add refresh tokens).
10. **Verification:** Tests cover valid token, missing token, garbage token, expired token,
    wrong-key signature, and token for a deleted user. Pending your `pytest` run. The
    algorithm-pinning protection is standard practice, not separately tested.
11. **Interview Q:** *JWT vs sessions?* JWT is stateless and scales without shared storage but
    can't be revoked easily; sessions are revocable but need a store. *What does `exp` give
    you and what doesn't it?* It limits stolen-token lifetime but doesn't allow revocation.
    *Why pin the algorithm on decode?* To stop attackers choosing a weaker or `none` algorithm.
12. **Status:** Implemented (tests pending your run).

---

## D8. Login interface: email as identifier, OAuth2 form login (Phase 2)

1. **Context:** Phase 2. Define how users identify themselves and send credentials.
2. **Decision:** Email (validated by Pydantic `EmailStr`, lowercased) is the unique identifier.
   `POST /auth/login` accepts the standard OAuth2 form fields, with the email in `username`.
3. **Reasoning:** Email is what users expect. The OAuth2 form makes Swagger's **Authorize**
   button work, which makes manual testing and later demos much easier. (Judgment)
4. **Alternatives:** Separate username; JSON login body.
5. **Comparison:** Usernames avoid the `email-validator` dependency but add a second thing to
   remember and keep unique. JSON login is slightly cleaner for custom clients but loses Swagger
   Authorize integration.
6. **Why not:** The form's awkwardness (`username` field holds an email) is minor compared with
   the testing convenience.
7. **Trade-offs:** Lowercasing the whole address is a simplification (the local part is
   technically case-sensitive but almost never treated so). No email verification: someone can
   register an address they don't own.
8. **System impact:** Extra dependency `email-validator`. Clients must send
   `application/x-www-form-urlencoded` to login. Email uniqueness is enforced by a database
   unique index, not just a check.
9. **Reconsider if:** We need verified emails or password reset (requires sending email), or a
   frontend prefers JSON.
10. **Verification:** Tests cover case-insensitive duplicates, invalid email (422), short
    password (422). Pending your `pytest` run.
11. **Interview Q:** *Why enforce uniqueness in the database as well as in code?* Two concurrent
    requests can both pass the "doesn't exist" check; only a DB constraint is race-proof.
12. **Status:** Implemented (tests pending your run).

---

## D9. Error behavior: uniform login failure and timing equalization (Phase 2)

1. **Context:** Phase 2. Login errors can leak which emails are registered.
2. **Decision:** Wrong password and unknown email both return the same 401 with the same message.
   When the email is unknown we still verify against a dummy hash to equalize response time.
3. **Reasoning:** Prevents user enumeration through error messages and (partially) through
   timing, since an immediate return would reveal "no such user". (Judgment)
4. **Alternatives:** Specific messages ("no such user" / "wrong password"); no timing mitigation.
5. **Comparison:** Specific messages are friendlier but help attackers build a list of valid
   accounts.
6. **Why not:** Security benefit outweighs the small UX cost.
7. **Trade-offs:** Registration still returns 409 for an existing email, so enumeration remains
   possible there; fixing it needs an email-based flow ("check your inbox"). The timing
   mitigation is best-effort and not measured. There is no rate limiting yet (Phase 6), so
   login can still be brute-forced.
8. **System impact:** The dummy hash is computed once at import time (small startup cost).
9. **Reconsider if:** We add email sending, or add rate limiting/lockout in Phase 6.
10. **Verification:** Test asserts both failures return identical status and body. Timing
    equalization is **not** tested; it is an assumption.
11. **Interview Q:** *What is user enumeration?* Learning which accounts exist from differing
    responses. *Name another place it can leak.* Registration, password reset, and timing.
12. **Status:** Implemented (error parity tested after your run; timing is untested).

---

## D10. Testing approach for auth: in-memory SQLite and dependency override (Phase 2)

1. **Context:** Phase 2. Tests must be fast, repeatable, and must never touch real data.
2. **Decision:** Each test gets a fresh in-memory SQLite database (`StaticPool`), injected by
   overriding the `get_db` dependency. `JWT_SECRET_KEY` is set in `conftest.py` before importing
   the app. `TestClient` is used without a `with` block so app startup doesn't create the real DB.
3. **Reasoning:** FastAPI's dependency injection makes swapping the database a one-line override.
   (Fact + judgment)
4. **Alternatives:** Test against the real `storage/app.db`; a temporary database file; mocking
   the database layer.
5. **Comparison:** The real DB pollutes your data and makes tests order-dependent. Temp files are
   slower and need cleanup. Mocking the DB hides query and constraint bugs.
6. **Why not:** In-memory SQLite gives real SQL behavior (including unique constraints) with
   isolation.
7. **Trade-offs:** In-memory SQLite is not identical to PostgreSQL, so Postgres-specific behavior
   would not be caught if we migrate. Not running lifespan means startup logic is not exercised
   by these tests.
8. **System impact:** The same `client` and `testing_session` fixtures will be reused in Phases
   3-6 for document ownership and integration tests.
9. **Reconsider if:** We migrate to PostgreSQL (then test against Postgres, e.g. in CI).
10. **Verification:** Run `pytest -v`; your real `storage/app.db` should be unchanged by tests.
11. **Interview Q:** *Why override dependencies instead of mocking functions?* It swaps the
    component at the framework boundary, so the real route code and SQL run unchanged.
12. **Status:** Implemented (pending your run).
**Update (Phase 2):** `pytest` showed a StarletteDeprecationWarning: newer Starlette
prefers `httpx2` over `httpx` for `TestClient`. Added `httpx2` to requirements as a test
dependency. `httpx` is kept for runtime LLM calls (Phase 5). Verification: warning absent
after reinstall (pending your run).
---

## D11. Upload handling: streamed to disk, size cap, signature check (Phase 3)

1. **Context:** Phase 3. Accept untrusted files without exhausting memory or accepting non-PDFs.
2. **Decision:** `POST /documents` is a plain `def` route. The file is streamed in 1 MB blocks to disk;
   upload aborts with 413 once it exceeds `MAX_UPLOAD_MB` (default 20). The first bytes must be `%PDF-`
   (415 otherwise); an empty file gives 422. Filename extension and `Content-Type` are ignored.
3. **Reasoning:** Reading the whole file with `await file.read()` lets a large upload consume RAM.
   `Content-Length` and MIME type are client-supplied, so they can't be trusted. (Judgment)
4. **Alternatives:** Read into memory; trust extension/MIME; reject by `Content-Length`; a reverse
   proxy (nginx) body-size limit; libmagic content sniffing.
5. **Comparison:** A proxy limit rejects oversized bodies before the app sees them (good, and worth
   adding in deployment) but doesn't validate content. libmagic detects more types but adds a native
   dependency; we only accept one type.
6. **Why not:** The signature check plus "PyMuPDF must open it" (D12) is sufficient for a single
   accepted format.
7. **Trade-offs:** A file can start with `%PDF-` and still be hostile; the signature is a cheap filter,
   not a security guarantee. Starlette may already buffer the multipart body to a temporary file
   before our route runs, so the cap protects our permanent storage and processing, not temporary
   spooling (unverified; a proxy limit would cover that).
8. **System impact:** Limits come from config. Failures delete any partial file. Blocking work runs in
   FastAPI's threadpool.
9. **Reconsider if:** We deploy behind a proxy (add an upstream limit), accept more file types, or see
   large uploads causing disk or memory pressure.
10. **Verification:** Tests: empty file, wrong signature, corrupt file, oversize (cap lowered to 1 MB),
    each leaving no stored file. Pending your `pytest` run. Memory behavior under large uploads is
    **not** measured.
11. **Interview Q:** *Why not trust the file extension or MIME type?* The client controls both. *Why
    stream?* Bounded memory regardless of upload size.
12. **Status:** Implemented (tests pending your run).

---

## D12. PDF parsing: PyMuPDF, with explicit rejection rules (Phase 3)

1. **Context:** Phase 3. Extract text per page and keep page numbers for citations.
2. **Decision:** PyMuPDF `get_text("text")` per page. Reject: unreadable/corrupt PDFs, password-protected
   PDFs (`needs_pass`), zero-page PDFs, PDFs over `MAX_PDF_PAGES` (default 300), and PDFs with no
   extractable text (likely scanned). Rejections return 422 and remove the stored file. Blank pages are
   skipped but still counted in `page_count`.
3. **Reasoning:** Fast C-backed library, per-page access, and it is in your spec. Rejecting scanned
   PDFs up front avoids creating a document that can never answer a question. (Judgment)
4. **Alternatives:** pypdf, pdfplumber, pdfminer.six, OCR (Tesseract/OCRmyPDF), hosted document AI.
5. **Comparison (from general knowledge, not benchmarked here):** pypdf is pure Python and permissively
   licensed but generally slower with weaker extraction on complex layouts. pdfplumber is stronger for
   tables, which we don't need. OCR handles scans but adds native dependencies, CPU cost and errors.
6. **Why not:** No requirement justifies table extraction or OCR complexity yet.
7. **Trade-offs:** No OCR, so scanned PDFs are unsupported. Multi-column or complex layouts may extract
   in odd reading order. PyMuPDF is AGPL-3.0 or commercial (to my knowledge; verify current terms), which
   is fine for a portfolio project but matters for closed-source commercial use. PyMuPDF parses
   untrusted files, so parser bugs are a residual risk that caps and error handling only reduce.
8. **System impact:** Chunks only exist for pages with text. Page numbers flow into Phase 4/5 citations.
9. **Reconsider if:** Users need scanned PDFs (add OCR as an optional step), the licence becomes a
   problem (switch to pypdf and re-test extraction quality), or extraction quality is poor on real files.
10. **Verification:** Tests use PDFs generated in code: text pages, blank pages, no-text, too many pages,
    password-protected. Extraction quality on real-world PDFs is only checked by your manual test.
11. **Interview Q:** *Why can't text extraction read a scanned PDF?* The pages are images with no text
    layer; you need OCR. *Why reject instead of storing an unusable document?* Fail early with a clear
    message.
12. **Status:** Implemented (tests pending your run).

---

## D13. Chunking: per-page, character-based recursive split, 1000/200 (Phase 3)

1. **Context:** Phase 3. Produce retrievable units that keep exact page numbers.
2. **Decision:** Each page is chunked separately. Split on `\n\n`, then `\n`, then `". "`, then space, then
   hard-split. Pieces are merged up to `CHUNK_SIZE` (1000 characters) with up to `CHUNK_OVERLAP` (200)
   characters of the previous chunk's tail carried over. Written ourselves (about 40 lines). Config
   validation requires overlap < size.
3. **Reasoning:** Natural boundaries keep paragraphs and sentences together; per-page chunks give exact
   citations; no dependency needed. (Judgment)
4. **Alternatives:** Token-based chunking, semantic chunking, fixed-size windows, LangChain's
   `RecursiveCharacterTextSplitter`, whole-page chunks, cross-page chunks.
5. **Comparison:** Token-based matches model limits exactly but needs the tokenizer in this step.
   Semantic chunking can improve coherence but is slower and more complex. LangChain's splitter is
   equivalent but pulls in a large dependency. Cross-page chunks avoid cutting sentences at page breaks
   but lose a single page number.
6. **Why not:** Added complexity isn't justified before we've measured retrieval quality.
7. **Trade-offs:** Sentences that cross a page break are cut. Overlap is applied at piece boundaries, so
   an unbroken string longer than a chunk gets no overlap. 1000 and 200 are common starting values,
   **not tuned**. 1000 characters is roughly 250 tokens for English, which may be near the embedding
   model's input limit (assumption; to be checked in Phase 4).
8. **System impact:** Chunk size controls the number of vectors, the retrieval granularity, and how much
   context each chunk adds to the LLM prompt (cost). Changing it requires re-ingesting old documents.
9. **Reconsider if:** Retrieval misses answers that span chunks (increase size or overlap), chunks exceed
   the embedding model limit (reduce), or answers cite too much irrelevant text.
10. **Verification:** Unit tests: size limit, overlap present, no words lost, hard split, invalid config,
    page numbers preserved. Retrieval quality is **not** yet evaluated; a small evaluation comes in
    Phase 4.
11. **Interview Q:** *Why overlap?* Information near a boundary appears whole in at least one chunk.
    *What's the trade-off of bigger chunks?* More context per hit but vaguer embeddings and more prompt
    tokens.
12. **Status:** Implemented, provisional parameters (tests pending your run).

---

## D14. File storage: local disk, random names, per-user folders (Phase 3)

1. **Context:** Phase 3. Keep uploaded PDFs safely and make them removable.
2. **Decision:** `storage/uploads/<user_id>/<uuid4hex>.pdf`. The original filename is stored only in the
   database for display. Files are deleted on rejection and on document delete (database first, file
   last).
3. **Reasoning:** Using client filenames risks path traversal (`../../x`) and collisions; random names
   remove both. (Fact + judgment)
4. **Alternatives:** Store PDF bytes in the database; S3-compatible object storage; sanitized original
   filenames.
5. **Comparison:** Database blobs simplify backup but bloat SQLite. Object storage works across
   multiple instances and survives redeploys but adds cost, credentials and a network dependency.
6. **Why not:** Single instance and no extra cost now.
7. **Trade-offs:** Files are lost on hosts with ephemeral disks, and cannot be shared across
   replicas. A crash between database commit and file removal can leave an orphan file (harmless, not
   cleaned automatically).
8. **System impact:** Phase 7 needs a persistent volume (or object storage) for `storage/`.
9. **Reconsider if:** We deploy more than one instance or to a platform without persistent disk.
10. **Verification:** Test confirms a `../../evil.pdf` filename produces a random uuid file inside the
    upload dir; tests confirm cleanup after rejection and delete.
11. **Interview Q:** *Why not save with the client's filename?* Traversal and collisions.
12. **Status:** Implemented (tests pending your run).

---

## D15. Data model and ownership: `documents` + `chunks`, ownership in the query, 404 for others (Phase 3)

1. **Context:** Phase 3. Users must only reach their own documents, and chunks need metadata for
   retrieval.
2. **Decision:** `Document` (owner, display name, stored name, size, pages, chunk count, status) and
   `Chunk` (document, index, page, text) with ORM cascade delete. Every document query filters by
   `owner_id` inside the SQL. Another user's ID returns 404, not 403. Responses never expose `owner_id`
   or the stored filename. `status` exists now (always `ready`) so Phase 4 can add
   `processing`/`failed` without a schema change.
3. **Reasoning:** Putting the owner filter in the query means a forgotten `if` check can't leak data;
   404 doesn't confirm that an ID exists. (Judgment)
4. **Alternatives:** Fetch by ID then compare owner; 403 for other users' IDs; chunk text stored in files
   or only in the vector store.
5. **Comparison:** 403 is more "honest" but allows ID enumeration. Chunk text in files makes ownership,
   deletion and transactions harder.
6. **Why not:** Consistency and simplicity favor SQLite rows.
7. **Trade-offs:** ORM cascade loads all chunks on delete (fine at this scale). SQLite foreign key
   enforcement is off by default, so integrity relies on the ORM. `create_all` only adds new tables;
   later column changes need the database reset or Alembic (see D2).
8. **System impact:** Phase 4 maps vector positions to these chunk rows; Phase 5 filters retrieval by the
   same `owner_id`.
9. **Reconsider if:** Documents become shareable between users or teams (needs a permissions model), or
   we move to PostgreSQL (use real foreign-key cascades).
10. **Verification:** Tests: a second user gets 404 on get, chunks and delete, sees an empty list; the
    owner still has access; delete removes chunk rows.
11. **Interview Q:** *403 vs 404 for another user's resource?* 404 avoids revealing existence. *What
    is IDOR?* Accessing objects by guessed IDs; prevent by scoping every query to the authenticated
    user.
12. **Status:** Implemented (tests pending your run).

---

## D16. Synchronous extract-and-chunk inside the upload request (Phase 3)

1. **Context:** Phase 3. Decide whether ingestion needs a background job.
2. **Decision:** Extraction and chunking run inside the request (threadpool). The client gets the final
   result in the response. Embeddings are not part of this phase.
3. **Reasoning:** Extraction of a bounded PDF is fast (assumed, not yet measured), and the synchronous
   flow is far simpler (no queue, no job status). (Judgment)
4. **Alternatives:** FastAPI `BackgroundTasks`, Celery/RQ with Redis, a database-backed job table.
5. **Comparison:** `BackgroundTasks` runs in-process and loses work on a restart. Celery/RQ are
   durable but add Redis and a worker process.
6. **Why not:** No measured need yet. Embedding in Phase 4 is the likely trigger.
7. **Trade-offs:** A 300-page upload holds the request open until it is done; clients could time out.
8. **System impact:** If Phase 4 makes uploads slow, the `status` field lets us return immediately with
   `processing`.
9. **Reconsider if:** Upload latency exceeds a few seconds on typical files (measure it in Phase 4).
10. **Verification:** Not measured. Time an upload of your largest realistic PDF during manual testing.
11. **Interview Q:** *When would you move ingestion to a queue?* When processing is slow or must survive
    restarts or retries; then add job status and a durable worker.
12. **Status:** Implemented (latency unmeasured).

---

## D17. Ingestion testing: generated PDFs and temp storage (Phase 3)

1. **Context:** Phase 3. Tests must run anywhere without fixture files or touching real data.
2. **Decision:** PDFs are built in code with PyMuPDF. An autouse fixture redirects `storage_dir` to a pytest
   temp folder. Tests reuse the Phase 2 in-memory database fixtures. Chunker tests are pure unit tests.
3. **Reasoning:** No binary fixtures to maintain, no real-data pollution, and fast. (Judgment)
4. **Alternatives:** Committed sample PDFs; mocking PyMuPDF.
5. **Comparison:** Sample PDFs test realistic layouts but add binary files. Mocking would skip the real
   parser path.
6. **Why not:** Realistic-file quality is covered by your manual test, not unit tests.
7. **Trade-offs:** Generated PDFs are simple; real-world layouts and fonts are not exercised.
8. **System impact:** The same fixtures serve Phases 4 to 6.
9. **Reconsider if:** We hit extraction bugs on real PDFs: add a small committed sample as a regression
   test.
10. **Verification:** Run `pytest -v`.
11. **Interview Q:** *Why generate test PDFs?* Deterministic, tiny, self-contained tests.
12. **Status:** Implemented (pending your run).
**Update (Phase 3 testing):** On Windows, a corrupt PDF made `pymupdf.open(path)` leave a file handle
open, so cleanup failed with `PermissionError [WinError 32]`. Fix: read the bytes and open with
`pymupdf.open(stream=...)`, so no handle on the stored file exists. Trade-off: the whole PDF
(max 20 MB) is held in memory during extraction. Verification: the corrupt-file test passes after
the change (pending your run). Lesson: develop on Windows but deploy on Linux, so test file-handle
behaviour in Docker (Phase 7) as well.

### Measured (Phase 4), D18

all-MiniLM-L6-v2 on one 9-page PDF (50 chunks), 6 questions with
known pages: hit@1 = 3/6, hit@3 = 5/6. Top scores for correct pages: 0.29-0.55; off-topic questions:
0.06-0.22. Sample is tiny; some top-3 results were near-ties (0.529/0.525/0.524). Model remains
provisional. Alternative (bge-small) not yet tested.

### Measured (Phase 4), D21

MIN_SCORE provisionally 0.25: above the two off-topic scores (0.222,
0.06) and below every correct-page score seen (lowest 0.294). Margin is thin and the off-topic
questions were easy; plausible-but-unanswered questions are untested. The cutoff alone does not prevent
hallucination; Phase 5 prompt must handle insufficient evidence.

### Measured (Phase 4), D16/D22

9-page PDF, 72 chunks (CHUNK_SIZE=700): first upload after server
restart 6.76s (includes one-time model load), second upload 3.36s (warm), about 47 ms per chunk
on the author's laptop CPU. Timer covers embedding and index writing only. Extrapolation, not measured:
a 300-page PDF (~2,400 chunks) would take about 110s of embedding in one request. Decision: keep
synchronous for now; revisit background jobs if large PDFs are expected or request timeouts appear.
Note: the first request after each restart pays the model-load cost.

### Measured (Phase 4), Result

CHUNK_SIZE=1000 -> 7 of 50 chunks (14%) over the 256-token model limit
(longest 369). CHUNK_SIZE=700 / OVERLAP=150 -> 0 of 72 over the limit (longest 254, so the margin is
only 2 tokens). Cost: 44% more chunks for the same PDF. Still tested on one 9-page technical PDF; a
denser document could exceed the limit again, so scripts/check_chunk_lengths.py should be rerun for
new document types. Retrieval effect of the change: <paste hit@1/hit@3 from the 700-char run>.
Entry	Replace the status line with
D18	12. **Status:** Tested (plumbing, plus one real-model check); model choice provisional.
D19	12. **Status:** Tested.
D20	12. **Status:** Tested.
D22	12. **Status:** Tested; upload latency measured (see the Measured note).
D23	12. **Status:** Tested.
D24	12. **Status:** Implemented; live evaluation pending.
D25	12. **Status:** Tested with mocked HTTP; real provider behaviour pending live check. Retries planned in Phase 6.
D26	12. **Status:** Tested with a faked LLM; real citation behaviour pending live check.
D27	12. **Status:** Tested with a faked LLM; effectiveness unmeasured.
D28	12. **Status:** Implemented; live evaluation pending.

### Measured (Phase 5)

First live run on Groq `openai/gpt-oss-120b`: the model cited with full-width brackets
(`【4】`) despite the prompt asking for `[n]`, so the parser flagged a correct answer as ungrounded. Fixed by
accepting `【n】`/`【n†L..】` in the parser and requiring ASCII brackets in the prompt; covered by
`tests/test_rag_service.py`. Lesson: model output formats drift from instructions, so parse tolerantly and
log/inspect real outputs before trusting mocked tests alone.
### Measured (Phase 5), First Live Run

Groq `openai/gpt-oss-120b`, one 9-page PDF, 10 questions.
Off-topic (4): 4/4 refused with the standard message (retrieval gate vs model marker not distinguishable
from the output). Answerable (6): 5 answered with a valid citation, 1 refused (possible false refusal, under
investigation); expected page appeared in the cited pages for 3 of 6 (two of the others may reflect wrong
"expected page" labels; unverified). 2 of 5 grounded answers used full-width citation brackets despite the
prompt. Answer correctness has not been independently verified by the author. Near-topic unanswerable
questions: not yet tested. Conclusion: provisional.
---

## D29. Neighbor expansion: add the next chunk after the best matches (Phase 5.1)

1. **Context:** Phase 5 live evaluation. The question "which three specialist agent roles..." was refused:
`/search` returned chunk 45 (heading plus the first agent name, score 0.658) but not chunk 46 (all three
agent names), because the top-5 scores were nearly tied (0.62-0.66). The model got half the answer.
2. **Decision:** After retrieval, add the chunk with `chunk_index + 1` from the same document for each of the
best `CHAT_EXPAND_TOP` (default 3) matches, placed right after its parent in the prompt. Neighbors have
`score=None` and `is_neighbor=true` in the response; a neighbor that was itself retrieved keeps its score.
Context budget raised from 4,000 to 5,000 characters. The "no results, no LLM call" gate is unchanged
because it checks the retrieved results before expansion.
3. **Reasoning:** Answers cross chunk boundaries and similarity ranking is noisy; adjacent chunks overlap by
150 characters, so the continuation is cheap to fetch exactly. (Judgment, motivated by one observed failure)
4. **Alternatives:** Higher `top_k`; previous-chunk expansion as well; larger chunks; a reranker; hybrid
keyword + vector search; merging adjacent chunks into one excerpt.
5. **Comparison:** Higher `top_k` relies on luck that the right neighbor ranks and adds unrelated noise.
Larger chunks are blocked by the embedding model's 256-token limit (D13). Rerankers and hybrid search address
ranking quality but add models or complexity; no evidence yet that ranking is the main issue.
6. **Why not:** Neighbor expansion fixes the observed failure with a single indexed query and no new component.
7. **Trade-offs:** Up to 3 extra chunks (about 2,100 characters) per question: more prompt tokens and
free-tier quota. Neighbors overlap their parent by about 150 characters (duplicated text). Only forward
neighbors are added, so answers hiding before a match are not helped. A neighbor may sit on the next page, so
its citation reports that page. Cost and benefit were observed on one failing question, not measured broadly.
8. **System impact:** `/chat` only; `/search` is unchanged. Source objects gain `is_neighbor` and a nullable `score`.
9. **Reconsider if:** evaluation shows answers missing evidence located before matches (add previous
neighbors), prompt size or quota becomes a problem (reduce `CHAT_EXPAND_TOP`), or ranking noise persists
(try hybrid search or a reranker).
10. **Verification:** Unit tests of `with_neighbors` (added after a match, last chunk, already-retrieved
neighbor, only the best N expanded, disabled, page boundary) and an API test reproducing the failure shape
(only the first chunk retrieved; the model receives the second). Live result on the real PDF (re-run
2026-11-24): the p6 question now answered — `grounded=True, cited pages=[6]` — "The system architecture
includes three specialist agents that each sco… **Location Agent**, and the **Safety Agent**."
Full eval run: 6/6 answerable questions grounded with citations, 6/6 off-topic and near-topic questions
correctly refused, no 503 errors. Unit/API test run still to be reported by the author.
11. **Interview Q:** *Why can a RAG system fail even when the document contains the answer?* The answer may span
chunks, or similarity ranking may miss the chunk that holds it; context expansion, higher k, hybrid search or
reranking address this. *How did you find the cause?* Compared the retrieved chunks with the neighboring
ones to see where the answer actually sat.
12. **Status:** Implemented and live-verified (2026-11-24); unit/API tests pending author's run.
## D30. Retry temporary LLM failures automatically (Phase 6, F1)
            
1. **Context:** Phase 5 had no retries. A short Groq problem — a timeout, a brief
   connection failure, or a rate limit — went straight to the user as a 503/504
   error, even though trying again a second later usually works. A `/chat` 503
   seen during evaluation on 2026-11-20 later cleared on its own, showing that
   temporary failures really happen.
2. **Decision:** `llm_client.complete` now tries up to 3 times in total (1 first
   try + 2 retries), only for temporary failures: timeouts, connection failures,
   HTTP 429 and HTTP 5xx. It waits about 1 second, then 2 seconds (plus a small
   random extra), or the provider's own `Retry-After` wait if it is short
   (10 seconds or less). All tries together are capped at about 45 seconds.
   Wrong credentials (401/403), bad requests (other 4xx) and invalid responses
   are never retried.
3. **Reasoning:** Most provider failures are short-lived, so a couple of quick
   retries turn a visible error into a normal answer. Retrying a wrong key or a
   bad request can never succeed, so those fail immediately as before.
4. **Alternatives:** No retries (previous behaviour); retrying every error;
   many more retries; a background job that retries later.
5. **Comparison:** Retrying every error would waste time on failures that
   cannot fix themselves and would delay the real error message. Many retries
   would keep the user waiting too long. A background job adds infrastructure
   the project does not need for one short request.
6. **Why not:** Three tries with a 45-second cap is enough for a brief outage
   or rate limit, and no longer than a user will reasonably wait.
7. **Trade-offs:** A truly down provider now takes longer to report its error
   (up to about 45 seconds instead of one timeout). Retries use extra
   free-tier quota. The wait between tries is real time, so the old
   single-failure tests now take a few extra seconds.
8. **System impact:** Only `app/services/llm_client.py`. No route, schema or
   setting changed. The error types and messages users see are unchanged;
   `_client` now accepts an optional timeout so each try can use only the
   time left in the budget.
9. **Reconsider if:** evaluation shows retries hiding long outages (lower the
   budget), quota use becomes a problem (reduce retries), or the provider
   publishes different rate-limit guidance.
10. **Verification:** New tests in `tests/test_llm_retry.py` (success on first
    try, 429 then success, timeout then success, 500 three times gives
    LLMUnavailable after exactly 3 calls, 401 and 400 not retried). Existing
    tests in `tests/test_llm_client.py` updated in one place (the fake client
    factory accepts the new optional timeout argument). Full test run:
    all passed (author report, 2026-11-25).
11. **Interview Q:** *Why retry some errors and not others?* Retries only help
    when the failure can fix itself with time — timeouts, rate limits, server
    errors. A wrong key or a malformed request fails the same way every time,
    so retrying only adds delay. *Why cap the total time?* Without a budget,
    retries can multiply the wait; the user should get an answer or an honest
    error within a bounded time.
12. **Status:** Implemented and verified (2026-11-25); all tests pass.
13. F1 retries: done and tested 

## D31. In-memory usage limits on sensitive routes (Phase 6, F2)

1. **Context:** Before Phase 6, nothing stopped repeated use: a person could
   try to log in hundreds of times (guessing passwords), create accounts
   non-stop, or upload PDFs and ask questions without pause, using up the
   server and the free Groq quota.
2. **Decision:** Add a small in-memory counter (`app/core/rate_limit.py`).
   For each person it remembers the times they used a protected action in
   the last 60 seconds; if the list is full, the request is refused with
   HTTP 429 and a `Retry-After` header saying how many seconds to wait.
   Limits: register 5/minute and login 10/minute, counted by network
   address (IP), because there is no user account yet; upload 10/minute
   and chat 10/minute, counted by user id, so one user cannot use up
   another user's allowance. Counting is done with a sliding window
   (hits older than 60 seconds stop counting).
3. **Reasoning:** These four routes are the ones that can be misused or
   cost money/quota. Counting by IP before login and by user id after
   login matches what is known about the caller at each point.
4. **Alternatives:** A rate-limit library (e.g. slowapi); storing counts
   in the database; Redis; limits at a proxy/server level.
5. **Comparison:** A library or Redis adds a dependency and setup for a
   problem this small; database counts are slower and need cleanup of old
   rows. Proxy limits cannot count per user id easily. The chosen counter
   is about 100 lines, uses only the standard library, and is tested
   directly.
6. **Why not:** The simple counter covers the real risk for a single
   small server. Nothing in the measured use so far needs shared counts
   across several server copies.
7. **Trade-offs:** Counts live in memory only: restarting the server
   clears them, and if the app ever runs as several copies, each copy
   counts separately (limits become per-copy, not global). Counting by
   IP can group different people who share one network address (for
   example a college network) into one allowance for register/login.
8. **System impact:** New file `app/core/rate_limit.py`; one import and
   one decorator line added in `app/api/auth.py`, `app/api/documents.py`
   (upload route only) and `app/api/chat.py`. `app/main.py`, the database
   and all response shapes are unchanged. Tests reset the counter before
   each test so fast test runs from one fake address do not block each
   other.
9. **Reconsider if:** the app is deployed as more than one copy (move
   counts to a shared store), shared-IP blocking is reported by real
   users (raise the IP limits or count login by IP + email), or a proxy
   is added in front (review how the client address is obtained).
10. **Verification:** New tests in `tests/test_rate_limit.py`: hits allowed
    up to the limit then blocked, different keys counted separately, old
    hits stop counting after the window, and the IP and user dependencies
    raise 429 with a `Retry-After` header. Full test run: all passed
    (author report, 2026-11-26).
11. **Interview Q:** *Why count login by IP but chat by user id?* Before
    login there is no proven identity, so the network address is all the
    server has; after login the user id is exact and fairer. *What is the
    weakness of in-memory limits?* They reset on restart and are not
    shared between server copies — acceptable for one instance, wrong
    for a scaled deployment.
12. **Status:** Implemented and verified (2026-11-26); all tests pass.
13. F2 usage limits: done and tested (D31).
## D32. One diary for the whole app: request ids, request lines, safe 500 (Phase 6, F3)

1. **Context:** Before Phase 6, different files wrote messages in a temporary
   way (`logging.getLogger("uvicorn.error")` in the LLM client, documents and
   chat routes). There was no single style, no way to connect the lines that
   belong to one request, and an unexpected crash gave the user FastAPI's
   default error instead of a clean, safe reply.
2. **Decision:** Add one logging set-up (`app/core/logging_config.py`). Every
   part of the app writes under the name "app" with one format: time, level,
   module name, request id, message. Every request gets a short random id
   (kept in a context variable, so requests running at the same time never
   mix ids); the id is also returned in the `X-Request-ID` response header.
   A small middleware in `app/main.py` writes one line per request - method,
   path (without query string), status code and time taken - and turns an
   unexpected crash into a logged error plus a plain 500 reply
   ("Internal server error"). A new setting `LOG_LEVEL` (default INFO)
   controls how detailed the diary is. The temporary `uvicorn.error`
   loggers in the LLM client, documents and chat routes were renamed to
   `app.llm_client`, `app.documents` and `app.chat`.
3. **Reasoning:** When something goes wrong, the first need is to find what
   happened, in order. One diary, one style and one id per request makes
   that a simple search instead of guesswork. A safe 500 reply tells the
   user the truth (something broke) without showing internal details.
4. **Alternatives:** Keep using the uvicorn logger everywhere; a logging
   library or a log service (e.g. sending logs to an outside platform);
   writing logs to a file instead of the console.
5. **Comparison:** The uvicorn logger belongs to the server, not the app,
   and was always marked temporary. An outside service adds cost, setup
   and a new place where private data could leak. Files need rotation
   and cleanup; the console output is captured by whatever runs the app
   (terminal now, the platform later in Phase 7).
6. **Why not:** Python's own logging is enough at this size. The rules that
   matter - one format, request ids, no private data - are about what is
   written, not about which tool writes it.
7. **Trade-offs:** The diary is only as safe as what people write in it:
   the rule "never log questions, passwords, tokens, keys or document
   text" is a discipline, helped by design (the request line uses only
   method, path, status and time) and by a test, but a future careless
   log line could still break it. Request ids are random and short, so
   they identify a request inside the diary, not a user. Console logs are
   lost if nobody captures them.
8. **System impact:** New file `app/core/logging_config.py`; `app/main.py`
   gains the set-up call and the request middleware; one setting added
   (`LOG_LEVEL`); logger name changed in three files. No route, response
   shape (apart from the added `X-Request-ID` header and the plain 500
   body) or database change.
9. **Reconsider if:** the app is deployed somewhere with its own log
   collection (match its format, possibly JSON), several copies run at
   once (ids may need the copy's name added), or a real incident shows a
   missing piece of information that should be logged.
10. **Verification:** New tests in `tests/test_logging.py`: request ids are
    made and change between requests; every response carries an
    `X-Request-ID` header; a request line is written for a refused `/chat`
    call and a secret question text does not appear in the diary; an
    unexpected crash returns the plain 500 body with no internal detail
    in the reply. Full test run: all passed (author report, 2026-11-26).
11. **Interview Q:** *Why give every request an id?* So all the lines from
    one request can be found together, and a user reporting a problem can
    quote the id from the response header. *Why not log the question to
    debug chat problems?* Questions are the user's private content; counts,
    timing and status codes debug almost everything without keeping
    private text in a second place.
12. **Status:** Implemented and verified (2026-11-26); all tests pass.

F3 logging: done and tested (D32).
## D33. Full-flow tests: the whole user journey in one suite (Phase 6, F4)

1. **Context:** Before Phase 6, the tests checked one small part at a time:
   auth alone, chunking alone, search alone, chat with a fake LLM alone.
   Nothing checked that the parts work together the way a real user uses
   them, so a break between two parts (for example upload saving a
   document that search cannot read) could pass every test and still
   fail for a user.
2. **Decision:** Add one integration suite (`tests/test_integration.py`)
   that walks the whole journey through the real HTTP routes: register,
   duplicate register refused, wrong password refused, login, /auth/me,
   upload a generated one-page PDF, list, get, read chunks, /search,
   /chat, delete, and confirm the document is gone. The same suite covers
   the failure paths that matter most: another user's document is
   invisible (404 on get, /search and /chat), a non-PDF upload is refused
   (415), /chat and /search behave sensibly with no documents, an
   off-topic question is refused without calling the LLM at all, and a
   missing index file makes the document skipped (reported in
   skipped_document_ids) instead of crashing. /health and /ready are
   checked in the same suite. The tests use the existing conftest
   fixtures - fake bag-of-words embeddings, a blanked LLM key, temp
   storage and a fresh in-memory database - and fake the LLM only where
   an answer is needed, replying with a fixed cited answer.
3. **Reasoning:** The journey is what the user experiences; testing it
   end to end catches wiring mistakes that part-by-part tests cannot.
   The failure paths chosen are the ones that protect people: ownership
   isolation, refusing files the app cannot read, refusing to guess
   without evidence, and surviving a lost index file.
4. **Alternatives:** Testing only through the real server with the real
   embedding model and real LLM; many more small tests instead; a
   separate end-to-end tool (browser or script) outside pytest.
5. **Comparison:** The real model and real LLM would make the tests slow,
   dependent on the network and Groq's free tier, and sometimes failing
   for reasons outside the app - the live behaviour is already checked
   separately by the eval scripts. More small tests would still miss
   breaks between parts. An outside tool adds setup for no extra
   protection at this size.
6. **Why not:** One pytest suite with the existing fakes runs fast, runs
   anywhere, and fails only when the app itself is wrong.
7. **Trade-offs:** Fake embeddings test the plumbing, not real search
   quality - a question and a chunk score by shared words, not meaning.
   The fake LLM means the journey test proves the chat wiring, not the
   model's answers; real answer quality stays with the live eval. The
   generated PDF is simple text, so layout-heavy PDFs are not covered.
8. **System impact:** Tests only. No app code changed. (One leftover from
   F3 was cleaned in the same step: the search route's logger renamed
   from the temporary `uvicorn.error` to `app.search`.)
9. **Reconsider if:** a bug appears that only the real model or real LLM
   triggers (add one marked slow/live journey test), the app gains a
   frontend (add browser-level tests then), or the suite becomes slow
   enough that people stop running it.
10. **Verification:** `tests/test_integration.py`: 8 tests covering the
    full journey, cross-user invisibility, non-PDF refusal, no-document
    behaviour for /chat and /search, off-topic refusal with the LLM
    provably not called, missing-index skipping in both /search and
    /chat, and /health plus /ready. Full test run: all passed
    (author report, 2026-11-27).
11. **Interview Q:** *Why test the journey if every part already has
    tests?* Because parts can each be correct and still disagree - a
    field name, a file name, an id - and only a test that crosses the
    parts sees the disagreement. *Why fake the embeddings and the LLM?*
    So the test is fast, free and fails only for the app's own mistakes;
    quality of the real models is measured separately by the eval
    scripts, which is a different question.
12. **Status:** Implemented and verified (2026-11-27); all tests pass.

F4 full-flow tests: done and tested (D33).

## D34. PDF page limit lowered from 300 to 150 (Phase 6, F5)

1. **Context:** Uploads are processed in one request: the app reads every
   page, cuts it into chunks and embeds every chunk before replying.
   Measured earlier: about 47 ms per chunk and about 8 chunks per page,
   so a 300-page PDF means roughly 110 seconds of embedding in a single
   request (extrapolated from the measurement, not measured directly).
   The user waits the whole time with no progress shown.
2. **Decision:** Lower the default of MAX_PDF_PAGES from 300 to 150 in
   app/core/config.py. Nothing else changes: a PDF over the limit is
   refused with the same 422 error as before, only sooner in effect.
   Any MAX_PDF_PAGES line in .env must be removed or set to 150, because
   the .env value wins over the code default.
3. **Reasoning:** 150 pages is still a large document - far bigger than
   the reports, papers and notes this app is meant for - while keeping
   the worst-case wait to roughly half. The limit trades a rare case
   (a person with a 200-page PDF) for a guarantee that no single upload
   can hold a request for about two minutes.
4. **Alternatives:** Keep 300; lower further (e.g. 50); process uploads
   in the background and tell the user when the document is ready.
5. **Comparison:** Keeping 300 keeps the long wait. A 50-page limit would
   refuse documents this app should reasonably accept. Background
   processing is the real long-term answer for big files, but it adds a
   job system, a processing state and new failure handling - a much
   bigger change, not justified by any measured need so far (see D16).
6. **Why not:** One number change gives most of the benefit today. If big
   documents become a real use, background processing can be decided
   then, with evidence.
7. **Trade-offs:** People with PDFs between 151 and 300 pages can no
   longer upload them; they must split the PDF first. The 150 figure is
   based on an extrapolation from a 9-page document, so the true
   worst-case time at 150 pages is approximate, not measured.
8. **System impact:** One default value in app/core/config.py, plus the
   matching value in .env.example. No code logic, route or response
   changes.
9. **Reconsider if:** users actually bring PDFs over 150 pages (measure
   the real processing time, then choose background processing or a
   higher limit), or embedding gets much faster (a better model or
   hardware), making a higher limit cheap again.
10. **Verification:** New tests in tests/test_page_limit.py: the code
    default is 150; a PDF over a (test-sized) limit is refused with 422;
    a PDF exactly at the limit is accepted with the right page count.
    All 3 tests passed (author report, 2026-11-27).
11. **Interview Q:** *Why not just process big files in the background?*
    It is the better design at scale, but it adds moving parts - a queue,
    a status the user must check, cleanup of half-finished jobs. With no
    evidence that users have big files, a simple limit is the honest
    trade. *How was 150 chosen?* From the measured per-chunk embedding
    time, keeping the worst single-request wait to about a minute.
12. **Status:** Implemented and verified (2026-11-27); page-limit tests pass.

F5 page limit: done and tested (D34). Phase 6 complete: F1-F5 done and tested (D30-D34).
## D35. Pin the exact library versions (Phase 7, step 1)

1. **Context:** Before Phase 7, requirements.txt listed only library
   names, with no versions. A fresh install on a server could download
   newer versions than the ones tested on the author's computer, so the
   online app could behave differently - or break - while the code is
   exactly the same.
2. **Decision:** Pin the 15 main libraries to the exact versions
   installed and tested on the author's machine (taken from
   `pip freeze`): fastapi 0.143.2, uvicorn[standard] 0.54.0,
   SQLAlchemy 2.1.4, pydantic-settings 2.16.0, python-multipart 0.0.32,
   pwdlib[argon2] 0.3.1, PyJWT 2.15.1, pymupdf 1.28.2, numpy 2.5.4,
   httpx 0.28.1, email-validator 2.3.0, sentence-transformers 6.1.0,
   faiss-cpu 1.15.1, pytest 9.1.1, httpx2 2.14.0 (the last two are for
   tests). The requirements file is named requirements.txt, the name
   Docker and hosting platforms look for. Helper libraries that the
   main ones bring with them (torch, transformers, starlette and so on)
   are not listed; pip installs the versions the main libraries ask
   for. The full `pip freeze` output was kept only as a personal record
   (freeze.txt), not as an install file.
3. **Reasoning:** The versions that passed all the tests are known to
   work together. Pinning the main libraries makes a fresh install -
   in Docker or on a platform - rebuild that same tested set instead
   of gambling on whatever is newest that day.
4. **Alternatives:** No versions (previous behaviour); pin every line
   of the freeze output (about 75 libraries); a lock-file tool
   (e.g. pip-tools or uv).
5. **Comparison:** No versions is how silent breakage happens. Pinning
   all 75 lines copies one computer's exact state, including things the
   project never asked for directly, and can fail on a different system
   (the server is Linux, the author's computer is Windows). A lock-file
   tool is the stricter long-term answer but adds a new tool and a new
   step to learn for the same protection at this size.
6. **Why not:** Pinning the main libraries is the smallest change that
   makes installs repeatable, and it stays readable - a person can see
   the project's real dependencies at a glance.
7. **Trade-offs:** Helper libraries are still chosen by pip at install
   time, so two installs far apart in time may get slightly different
   helper versions. Upgrading a library is now a deliberate act: edit
   the version, run the tests, then keep or revert.
8. **System impact:** requirements.txt only. No code changed.
   Installing from the pinned file on the author's machine reported
   the versions already present, as expected - the step was a check
   that the file is correct and complete before Docker used it.
9. **Reconsider if:** a helper-library change ever breaks the app
   (then pin that helper too, or move to a full lock file), or the
   project is handed to a team, where a lock file becomes worth its
   extra tooling.
10. **Verification:** `pip install -r requirements.txt` completed with
    the pinned versions, and the full test suite passed afterwards:
    132 passed, 1 skipped (the slow real-model test, skipped by
    design) in 27.7 seconds (author report, 2026-11-27).
11. **Interview Q:** *Why pin versions at all?* Because "install
    fastapi" means a different program this month and next month;
    pinning records the exact set that was tested, so a build is
    repeatable. *Why not pin everything from pip freeze?* That list is
    one machine's full state, including indirect and system-specific
    packages; the requirements file should state what the project
    depends on directly, and let pip resolve the rest.
12. **Status:** Implemented and verified (2026-11-27); all tests pass.

Phase 7 step 1 pinned requirements: done and tested (D35).
## PDF Document Summaries

- Added a nullable `summary` TEXT column to the `Document` model.
- Document summaries are generated during PDF upload using the sampled document chunks.
- `summary` is optional; failed or unavailable summary generation stores `NULL`.
- Existing databases do not need to recreate the column if `ALTER TABLE` reports `duplicate column name: summary`.
- `Base.metadata.create_all()` may have already created the column after the updated model was loaded.
- `summary` is exposed by `DocumentRead` and may be included in future document UI views.
## D37 — Web UI served directly by FastAPI

Context: The project was API-only. The only way to use it was Swagger at /docs, which is fine for testing but poor for showing the project to anyone. On 2026-11-30 the scope was changed: the app gains a proper web page that anyone can open and use.

Decision: Build the frontend as plain static files in app/static/ (index.html + app.js, TailwindCSS via CDN, plain JavaScript, no build step) and serve them from FastAPI itself: GET / returns index.html and /static serves the files. Features: register/login modal, drag-and-drop PDF upload with a progress bar, document library with click-to-select and delete, a chat tab whose answers carry clickable page tags that open the exact excerpt text, and a semantic search tab. The UI uses only the existing API endpoints; no backend endpoint was added or changed for it.

Reasoning: One service does everything, so the same Render URL serves the page and the API with zero extra hosting or setup. Docker already copies the whole app folder, so the Dockerfile needed no change.

Alternatives considered: (a) A separate React frontend hosted on Vercel. (b) Server-side page templates (Jinja2) rendered by FastAPI.

Comparison: React gives a richer toolbox but adds a second deployment, a build pipeline, and cross-site settings to keep in sync. Templates avoid a second deployment but mix page rendering into the API and make an interactive chat page harder to build.

Why not the alternatives: At this size the plain static UI gives the same user experience with far less to deploy and maintain. Nothing about the API had to change to support it.

Trade-offs: TailwindCSS from a CDN needs internet access and is not the smaller production build. The login token is kept in localStorage, which is simple but less protected than an httpOnly cookie. There are no automated frontend tests; the UI is verified by hand.

System impact: app/main.py gained a root route returning index.html and a /static mount. An old welcome-JSON root route had to be removed, because FastAPI uses the first matching route. No API, schema, or database changes.

Reconsider if: The UI grows to several pages or complex state (then a real frontend framework earns its cost), or a security review requires the token to move into an httpOnly cookie.

Verification: Tested by hand locally on 2026-11-30 and 2026-12-01: the page loads at /, register and login work and the login survives a refresh, logout works, upload shows progress and the document appears in the library, select and delete work, chat answers with clickable page tags that reveal the exact page text, and questions outside the PDF are refused.

Interview Q: "Why serve the frontend from FastAPI instead of building a separate React app?" Answer: the API was already a complete product on its own; serving static files from the same service keeps deployment to one URL and one container, and the UI needs no features that would justify a build pipeline. If the UI outgrows that, the API boundary is already clean, so a separate frontend can be added later without backend changes.

Status: Done and tested.
Web UI (frontend): done and tested (D37).
## D38 — Document summaries generated at upload and used by chat

Context: Chat could only answer when the answer sat inside the few excerpts it retrieved. Broad questions such as "What is this PDF about?" were refused even though the document clearly covers them, because no single excerpt states a whole-document answer. The user asked for the app to summarise PDFs and answer questions around the whole document, not only exact lines in it.

Decision: When a PDF is uploaded, generate a short summary (5 to 8 sentences) from up to 12 chunks sampled evenly across the document (maximum 6,000 characters) with one LLM call, in a new service, app/services/summarizer.py, and store it in a new nullable summary TEXT column on Document. Chat also sends the summaries of the documents in scope (up to 3,000 characters total) to the LLM as an unnumbered <overview> block next to the numbered <context> excerpts. The system prompt tells the model to use overviews for general questions and excerpts, with citations, for specific facts. If no excerpt matches but an overview exists, chat now asks the LLM instead of refusing at once, and such answers carry the note "Answered from the document summary, so there is no single page to cite." The summary is exposed through DocumentRead so the UI can show it.

Reasoning: A summary is written once per document and reused by every question, so broad questions become answerable without sending large parts of the PDF to the LLM on every chat call. Keeping excerpts as the only citable source preserves the grounding rule: specific facts still need a page citation, and summary-based answers are honestly labelled as having no single page.

Alternatives considered: (a) Send many more chunks, or the whole document, on every chat call. (b) Detect broad questions with keywords and route them differently. (c) Summarise at upload and reuse the summary (chosen).

Comparison: Option (a) pays the large-input cost on every question and still hits context limits on long PDFs. Option (b) adds a guessing layer that misroutes questions. Option (c) pays one extra LLM call per upload and a small fixed addition per chat call.

Why not the alternatives: Cost and reliability. Retrieval plus a short overview covers both question types with the machinery already in place, and no fragile question classifier is needed.

Trade-offs: Upload takes longer because of the extra LLM call. A summary is a compressed view, so fine detail still depends on excerpt retrieval. Documents uploaded before this change have a NULL summary and must be re-uploaded to get one. If summary generation fails, the upload still succeeds with a NULL summary.

System impact: One nullable column added to the documents table (existing databases need a one-time ALTER TABLE, or the column appears when tables are created). app/api/documents.py calls the summariser after indexing, before commit. rag_service's prompt and build_messages changed (overviews are an optional input; existing behaviour without them is unchanged). app/api/chat.py's refusal path changed only when an overview exists. No new endpoints.

Reconsider if: Summaries prove too shallow for the broad questions users actually ask (then sample more chunks or summarise section by section), or upload time becomes a problem (then generate the summary after the upload completes instead of during it).

Verification: Tested locally on 2026-12-01: a new upload produced a non-null summary, visible through GET /documents. The first chat test still refused, and the cause was found to be the old pre-summary upload whose summary was NULL; after re-uploading the same PDF, "What is this PDF about?" answered from the summary.

Interview Q: "Why generate the summary at upload time instead of when a broad question is asked?" Answer: upload happens once and questions happen many times, so paying the summarising cost once and reusing it is cheaper and faster; it also keeps every chat call small and predictable.

Status: Done and tested.
PDF summaries: done and tested (D38).
## D39 — Summary shown in the document library behind a Summary button

Context: D38 made each document's summary available through the API, but the website did not show it anywhere. The first design showed the summary automatically inside a document's card whenever the document was selected for chat; the user asked instead for a button named "Summary" that is pressed to view it.

Decision: Every document card in the library now has a Summary button. Pressing it opens the summary text inside the card; pressing it again closes it. The button works whether or not the document is selected for chat, and pressing it does not change the chat selection. If the document has no summary (uploaded before D38), the opened area says so and tells the user to re-upload the PDF to create one.

Reasoning: A button keeps the library list short and scannable when summaries are long, and separates "read the summary" from "select this document for chat", which are two different intentions.

Alternatives considered: (a) Show the summary automatically when a document is selected (the first design). (b) A separate summary page or popup window.

Comparison: Option (a) mixes two actions into one click and pushes other documents down the list. Option (b) adds a new view to build and navigate for one block of text. The toggle button keeps everything on the one page the user already understands.

Why not the alternatives: Extra navigation and mixed-up clicks cost more than they give at this size of UI.

Trade-offs: The summary is one extra click away instead of visible at once. Very long summaries still stretch the card while open; the stored summary is already capped at 1,500 characters, so this stays bounded.

System impact: Frontend only, in app/static/app.js (renderDocuments). No API, schema, or database change; it uses the summary field DocumentRead already exposes.

Reconsider if: Users start comparing summaries across documents (then a side-by-side or always-visible layout would serve better).

Verification: Checked by hand in the browser on 2026-12-01: the Summary button appears on each document card, opens the saved summary, closes on a second press, and shows the re-upload note for a document whose summary is NULL.

Interview Q: "Why hide the summary behind a button instead of showing it directly?" Answer: the library is a list first; summaries are long text that most visits do not need, so they stay one deliberate click away without disturbing selection or scanning.

Status: Done and tested.
Summary button in document library: done and tested (D39).

## D40 — Render Python deployment (`render.yaml`), CPU-only PyTorch, and CORS

Context: After containerizing the backend, the app needed a live public deployment on Render's free tier without hitting build timeouts, 512 MB memory pressure, or cross-origin browser blocks. Blueprint deploys on Render also require billing verification on some accounts, whereas manual Web Service setup uses the same Python build and start commands directly.

Decision: Add render.yaml (defining the web service buildCommand, startCommand, healthCheckPath: /health, autoDeploy: true, and environment variables) and runtime.txt (pinning python-3.12.6). In the Render build command, install torch explicitly from https://download.pytorch.org/whl/cpu before pip install -r requirements.txt so sentence-transformers does not pull full CUDA GPU wheels. Also add FastAPI CORSMiddleware in app/main.py allowing cross-origin requests and exposing the X-Request-ID header, and document both Render (https://adkmypdf.onrender.com) and Docker setup in README.md.

Reasoning: Default PyTorch wheels bundle large CUDA libraries meant for NVIDIA GPUs, which are absent on Render free instances and bloat build time and slug size. Installing CPU-only PyTorch first keeps the dependency footprint small enough to build and boot within free-tier constraints, while runtime.txt ensures the server matches local Python 3.12.6 behaviour.

Alternatives considered: (a) Deploying solely via Dockerfile with default pip install -r requirements.txt. (b) Using an external managed embedding API instead of local sentence-transformers + torch.

Comparison: Option (a) downloads GPU-enabled torch unless overridden in the Dockerfile and takes longer on free builders. Option (b) shrinks the image further but removes zero-billing local embeddings and introduces a second external API failure point.

Why not the alternatives: Keeping local embeddings preserves zero API cost per query and matches the architecture tested throughout Phases 4–7; overriding just the torch index URL solves the size problem without rewriting app/services/embeddings.py.

Trade-offs: Render's free tier spins down after inactivity (cold start on the first request while loading all-MiniLM-L6-v2 into RAM) and uses ephemeral local disk, so SQLite and uploaded files reset on new deploys. CORSMiddleware currently uses allow_origins=["*"] alongside Bearer token auth rather than a locked-down origin list.

System impact: Added render.yaml and runtime.txt; updated app/main.py with CORSMiddleware; updated README.md with live Render URL (https://adkmypdf.onrender.com), Features, Security, Project Structure, Deployment, and Contributing sections.

Reconsider if: Traffic grows past a single instance or data persistence across deploys becomes required (then move metadata to managed PostgreSQL, PDFs/indexes to object storage, and tighten allow_origins to the production domain).

Verification: Live deployment verified at https://adkmypdf.onrender.com/ and https://adkmypdf.onrender.com/health returning HTTP 200 OK; full pytest suite continues to pass (132 passed, 1 skipped).

Interview Q: "Why install PyTorch from the CPU wheel index in Render's build command?" Answer: sentence-transformers depends on torch, whose default PyPI wheel includes hundreds of megabytes of CUDA GPU binaries unused on CPU cloud instances; fetching the CPU-only wheel cuts build size and avoids free-tier timeouts while keeping local embeddings intact.

Status: Done and deployed (D40).

## D41 — Editorial landing view, cleaned hero artwork, and unified workspace theme

Context: The initial UI dropped visitors directly into a generic indigo-themed dashboard, and the user supplied an editorial watercolor illustration as the desired visual identity. Early iterations still had two issues: (1) the original illustration contained pre-baked newsletter text and an email capsule that left a blurry white rectangle after naive TELEA inpainting, and (2) the post-launch workspace panels used bright white cards and non-standard Tailwind opacity modifiers (/76, /68, /88, /86) that Tailwind v3 ignored, leaving text transparent over dark background hair.

Decision: Split the single HTML entry into a landing view (#landingView) and a workspace view (#appWorkspace) toggled by showApp() and showLanding() over one continuous background (app/static/hero-bg.jpg?v=3). Clean the artwork from the original source using exact mask bounds, radial sage sky + grain reconstruction, and 7x7 exemplar patch texture synthesis (plus a ?v=3 cache buster). Set the AskMyPdf top-left brand in condensed Gondens-style display type (Antonio / Big Shoulders Display / Bebas Neue), the middle hero section in serif typography, and unify the workspace header, frosted glass panels, 3D folder, inputs, tabs, and chat/search surfaces around valid Tailwind opacity steps (/75, /80, /85, /90) in the sage (#dbe3d8), forest-green (#2d4c3e), and copper-terracotta (#a74d39) palette.

Reasoning: Using one shared visual canvas with valid frosted sage-parchment panels makes the transition from landing to workspace feel cohesive while preserving >=4.5:1 text contrast over the artwork. Exemplar patch synthesis copies real watercolor curls rather than smearing bright border pixels across the hair.

Alternatives considered: (a) Cropping off the top half of the hero image or blurring the entire workspace behind an 85% opaque veil. (b) Replacing the illustration with a flat CSS gradient.

Comparison: Cropping loses the editorial composition, and an 85% full-screen veil hid the artwork completely in the workspace. Keeping the cleaned illustration behind translucent /80 glass panels preserves the atmosphere while keeping controls legible.

Why not the alternatives: The user explicitly wanted the editorial illustration on the landing page and blended cleanly behind the upload, chat, and search workspace.

Trade-offs: Exemplar-reconstructed areas inside the hair crown are synthetic texture rather than original brush strokes, and Tailwind CDN still requires internet access at page load. Query-string cache busting (?v=3) must be bumped manually if hero-bg.jpg changes again.

System impact: Static frontend assets only (app/static/hero-bg.jpg, app/static/index.html, app/static/app.js). Zero backend API or database changes.

Reconsider if: A bespoke SVG or high-resolution unlabelled source illustration replaces hero-bg.jpg, or the frontend moves to a compiled Tailwind build step with content-hashed asset filenames.

Verification: Inspected app/static/hero-bg.jpg directly (no blurry bar or leftover text), verified valid Tailwind opacity classes across app/static/, and verified HTTP 200 on /, /static/app.js, and /static/hero-bg.jpg via FastAPI TestClient.

Interview Q: "Why did your frosted glass cards look transparent in Tailwind v3?" Answer: Tailwind v3 only generates opacity modifiers in multiples of 5 unless bracketed (like /[0.76]); using /76 caused Tailwind to drop the background utility completely, so switching to standard /80 and /90 steps restored the frosted surface immediately.

Status: Done and verified (D41).

## D42 — Scoped Uiverse.io interactive components with preserved attribution

Context: Standard browser form controls, spinners, and plain buttons felt flat against the editorial theme. The user selected seven community HTML/CSS/Tailwind components from Uiverse.io to elevate loading, inputs, buttons, uploads, document badges, deletion, and the landing CTA.

Decision: Integrate all seven elements into app/static/index.html and app/static/app.js—quiet-duck-78 (Launch App button), grumpy-turtle-41 (bouncing-circle loader), ordinary-impala-4 (3D tactile inputs), smart-emu-83 (expanding delete pill), giant-deer-25 (letter-sliding action buttons), tame-sloth-39 (inset document name badges), and mighty-pig-13 (3D perspective folder dropzone, scaled compactly to fit the sidebar). Scope every CSS selector under .uiverse-* classes to prevent collisions, adapt colors to the sage/forest/terracotta palette, and retain each author's MIT License credit comment intact.

Reasoning: Scoping prevents generic Uiverse rules (like bare button or .input) from breaking unrelated layout elements, while keeping each component's animation mechanics and MIT attribution preserves visual craft and licensing compliance.

Alternatives considered: (a) Importing a third-party UI component library (e.g., DaisyUI or Radix/shadcn via React). (b) Hand-coding minimal flat controls from scratch.

Comparison: Adopting a React component library would violate D37's no-build static architecture; flat controls would miss the tactile micro-interactions requested by the user.

Why not the alternatives: Scoped CSS snippets fit directly inside index.html with zero build tooling or bundle overhead.

Trade-offs: Hand-authored button letter spans (span-mother / span-mother2) must be kept in sync when button labels change, and custom CSS increases index.html length slightly (~400 lines of styles).

System impact: app/static/index.html and app/static/app.js only. All element IDs and event hooks used by app logic remain unchanged.

Reconsider if: The frontend migrates to a component framework where reusable Button/Input primitives can wrap the letter-span and Uiverse markup automatically.

Verification: Verified visual classes, hover/focus states, upload dropzone click/drag-and-drop triggers, loader insertion during /chat and /search, and all 132 backend tests passing.

Interview Q: "How do you safely embed third-party CSS snippets without breaking existing UI?" Answer: Namespace every generic selector under a scoped prefix (.uiverse-*), adapt dimensions and palette tokens to the host layout, verify touch/reduced-motion fallbacks, and keep the original MIT license comments alongside the adapted CSS.

Status: Done and verified (D42).

## D43 — Privacy-focused header and non-blocking inline delete confirmation

Context: After login, the workspace header initially displayed the user's email address in plain text, and clicking delete on a PDF triggered a blocking browser window.confirm() dialog. The user asked to hide their email on the site, and UI review flagged native confirm() alerts as jarring and thread-blocking.

Decision: Keep #userEmail hidden and empty in setLoggedIn() and setLoggedOut() in app/static/app.js so no email address is rendered in the header after authentication. Replace window.confirm("Delete this document?") with an inline confirmation strip ([data-confirm-box]) inside the document card showing "Delete permanently?" alongside Cancel and Delete buttons, disabling the confirm button while the DELETE /documents/{id} request is in flight.

Reasoning: Hiding the email keeps screenshots and screen-shares private without altering JWT authentication or /auth/me. Inline confirmation keeps focus inside the document card the user just clicked, avoids blocking modal browser popups, and gives clear feedback while deletion runs.

Alternatives considered: (a) Showing a truncated username prefix before @. (b) Creating a separate full-screen delete confirmation modal.

Comparison: Any part of the email still exposes account identity on screen; a separate full-screen modal adds extra overlay focus management for a single-item card action.

Why not the alternatives: Keeping the header clean with just the Logout button matches the user's explicit request, and an inline card confirmation stays lightweight and localized.

Trade-offs: Users who manage multiple accounts cannot visually verify which email is currently signed in from the navbar; accidental clicks on the delete icon take two steps (icon click, then Confirm Delete) instead of one.

System impact: app/static/app.js and app/static/index.html only (#userEmail hidden; inline confirm DOM added inside renderDocuments()). Backend /auth/me and DELETE /documents/{id} unchanged.

Reconsider if: Multi-account switching is added later (then an explicit account-menu popover can reveal the email only when opened).

Verification: Checked setLoggedIn/setLoggedOut in app/static/app.js and inline delete flow handlers; verified backend delete endpoints via tests/test_documents.py.

Status: Done and verified (D43).

## D44 — Responsive craft, accessibility, onboarding, and motion polish

Context: A technical and visual audit of the static UI against design-engineering checklists (pbakaus/impeccable, emilkowalski/skills, leonxlnx/taste-skill) uncovered several rough edges: the sidebar and chat panel stayed side-by-side on narrow viewports, modal inputs lacked visible <label> tags and used sub-16px text (triggering iOS focus zoom), secondary labels had low contrast (<4.5:1), the chat area was blank before the first message, and modal/tab transitions lacked smooth easing and reduced-motion fallbacks.

Decision: Refine app/static/index.html and app/static/app.js with concrete craft upgrades:
- Responsive layout: switch workspace <main> to flex-col lg:flex-row, modal width to w-[min(24rem,calc(100vw-2rem))], and input font size to 1rem (16px).
- Accessibility & semantics: add skip-to-content link, visible <label for> labels on auth forms, aria-selected / role="tablist" / role="dialog" / aria-live attributes, Escape + backdrop modal dismissal, keyboard Enter/Space support on #dropZone, and hue-tinted #44554b / #2f3d35 secondary text for >=4.5:1 contrast.
- Typography & iconography: add CSS custom properties, 6-stop eased scrims (.hero-scrim, .workspace-scrim), themed ::selection / caret-color / custom scrollbars, inline stroke SVG icons (docIconSvg, copyIconSvg, checkIconSvg) replacing Unicode emojis, max-w-[65ch] reading measure on answers, and tabular-nums on counts and match percentages.
- Onboarding & motion: render a context-aware empty state (#chatEmptyState) with 3 clickable starter prompts, add a Copy button on assistant answers that swaps to a checkmark for 1.8s, animate Chat/Search tab switches via a compositor-only translateX(.tab-indicator), scale modals cleanly from 0.96, add :active { transform: scale(0.97) } press feedback gated behind fine-pointer hover queries, and honor @media (prefers-reduced-motion: reduce).

Reasoning: Small craft and accessibility details compound into an interface that works reliably on phones, keyboards, and screen readers while keeping animations smooth on the compositor without relying on heavy JS animation libraries.

Alternatives considered: (a) Adding external libraries like Motion/Framer Motion or Lucide icons via CDN. (b) Leaving the desktop-first layout as-is.

Comparison: Extra CDN scripts increase network dependency and complexity for a two-file vanilla JS UI; leaving fixed w-80 sidebars breaks the workspace completely on mobile viewports.

Why not the alternatives: Inline SVGs and CSS variables/transitions deliver fast, zero-dependency polish with zero build steps.

Trade-offs: More CSS rules and DOM template strings live inside index.html and app.js without a compiler or automated browser-UI test runner; responsive and interactive checks rely on manual/scripted checks rather than Playwright CI.

System impact: Frontend files app/static/index.html and app/static/app.js only.

Reconsider if: Interactive complexity grows to warrant a component test suite (e.g., Playwright E2E checks in CI) or bundled CSS/JS.

Status: Done and verified locally (D44).
Summary of UI, deployment, and craft refinements: done and tested (D40-D44).

## D45 — Feature-led README positioning, grounded capability documentation, and repo hygiene

Context: Following the full-stack UI, upload-time summarization, and Render deployment milestones (D37–D44), the repository's `README.md` Features section was overly dense and framed around internal module names rather than user-facing capabilities. At the same time, reviewing the project alongside external RAG benchmarks highlighted the importance of documenting only verified system behavior—keeping roadmap items and unmeasured baseline percentages separate from what AskMyPdf delivers and proves today.

Decision: Rewrite the `## Features` section in `README.md` into eight scannable, capability-first points (Accounts & isolation, Drag-and-drop upload, Automatic summaries, Grounded chat, Neighbor expansion, Honest refusals, Semantic search, and Production hardening), update `README.md`'s ADR index reference from `(D1–D39)` to `(D1–D45)`, and record a clear summary of what the complete system now does in production.

What AskMyPdf does now (current system baseline):
- Multi-tenant document workspace: Argon2id password hashing + HS256 JWT sessions with query-level `owner_id` scoping (unauthorized document IDs return `404`) and per-user upload directories.
- Validated PDF ingestion: Streams uploads (max `20 MB`, `150` pages) with `%PDF-` signature checks, extracts text per page via PyMuPDF, splits each page using a recursive boundary-aware chunker (`700` chars / `150` overlap), embeds locally via `all-MiniLM-L6-v2` (384-dim), builds one atomic `.faiss` `IndexFlatIP` file per document for clean deletion, and generates a 5–8 sentence upload-time overview from sampled chunks.
- Grounded retrieval & Q&A: Embeds user queries against scoped FAISS indexes with a `0.25` cosine similarity threshold (`MIN_SCORE`), expands top matches with `chunk_index + 1` neighbor recovery, packs `<overview>` and `<context>` within strict character budgets while stripping colliding tags, calls Groq/OpenAI-compatible LLMs with exponential-backoff retries, verifies `[n]` citations back to exact `(document_id, filename, page_number, text)` sources, and returns explicit refusals when evidence is insufficient (`6/6` grounded citations and `6/6` clean out-of-scope refusals observed in `chat_eval.txt`).
- Operational hardening & UI: Enforces sliding-window rate limiting, attaches `X-Request-ID` headers without logging sensitive content, serves a responsive sage-green editorial web UI from FastAPI `/`, and ships via Docker and Render (`https://adkmypdf.onrender.com`).

Reasoning: Framing documentation around concrete user capabilities, verified architectural boundaries, and observed evaluation results makes the repository immediately clear to technical reviewers and recruiters without conflating implemented behavior with unbuilt future work (such as background Celery queues, Alembic migrations, or unrun baseline comparison benchmarks).

Alternatives considered: (a) Leaving the original module-centric Features list in `README.md`. (b) Rewriting claims to quote generic industry percentages (e.g., unmeasured hallucination-reduction deltas) before running a controlled baseline benchmark.

Comparison: Option (a) buries user-visible guarantees (such as `404` owner isolation, `0.25` refusal cutoffs, and clean per-document index deletion) inside implementation prose. Option (b) introduces indefensible metrics that contradict the repo's engineering discipline.

Why not the alternatives: Honest, capability-led documentation backed by actual code behavior (`config.py`, `rag_service.py`, `retrieval.py`) and recorded outputs (`chat_eval.txt`) builds stronger engineering credibility.

Trade-offs: Keeping metrics strictly grounded means `README.md` does not advertise comparative baseline percentages until a dedicated baseline benchmark script is implemented and run.

System impact: Documentation only (`README.md`, `DECISIONS.md`). Zero runtime, API, database, or UI code changes.

Reconsider if: Token-aware/deduplicated context packing and a controlled baseline vs. AskMyPdf hallucination benchmark script are added later (which should be recorded in a new ADR with measured results).

Verification: Verified `README.md` and `DECISIONS.md` against the current codebase (`app/core/config.py`, `app/api/documents.py`, `app/api/chat.py`, `app/services/retrieval.py`, `app/services/rag_service.py`, `chat_eval.txt`), ran the `pytest` suite, and confirmed `origin/main` is synced on GitHub.

Interview Q: "Why maintain Architectural Decision Records (`DECISIONS.md`) alongside `README.md`?" Answer: `README.md` explains *what* the system does and how to run it for users and reviewers, while `DECISIONS.md` captures *why* each trade-off was made, what alternatives were rejected, and what conditions should trigger revisiting a design later.

Status: Done and verified (D45).