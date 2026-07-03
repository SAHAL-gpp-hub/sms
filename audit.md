# Site Audit Report
**Date:** July 1, 2026
**Project:** Iqra School Management System (SMS)
**Detected stack:** FastAPI (Python 3), SQLAlchemy, Alembic, PostgreSQL, React 19 (Vite), TailwindCSS, Nginx, WeasyPrint, Razorpay
**Detected audience/goal:** Administrators, teachers, parents, and students of Iqra English Medium School (Chadotar, Gujarat) for managing students, fees, attendance, marks, and portal access.
**Design system maturity:** Partially tokenized — CSS variables are defined in [index.css](file:///Users/mohammad/school-sms/frontend/src/index.css) for brand/semantic colors, layout spacing, border-radius, shadows, and typography.

---

## Anti-Pattern Verdict
Does this look AI-generated? **No**

**Evidence:**
- **Distinctive Color Palette & Brand Identity:** Unlike standard AI templates defaulting to pure indigo/purple gradients, this uses a high-contrast custom emerald green (`#052314`/`#11452c`) and gold (`#eab308`) scheme reflecting the real institution branding.
- **Bespoke UI Design Elements:** The login and activation screens use a sophisticated split-layout with a custom, mathematically calculated golden S-curve overlay SVG (`lr-curve-overlay` in [Login.jsx](file:///Users/mohammad/school-sms/frontend/src/pages/Login.jsx#L515-L552)) matching the viewport clip-path. This level of visual alignment is rarely produced by standard AI templates.
- **No Emoji Slop:** Icons are fully custom SVG vectors specifically tailored for each role (e.g. `AdminIcon`, `TeacherIcon`, `StudentIcon`, `ParentIcon`) rather than generic emojis used as structural symbols.
- **Realistic Heuristics & Operations:** Features such as background task queues for rendering multi-student marksheets (to prevent timeouts) and structured PostgreSQL advisory transaction locking show expert human-engineered design for real production environments.

---

## Audit Health Score

| # | Dimension | Score | Key finding |
|---|-----------|-------|-------------|
| 1 | Accessibility | 2/4 | Shared modal overlays lack keyboard focus traps and Escape key dismissal listeners. |
| 2 | Performance | 3/4 | Missing rate limiting on expensive PDF compilation routes (`/api/v1/pdf/*`). |
| 3 | Security | 2/4 | Missing authorization check on the class marksheet background job status endpoint. |
| 4 | Theming & design system | 2/4 | Dark mode is completely missing; no dark color tokens or user preference queries exist. |
| 5 | Responsive design | 4/4 | High fluid quality across screen sizes, touch targets exceed 44px on mobile, and tables scroll horizontally. |
| 6 | Anti-patterns | 4/4 | Custom styling and structure indicate clean, human-authored layouts without AI tells. |
| | **Total** | **17/24** | **Good** |

**Legal & compliance flags:** Privacy Policy [missing] · Terms [missing] · Cookie consent [missing] · GDPR signals [n-a] · COPPA [n-a]

---

## Executive Summary
The Iqra School Management System represents a robust and aesthetically premium codebase with well-defined React layouts and a clean, modular FastAPI backend. The overall health of the codebase is highly solid, but a few critical security and accessibility gaps must be addressed prior to final production release. Specifically, the class marksheet status polling endpoint allows unauthorized access, modals violate WCAG AA keyboard interaction standards, and the lack of a Privacy Policy exposes the school to statutory liability due to the collection of sensitive parent/student records. Implementing the recommended hotfixes will achieve total regulatory and security readiness.

Total findings by severity: P0 [1] · P1 [2] · P2 [3] · P3 [2]

---

## Quick Wins
The highest-impact issues that are also straightforward to fix:
1. **P0: Restrict access to class marksheet status** (Security) — Add authentication and authorization guards to the `/marksheet/class/{class_id}/status/{job_id}` route in [pdf.py](file:///Users/mohammad/school-sms/backend/app/routers/pdf.py#L260).
2. **P1: Move JWT access token to Cookies** (Security) — Stop writing the access JWT to `localStorage` in [auth.js](file:///Users/mohammad/school-sms/frontend/src/services/auth.js#L22-L23) and serve both tokens from secure cookies.
3. **P1: Implement Escape-to-close on modals** (Accessibility) — Bind a window-level keydown handler in [UI.jsx](file:///Users/mohammad/school-sms/frontend/src/components/UI.jsx#L170) to trigger `onCancel` when the Escape key is pressed.

---

## Findings

### P0 — Blocking

#### Missing Authorization Guard on Marksheet Download Polling
- **Category:** Security (Auth Bypass)
- **Location:** [backend/app/routers/pdf.py:260](file:///Users/mohammad/school-sms/backend/app/routers/pdf.py#L260-L304)
- **Issue:** The status polling route `@router.get("/marksheet/class/{class_id}/status/{job_id}")` has no authorization checks or token verification. Any client can access this endpoint without providing a PDF download token or active session credentials.
- **User impact:** If an attacker obtains or guesses a class marksheet `job_id` (which is a UUID4 and hard to guess, but theoretically interceptable), they can download full academic marksheets containing student grades, names, and identifiers without authentication.
- **Fix:** Update the endpoint signature to accept a signature verification parameter or reuse the `_require_pdf_token` utility to validate authorization before returning the PDF file payload.

---

### P1 — Major

#### LocalStorage Usage for Access Tokens
- **Category:** Security (Sensitive Data Storage)
- **Location:** [frontend/src/services/auth.js:22-23](file:///Users/mohammad/school-sms/frontend/src/services/auth.js#L22-L23)
- **Issue:** The frontend writes the JWT access token to `localStorage` (`sms_auth_token`) so that it persists across reloads.
- **User impact:** If the application suffers an XSS vulnerability, scripts can immediately read the access token from `localStorage`, compromising the active session and permitting unauthorized access to administrative functions.
- **Fix:** Transition the access token from `localStorage` to an in-memory variable (or cookie with `HttpOnly` and `Secure` attributes) to completely shield it from Javascript execution contexts.

#### Modals Lack Focus Trap and Keyboard Esc Key Handlers
- **Category:** Accessibility (WCAG A / AA Gaps)
- **Location:** [frontend/src/components/UI.jsx:170](file:///Users/mohammad/school-sms/frontend/src/components/UI.jsx#L170-L241) and [frontend/src/components/SessionExpiredModal.jsx:27](file:///Users/mohammad/school-sms/frontend/src/components/SessionExpiredModal.jsx#L27-L62)
- **Issue:** The overlay components define `role="dialog"` and `aria-modal="true"`, but do not trap user focus inside the dialog boundaries when tabbing, nor do they listen to the `Escape` keyboard key to close the modal.
- **User impact:** Keyboard-only and screen-reader users can accidentally navigate out of the visible modal back into background page controls, causing severe navigation disorientation and rendering the UI unusable.
- **Fix:** Utilize a focus-trap library (or implement a custom hook using references) to capture keyboard focus, focus the first interactive element on open, restore focus on close, and hook a window listener for the `Escape` key to fire `onCancel`.

---

### P2 — Minor

#### Missing Rate Limiting on Expensive PDF Routes
- **Category:** Performance / Security
- **Location:** [backend/app/routers/pdf.py:175](file:///Users/mohammad/school-sms/backend/app/routers/pdf.py#L175)
- **Issue:** Expensive PDF compilation routes using WeasyPrint have no rate limits attached, unlike login and authentication routes which use SlowAPI decorators (`@limiter.limit`).
- **User impact:** Malicious users or bugs in polling code can hammer the PDF generator endpoints simultaneously, triggering concurrent WeasyPrint compilations that spike server CPU/RAM utilization and cause service-wide denial of service.
- **Fix:** Decorate all PDF rendering endpoints with `@limiter.limit("5/minute")` to restrict excessive calls.

#### XSS Surface via Unsafe DOM Manipulation
- **Category:** Security (XSS Surface)
- **Location:** [frontend/src/services/api.js:14](file:///Users/mohammad/school-sms/frontend/src/services/api.js#L14-L61)
- **Issue:** The `createPdfLoadingWindow` helper uses `popup.document.write` to generate a temporary loading window before pulling the PDF blob.
- **User impact:** Although the current variables injected (`title`) are hardcoded text constants, utilizing `document.write` bypasses standard browser escaping protocols and represents a static code analysis risk that could trigger downstream XSS vulnerabilities if dynamic parameters are introduced.
- **Fix:** Refactor the popup helper to modify standard DOM elements (`popup.document.createElement`) or template static HTML with structural elements instead of raw document writing.

#### Completely Missing Legal and Compliance Documents
- **Category:** Legal & Compliance
- **Location:** Frontend Routing / Footer Layout
- **Issue:** The application collects and stores student and parent personal data (e.g., student full name, birth dates, guardian mobile numbers, emails, and Aadhaar numbers), yet it lacks any linked Privacy Policy, Terms of Service, or Cookie Consent banner.
- **User impact:** Operating a portal collecting personal identifiable information (PII) without a linked Privacy Policy violates the Indian Information Technology Act (Section 43A) and international standards (like GDPR if EU citizens are involved), creating high legal audit and liability exposure for the school.
- **Fix:** Draft a Privacy Policy describing what student/parent data is collected and how it is protected, host it under `/privacy`, and link it clearly from the footer of the login screen and user portals.

---

### P3 — Polish

#### Absence of Dark Mode Theming
- **Category:** Theming & Design System
- **Location:** [frontend/src/index.css:12](file:///Users/mohammad/school-sms/frontend/src/index.css#L12-L78)
- **Issue:** The design system token list only defines light-mode styling colors, and there is no dark mode theme toggle or `@media (prefers-color-scheme: dark)` overrides.
- **User impact:** Users accessing the portals at night or on high-contrast configurations may experience eye strain due to the bright white surface values.
- **Fix:** Define dark color variable overrides under a `@media (prefers-color-scheme: dark)` block in [index.css](file:///Users/mohammad/school-sms/frontend/src/index.css) to support automatic OS-level dark theme adjustments.

#### Missing Rate Limiting on Paid Third-Party Payments Routes
- **Category:** Security / Rate Limiting
- **Location:** [backend/app/routers/payments.py:23](file:///Users/mohammad/school-sms/backend/app/routers/payments.py#L23)
- **Issue:** The payment order creation endpoint `/payments/create-order` lacks rate limiting.
- **User impact:** Attackers can flood the order creation route, creating infinite mock transactions on Razorpay which might lead to account suspension or API access caps by the payment gateway.
- **Fix:** Attach a SlowAPI rate-limiting decorator (e.g., `@limiter.limit("10/minute")`) to `/create-order` and `/verify`.

---

## Systemic Patterns
- **Absence of Rate Limiting on Non-Auth API Endpoints:** The app relies on SlowAPI purely for auth routers (`auth.py` and `student_auth.py`), leaving all other POST/GET resource-heavy APIs (PDF generation, database CSV import, payment creation) unprotected.
- **Bypassing Focus and Keyboard Trap Standards:** Every modal window created (the session modal and the confirm dialog modal) implements `role="dialog"` without the required Javascript keyboard focus traps and Escape key dismissal loops, indicating a systemic lack of keyboard accessibility enforcement in frontend component design.
- **LocalStorage as Default Token Vault:** The codebase treats `localStorage` as the standard vault for the JWT access token, ignoring modern security guidelines recommending HttpOnly cookie storage to prevent XSS-based theft.

---

## Strengths
- **Optimized PDF Generation Startup:** The backend launches a background thread (`_warmup_weasyprint` in [main.py:159](file:///Users/mohammad/school-sms/backend/app/main.py#L159-L167)) to prime WeasyPrint's compiler at launch. This prevents the initial user from suffering a 3-second startup latency.
- **Privacy-Conscious National ID Storage:** The student registration wizard ([StudentForm.jsx:405](file:///Users/mohammad/school-sms/frontend/src/pages/students/StudentForm.jsx#L405)) sanitizes and truncates national Aadhaar IDs to store only the last 4 digits, ensuring strict data minimization compliance.
- **Strong Concurrency Control:** Important database mutation routes, such as generating receipt serials, promoting class batches, and marking payments, utilize explicit advisory locks (`pg_advisory_xact_lock`) to guarantee safety against race conditions.
