# RCA Demo — GitHub Actions Testing Guide

A dummy project to test the full GitHub Actions → RCA backend flow.
No Claude API key needed. The backend returns mock RCA responses so you
can verify the entire pipeline works before wiring in real AI.

---

## Project structure

```
rca-demo/
├── .github/workflows/
│   ├── ci-pipeline.yml     ← simulates a failing CI job, uploads logs
│   └── rca-trigger.yml     ← fires on CI failure, POSTs logs to backend
├── backend/
│   ├── app.py              ← Flask app, receives logs, returns mock RCA
│   └── requirements.txt
├── dummy-logs/
│   ├── oom_error.log
│   ├── timeout_error.log
│   ├── config_error.log
│   ├── null_pointer.log
│   └── dependency_error.log
├── render.yaml             ← one-click Render.com deployment config
└── README.md               ← this file
```

---

## Prerequisites

- A GitHub account (free)
- Python 3.9+ installed locally
- One of the following for a public backend URL:
  - **ngrok** (fastest, 2 min setup) — https://ngrok.com/download
  - **Render.com account** (free tier, best for persistent testing)

---

## Step 1 — Create the GitHub repository

1. Go to https://github.com/new
2. Name it `rca-demo` (or anything you like)
3. Set it to **Public** (required for free GitHub Actions minutes)
4. Do NOT initialise with a README (you'll push this project)
5. Click **Create repository**

Now push this project to that repo:

```bash
cd rca-demo
git init
git add .
git commit -m "Initial commit: RCA demo project"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/rca-demo.git
git push -u origin main
```

> **Important:** The `workflow_run` trigger only fires for workflows on the
> **default branch (main)**. Always push to main for full end-to-end testing.

---

## Step 2 — Start the backend

### Option A — Local + ngrok (fastest, ~2 min)

**Terminal 1: start the Flask backend**

```bash
cd rca-demo/backend
pip install flask
RCA_API_KEY=demo-key-123 python app.py
```

You should see:
```
RCA Demo Backend starting on port 5000
API Key : demo-key-123
Endpoints: POST /api/analyze | GET /api/health
```

**Terminal 2: expose it with ngrok**

```bash
ngrok http 5000
```

ngrok will print something like:

```
Forwarding   https://a1b2-103-24-45-67.ngrok-free.app -> http://localhost:5000
```

Copy that `https://...` URL — this is your `RCA_BACKEND_URL`.

**Verify it works:**

```bash
curl https://YOUR_NGROK_URL/api/health
# Expected: {"status":"ok","service":"RCA Demo Backend",...}
```

---

### Option B — Deploy to Render.com (persistent, no ngrok needed)

1. Go to https://render.com and sign up (free)
2. Click **New → Web Service**
3. Connect your GitHub account and select the `rca-demo` repo
4. Render will auto-detect `render.yaml` — click **Deploy**
5. Once deployed, your URL will be:
   `https://rca-demo-backend.onrender.com`

   > Free tier spins down after 15 min of inactivity.
   > First request after sleep takes ~30 s. That's fine for testing.

**Set the env var on Render:**
Dashboard → rca-demo-backend → Environment → Add:
```
RCA_API_KEY = demo-key-123
```

---

## Step 3 — Add GitHub Actions secrets

In your GitHub repo: **Settings → Secrets and variables → Actions → New repository secret**

Add these two secrets:

| Secret name       | Value                                        |
|-------------------|----------------------------------------------|
| `RCA_BACKEND_URL` | Your ngrok URL or Render URL (no trailing /) |
| `RCA_API_KEY`     | `demo-key-123`                               |

Example values:
```
RCA_BACKEND_URL = https://a1b2-103-24-45-67.ngrok-free.app
RCA_API_KEY     = demo-key-123
```

---

## Step 4 — Test Flow A: Manual trigger (fastest, no push needed)

This tests just the RCA trigger workflow directly. Best for quick iteration.

1. Go to your repo → **Actions** tab
2. In the left sidebar, click **RCA Trigger**
3. Click **Run workflow** (top right)
4. Choose a `failure_type` from the dropdown (start with `oom`)
5. Click **Run workflow**

**What to watch:**

- Click the running workflow to open it
- Click the `analyze-failure` job
- Expand **"Prepare logs (from workflow_dispatch)"** — you should see:
  ```
  Manual trigger — using dummy log: oom
  Log prepared: 26 lines
  ```
- Expand **"Send logs to RCA backend"** — you should see:
  ```
  HTTP Status : 200
  Response:
  {
    "failure_category": "OOM",
    "root_cause": "Java heap space exhausted...",
    "severity": "critical",
    "confidence": 0.93,
    ...
  }
  ```
- Expand **"Write RCA to job summary"**
- Click the **Summary** button (top of the job) — you should see a formatted RCA table

**In Terminal 1 (Flask server)**, you should simultaneously see:
```
============================================================
  RCA Analysis — 2024-01-15T10:23:55Z
  Run ID    : 12345678
  Job       : build-and-test
  Detected  : oom
  Category  : OOM
  Severity  : critical
  Root Cause: Java heap space exhausted during test...
============================================================
```

---

## Step 5 — Test Flow B: Full end-to-end (CI failure → auto RCA)

This tests the complete automated pipeline.

1. Trigger the CI Pipeline manually:
   - Actions → **CI Pipeline** → **Run workflow**
   - Choose a `failure_type` (try `timeout` this time)
   - Click **Run workflow**

2. Watch the **CI Pipeline** workflow run:
   - `build-and-test` job will fail intentionally
   - Expand **"Collect failure logs"** — see log collection
   - Expand **"Upload failure logs as artifact"** — confirms upload
   - The job summary will show: "Logs uploaded as artifact. RCA trigger workflow will analyze this failure."

3. **Immediately after** CI Pipeline fails, GitHub automatically triggers **RCA Trigger**:
   - Go to Actions — you'll see a new `RCA Trigger` run starting
   - This time it goes through the `workflow_run` path, not `workflow_dispatch`
   - Expand **"Download failure logs (from workflow_run)"** — downloads the artifact
   - Expand **"Send logs to RCA backend"** — POSTs and gets RCA
   - Check the job **Summary** — full RCA report rendered

> **Note:** There is typically a 10–30 s delay between the CI Pipeline completing
> and the RCA Trigger starting. This is normal GitHub Actions behaviour.

---

## Step 6 — Test all 5 failure types

Run Flow A (manual trigger) once for each type. Expected categories:

| Failure type   | Expected `failure_category` | Expected `severity` |
|----------------|-----------------------------|---------------------|
| `oom`          | OOM                         | critical            |
| `timeout`      | Timeout                     | high                |
| `config`       | Config                      | high                |
| `null_pointer` | Logic                       | critical            |
| `dependency`   | Dependency                  | medium              |

---

## Troubleshooting

**RCA Trigger not firing after CI Pipeline fails**

- Check that both workflows are on the `main` branch. The `workflow_run` trigger
  only fires for workflows on the default branch.
- Verify the workflow name in `rca-trigger.yml` exactly matches the `name:` field
  in `ci-pipeline.yml` (case-sensitive): `"CI Pipeline"`

**HTTP 401 Unauthorized**

- Check that `RCA_API_KEY` secret matches the `RCA_API_KEY` env var on your backend.
- Default is `demo-key-123` on both sides.

**HTTP 000 or curl timeout**

- Your ngrok tunnel may have expired (free tier tunnels reset on restart).
- Update `RCA_BACKEND_URL` secret with the new ngrok URL.
- Or switch to Render.com for a persistent URL.

**"failure.log not found" error in RCA Trigger**

- The CI Pipeline job may have failed before reaching the log upload step.
- Check the CI Pipeline run — look for a red X on "Upload failure logs as artifact".
- Use Flow A (manual trigger on RCA Trigger) to test independently of artifact upload.

**Artifact download fails with 403**

- Make sure the `permissions` block in `rca-trigger.yml` includes `actions: read`.
- This is already set in the provided YAML — check it wasn't accidentally removed.

---

## What to replace when moving to production

| Component                  | Current (demo)          | Production replacement          |
|----------------------------|-------------------------|---------------------------------|
| `backend/app.py` mock RCA  | Keyword detection       | Claude API call                 |
| In-memory mock responses   | `MOCK_RCA` dict         | ChromaDB + Anthropic SDK        |
| Flask dev server           | `app.run(debug=True)`   | Gunicorn / Uvicorn              |
| Hardcoded API key          | `demo-key-123`          | Proper secret management        |
| No persistence             | Console logs only       | MySQL / PostgreSQL               |
