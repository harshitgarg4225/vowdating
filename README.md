# VOW (vowdating.ai)

Matchmaking for people who are ready to marry. One small Python app plus a folder of agents.

| Part | Where | What it does |
| --- | --- | --- |
| Public site | `app/routes/public.py`, `app/templates/` | Landing page with the map, profile form with income-proof upload, intro requests, wedding-service enquiries, partner sign-up |
| Map pins | `/api/pins`, `app/static/js/map.js` | Anonymous singles (round pins) and wedding services (gold diamonds) |
| Your dashboard | `/admin` | Profiles, income checks, intro requests, matches, enquiries, vendors, partners, plans, payments, WhatsApp log |
| Partner dashboard | `/partner` | A middleman's brand, prices, clients and earnings |
| White-label sites | `/p/<slug>` | The same site under a partner's name and colours |
| WhatsApp | `app/services/whatsapp.py`, `/webhooks/whatsapp/<provider>` | Sends templates through Interakt, AiSensy or Gupshup; logs replies |
| Agents | `agents/` | Income verifier, matchmaker, WhatsApp outreach |

## Run it on your computer

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
SEED_DEMO=1 uvicorn app.main:app --reload      # http://127.0.0.1:8000
python -m pytest -q                            # the checks
```

It uses a local SQLite file unless `DATABASE_URL` points at Postgres. Open `/setup` once to create your admin login.

## First login on the live site

1. In Railway, open the `web` service, then **Variables**, and copy `SETUP_TOKEN`.
2. Open `https://<your site>/setup`, paste it, and choose your email and password. The page works once.
3. From then on, log in at `/login`.

## Who sees what

- **Strangers** see a pin: gender, age, field of work, city area. The pin is nudged and rounded to about 1 km (`app/geo.py`). The map cannot zoom in to street level.
- **Never public**: name, number, employer, job title, income, religion, caste, birth details, documents.
- **A profile shows on the map only after you set it to Active** in the dashboard.
- **Partners** see only the clients they brought in.
- **Income documents** are stored on the server's volume and open only from the admin dashboard.

Before launch, have the privacy page (`app/templates/privacy.html`) and your handling of caste, religion and income data reviewed against India's data protection law.

## WhatsApp

The app does not care which provider you use. Set these in Railway:

| Provider | Variables | What goes in `WA_TEMPLATE_*` |
| --- | --- | --- |
| Interakt | `WHATSAPP_PROVIDER=interakt`, `INTERAKT_API_KEY` | The template's code name |
| AiSensy | `WHATSAPP_PROVIDER=aisensy`, `AISENSY_API_KEY` | The name of a live API campaign |
| Gupshup | `WHATSAPP_PROVIDER=gupshup`, `GUPSHUP_API_KEY`, `GUPSHUP_SOURCE_NUMBER`, `GUPSHUP_APP_NAME` | The template id |

The app sends on these events. Create and get approval for one template each, with the placeholders shown, then set the variable:

| Event | Variable | Placeholders |
| --- | --- | --- |
| New profile | `WA_TEMPLATE_PROFILE_RECEIVED` | `{{1}}` first name, `{{2}}` profile code |
| Intro requested | `WA_TEMPLATE_INTRO_REQUEST` | `{{1}}` first name, `{{2}}` code of the profile |
| Income approved | `WA_TEMPLATE_INCOME_VERIFIED` | `{{1}}` first name |
| Partner approved | `WA_TEMPLATE_PARTNER_APPROVED` | `{{1}}` name, `{{2}}` their page link |
| Alert to you | `WA_TEMPLATE_OPS_ALERT` (+ `OPS_WHATSAPP`) | `{{1}}` what happened |
| Outreach script | `WA_TEMPLATE_OUTREACH` | `{{1}}` first name |

Until a provider and a template are set, messages are logged as "skipped" under **WhatsApp** in the dashboard and nothing is sent. Use **Send a test** there to check your set-up.

**Replies and delivery reports**: give your provider this webhook URL:

```
https://<your site>/webhooks/whatsapp/<interakt|aisensy|gupshup>?token=<WEBHOOK_TOKEN>
```

Each delivery is stored in the message log with its full payload. The sender and text are read on a best-effort basis because each provider shapes its payload differently, so look at one real delivery before building on a field.

## Agents

Run them from the project folder (locally, or with `railway run`).

```bash
python -m agents.income_verifier --limit 10     # read pending proofs, write a summary for the reviewer
python -m agents.matchmaker --top 3             # suggest pairs with reasons
python -m agents.outreach --segment no_proof    # dry run; add --send to really send
```

- **Income verifier** reads an offer letter, salary slip or ITR with the Claude API and notes the employer, the annual figure, whether it matches what the person entered, and anything odd. It never approves; a person does, under **Income checks**. Needs `ANTHROPIC_API_KEY`.
- **Matchmaker** scores compatible pairs with plain rules (age gap, city or willingness to move, diet, habits, timeline, language, kundli flags, verified income) and saves suggestions under **Matches**. With `ANTHROPIC_API_KEY` it also writes a short note on each pair. It does not use religion or caste.
- **Outreach** sends one approved template to a segment of members who gave consent.

Both dashboard buttons ("Run AI check", "Suggest matches") call the same code.

## Partners and the split

- A middleman applies at `/partners`, gets a dashboard straight away, and goes live when you approve them under **Partners**.
- They set their brand (name, tagline, logo letters, two colours) and their prices for five plans: per profile, monthly, 6 months, 12 months, per match.
- Their site is `/p/<slug>` today. `<slug>.vowdating.ai` works once a wildcard DNS record (`*.vowdating.ai`) points at the app and the wildcard domain is added in Railway. A partner's own domain works once it is saved on their brand page and added in Railway.
- Payments are **recorded, not collected**: whoever takes the money (UPI, cash) logs it. Each partner payment is split `PLATFORM_SHARE_PCT` (40) to VOW and the rest (60) to the partner, fixed at the moment it is recorded. **Payments** shows what each partner still owes VOW; mark it received when they pay you. A sale you make directly is all VOW's.

## Deploying

The repo has a `Dockerfile`; Railway builds it on every push to `main`. The service needs `DATABASE_URL` (from the Postgres service), `SECRET_KEY`, `SETUP_TOKEN`, and a volume for `UPLOAD_DIR` so documents survive deploys. See `.env.example` for every variable.

## Demo data

`SEED_DEMO=1` adds made-up pins the first time the app starts, each labelled as demo. Remove them with the button on the dashboard overview, then unset the variable.
