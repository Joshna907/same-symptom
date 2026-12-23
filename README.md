# Same Symptom

**Two identical checkout failures. Different root causes. An AI that chooses what to investigate and repair.**

[Live demo](https://same-symptom.onrender.com) · [Incident lab](https://same-symptom.onrender.com/lab) · [Render deployment](RENDER.md)

Built for the GMI Cloud Nemotron Decision challenge using **NVIDIA Nemotron 3.5 Decision**, served through GMI Cloud.

## Try it

1. Open the [incident lab](https://same-symptom.onrender.com/lab).
2. Select **Nemotron 3.5 Decision** as the controller. The initial checklist option is a deterministic baseline.
3. Choose **Single fault** or **Compound faults**, then create a new pair.
4. Click **Investigate both** and follow each store's evidence trail.
5. Inspect recorded decisions, export the replay, or replay a completed incident with the same configuration.

The public demo runs on Render's free plan. The first request after inactivity can take time while the service wakes up.

## What the model decides

Both storefronts show the same product, the same $79 total, and the same checkout error. Nemotron receives the visible incident state and investigation history, then selects **one next action** from a fixed set:

| Decision | Available actions |
| --- | --- |
| Investigate | Read checkout logs; probe payment authentication, database capacity, catalog configuration, release calculations, or inventory reservations |
| Repair | Rotate the payment credential, recycle the connection pool, refresh the catalog cache, roll back the release, or release expired reservations |
| Confirm or stop | Verify checkout or escalate for review |

The app executes that action and returns new evidence for the next decision. Hidden fault labels are excluded from the model's evidence. Repairs automatically test checkout, so resolving one fault in a compound incident can reveal another.

**Recovery requires a successful executed checkout transaction.** The verification transaction is rolled back; no real customer payment is processed.

The model returns a choice and option probabilities. The interface's explanations are rendered from recorded observations. Probabilities are not calibrated guarantees that a repair is correct.

## How it works

```mermaid
flowchart LR
    A[Two matching checkout failures] --> B[Visible state and recorded evidence]
    B --> C[Nemotron Decision on GMI Cloud]
    C --> D[One selected action]
    D --> E[Execute investigation or repair]
    E --> F{Checkout recovered?}
    F -->|No| B
    F -->|Yes| G[Verified recovery and replay export]
```

The executable laboratory contains five fault families: payment credentials, exhausted connection pools, stale catalog configuration, incorrect amount conversion, and expired inventory reservations. Compound cases combine faults. New seeds change instances within these families; they do not create previously unseen fault families.

## Controllers and verification

Alongside Nemotron, the lab includes **Checklist**, **Symptom rules**, and **All checks** baselines for comparison. You can also apply actions manually. A baseline run is labeled as a baseline; it is never substituted for a failed model call.

The deployed Render service passed a real Nemotron smoke test: both compound incidents recovered, cross-session access was denied, and authenticated export and exact replay worked over certificate-verified HTTPS. See the [recorded smoke result](docs/render-live-smoke.json).

An earlier live case escalated after a partial repair. The decision instructions were clarified to investigate newly revealed failures; the exact case then recovered on replay. These checks establish functional operation, **not** a broad accuracy benchmark or a claim of superiority over the baselines.

## Run locally

Use Python **3.14.11**, matching the Docker runtime, and a virtual environment:

```sh
git clone https://github.com/Joshna907/same-symptom.git
cd same-symptom
python -m venv .venv
```

Activate the environment (`source .venv/bin/activate` on macOS/Linux or `.venv\Scripts\Activate.ps1` in PowerShell), then run:

```sh
python -m pip install --require-hashes -r requirements.lock
python server.py --dev --port 8080
```

Open **http://127.0.0.1:8080**. Without a GMI key, the labeled baselines remain available.

For live decisions, save your complete GMI inference key in a private file and set `GMI_API_KEY_FILE` to its absolute path **before starting the server**:

```sh
# macOS / Linux
export GMI_API_KEY_FILE=/absolute/path/to/gmi_api_key.txt
```

```powershell
# Windows PowerShell
$env:GMI_API_KEY_FILE = 'C:\private\gmi_api_key.txt'
```

The key file contains only the key. Keep credentials outside the repository. The app does not automatically load a `.env` file.

## Verify a deployment

```sh
# Checklist baseline: no model credit required
python smoke.py --origin https://same-symptom.onrender.com

# Real Nemotron decisions: uses GMI API credit
python smoke.py --origin https://same-symptom.onrender.com --model
```

The script checks private-session isolation, active-case ground-truth protection, recovery of both compound incidents, attachment export, and replay. A failed recovery fails the check.

## Deployment and security

- **Stack:** Python, Starlette, Uvicorn, SQLite, and plain HTML/CSS/JavaScript. Production Docker dependencies are pinned with hashes.
- **Hosting:** [`render.yaml`](render.yaml) describes a free Docker web service; [`render_server.py`](render_server.py) handles Render's managed HTTPS ingress. See [RENDER.md](RENDER.md) for setup.
- **Secrets:** `GMI_API_KEY` and `SESSION_SECRET` are server-side environment variables on Render. No GMI key is delivered to the browser or committed to this repository.
- **Private sessions:** Secure, HttpOnly, SameSite=Strict cookies and server-side incident ownership protect investigations and exports.
- **Bounded work:** Default model-attempt allowances are 200 globally, 28 per session, and 56 per connecting IP per UTC day, plus each incident's action budget. Paid calls use persisted idempotency records. Render proxy addresses may share the IP allowance.
- **Storage:** This is a single-instance SQLite application. Render Free storage is ephemeral: restarts and redeploys reset incident history and local quota records. Set GMI-side spending controls. Durable storage requires a paid disk or a different persistence architecture.

This is a synthetic fault laboratory for demonstrating evidence-driven decisions, not an agent connected to real production stores.
