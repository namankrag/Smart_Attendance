# Railway deployment

This profile runs two private/public services from the repository:

- `web` runs the Streamlit UI from `Dockerfile.ui` and receives the public Railway domain.
- `api` runs the authenticated Supabase data routes from `Dockerfile.api` on the private network.

The API image omits the optional ONNX and voice inference stack. The UI runs face scanning itself (dlib and ONNX Runtime; the model files are in the repo). Voice inference is not available in this deployment profile; the full worker still needs the missing `minifasnet.onnx` and `aasist.onnx` files and its Hugging Face model access.

## Create services

Create a Railway project with two empty services named `web` and `api`. Set both service root directories to `/`. Connect each service to the `class` branch after the deployment files are pushed, or deploy the current local worktree with `railway up` after linking the CLI to the project.

For `web`, set `RAILWAY_DOCKERFILE_PATH=Dockerfile.ui`, add a public Railway domain, and use `/_stcore/health` as its healthcheck path.

For `api`, set `RAILWAY_DOCKERFILE_PATH=Dockerfile.api`, set `PORT=8000`, leave public networking disabled, and use `/healthz` as its healthcheck path. The UI reaches it through Railway private networking.

## Required service variables

Set each value in Railway's Variables view. Keep secret values out of Git and deployment files.

| Service | Variable | Value |
|---|---|---|
| `web` | `SUPABASE_URL` | Existing Supabase project URL |
| `web` | `SUPABASE_KEY` | Supabase anon/publishable key |
| `web` | `DATA_API_URL` | `http://${{api.RAILWAY_PRIVATE_DOMAIN}}:8000` |
| `web` | `API_INTERNAL_TOKEN` | Long random token; must match `api` |
| `web` | `AUTH_CLIENT_ID` | Google OAuth client ID |
| `web` | `AUTH_CLIENT_SECRET` | Google OAuth client secret |
| `web` | `AUTH_COOKIE_SECRET` | Unique long random value for this deployment |
| `api` | `SUPABASE_URL` | Same Supabase project URL |
| `api` | `SUPABASE_ANON_KEY` | Same Supabase anon/publishable key |
| `api` | `SUPABASE_SERVICE_ROLE_KEY` | Supabase service-role key; API service only |
| `api` | `API_INTERNAL_TOKEN` | Same token used by `web` |
| `api` | `ADMIN_EMAILS` | Google emails allowed to open `/admin` and approve new teachers, comma-separated; empty means nobody |
| `api` | `EXTRA_STUDENT_EMAILS` | Students allowed in without an `@bmsce.ac.in` account, comma-separated; usually empty |
| `api` | `RESEND_API_KEY` | Resend API key for low-attendance emails; optional |
| `api` | `EMAIL_FROM` | Sender for those emails, for example `SmartClass <attendance@your-domain>`; optional |

The UI creates `.streamlit/secrets.toml` at container startup from these variables. The file is not included in either build context. `APP_URL` and the Google redirect URI are derived from the Railway public domain; `AUTH_REDIRECT_URI` can override the derived callback.

After Railway assigns the `web` domain, add `https://<web-domain>/oauth2callback` to the Google OAuth client's authorized redirect URIs. Keep the existing Supabase callback configured in Google as well. Google login will fail until this redirect is authorized.

## Forgot PIN / password emails

Reset codes are sent by Supabase Auth to the Google email of the signed-in account. In the Supabase dashboard:

1. Under **Authentication > Emails**, edit the **Magic Link** template so that it shows the code, for example `Your SmartClass code is {{ .Token }}`. The default template sends a link, which the app cannot use.
2. Configure custom SMTP. Supabase's built-in sender only delivers to members of the project team and has a very low hourly limit.

Before you deploy, apply every migration in `migrations/` that the project does not have yet, in number order. The app calls functions from `018_atomic_attendance_and_rejoin_date.sql` (saving attendance), `019_class_face_templates.sql` (scanning class photos) and `020_subject_audit_rules_and_safe_resave.sql` (creating subjects, the audit log, saving attendance), so without them those steps fail. The app version before them keeps working after they are applied. Deploy `api` first, then `web`.

## Low-attendance emails and admin dashboard

Apply `migrations/016_low_attendance_and_admin_analytics.sql` and `migrations/017_teacher_approval.sql` first. New teachers register themselves with an `@bmsce.ac.in` Google account and wait on `/admin` until an administrator approves them.

- Low-attendance emails go through [Resend](https://resend.com) over HTTPS, because Railway blocks SMTP below its Pro plan. Verify your sending domain in Resend, then set `RESEND_API_KEY` and `EMAIL_FROM` on `api`. Resend receives the student's name, email address and attendance figures.
- The admin dashboard is at `/admin` and has no link in the app. It needs a Google account listed in `ADMIN_EMAILS` and an authenticator app. If Google returns you to the home page after sign-in, open `/admin` again.

## Deployment limits

The `api` service is deliberately private and supports the app's authenticated data routes. It does not expose ML job endpoints. Railway's current [Free plan](https://railway.com/pricing) includes $5 of monthly usage credit; services stop when credits run out. Do not upgrade to a paid plan without reviewing the expected usage and charges.

The public UI will process Google sign-in, attendance records, and any biometric uploads on Railway while it uses the existing Supabase project. Review that data flow before publishing the public domain.

