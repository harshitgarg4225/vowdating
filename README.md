# VOW (vowdating.ai)

Matchmaking for people who are ready to marry. One small Python app, a scheduler, and a folder of agents.

| Part | Where | What it does |
| --- | --- | --- |
| Public site | `app/routes/public.py` | Landing page with the map, intro requests, wedding-service enquiries, partner sign-up, a page per city |
| Joining | `app/routes/onboard.py`, `app/onboarding.py` | One question at a time: six essentials, top three preferences or one wish, four photos, then every biodata field as a skippable tap |
| Member page | `app/routes/member.py` (`/me/<token>`) | Five picks a day with photos and details but no names; interested or pass; invite link |
| Your dashboard | `/admin` | Profiles, income checks, intro requests, matches, engines, enquiries, vendors, partners, partner wallets, plans, payments, WhatsApp log |
| Reseller dashboard | `/partner` | A partner's brand, prices, clients, the VOW network, wallet and sales |
| White-label sites | `/p/<slug>` | The same site and joining flow under a partner's name and colours |
| WhatsApp | `app/services/whatsapp.py`, `/webhooks/whatsapp/<provider>` | Sends templates through Interakt, AiSensy or Gupshup; logs replies; honours STOP |
| Engines | `app/jobs.py`, `agents/` | Daily picks, income pre-check, photo check, nudges, wallet alerts, freshness sweep |

## Run it on your computer

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
SEED_DEMO=1 uvicorn app.main:app --reload      # http://127.0.0.1:8000
python -m pytest -q                            # the checks
```

It uses a local SQLite file unless `DATABASE_URL` points at Postgres. Open `/setup` once to create your admin login.

## First login on the live site

1. In Railway, open the `vowdating` project, then the `web` service, then **Variables**, and copy `SETUP_TOKEN`.
2. Open `https://<your site>/setup`, paste it, and choose your email and password. The page works once.
3. From then on, log in at `/login`.

## How someone joins

1. `/start` asks six things, one per screen: I am a, looking for, name, WhatsApp number (with consent), date of birth, city. The profile is saved at that point, so a drop-off is still a lead.
2. **What matters most**: up to three criteria from `app/prefs.py` (age, city, religion, education, profession, income, height, diet, habits, marital status, language, family type, kundli), each set on its own screen, and/or one wish in their own words.
3. **Photos**: up to four. Each must be at least `MIN_PHOTO_PX` (1000) on its shorter side; smaller files are refused with a plain message. Photos are re-saved, which removes location data.
4. **Map**: yes or no to an anonymous pin. Then they land on their page with their first picks.
5. Everything else in the biodata is offered afterwards as one-tap questions, each with Skip, plus income proof. A completeness meter on their page nudges them on.

Their page, `/me/<token>`, is their login: a long random link sent on WhatsApp. There are no member passwords.

## Daily picks

`agents/recommender.py` gives each member `PICKS_PER_DAY` (5) new profiles a day:

- +30 for each of their criteria a profile meets, -30 for each it misses
- their wish in their own words: rated by Claude when `ANTHROPIC_API_KEY` is set, otherwise matched on words
- general fit: age gap, city or willingness to move, diet, habits, timeline, language
- a boost for anyone who already said interested in them, so one yes turns into a two-sided match
- small boosts for photos and a verified income

Members see photos and details, never a name or number. If they have no photos of their own, other people's photos are blurred on the server. When both say interested, an intro request appears in your dashboard as approved and both get a WhatsApp message.

## Who sees what

- **Strangers**: a pin with gender, age, field of work and city area, moved and rounded to about 1 km. The map cannot zoom to street level.
- **Members you were picked for, and partners who opened your profile**: photos and biodata details. Never the name, number, birth time or documents.
- **A profile is shown to others only after you set it to Active.**
- **Photos** are served through links that expire after twelve hours.

Before launch, have `app/templates/privacy.html` and your handling of caste, religion, photos and income data reviewed against India's data protection law.

## Partners: the reseller model

Like an agency reselling a platform: the partner sells under their own brand at any price and keeps all of it; VOW charges the partner a fixed cost for what they use.

- A partner applies at `/partners`, gets a dashboard at once, and goes live when you approve them.
- **Their prices**: five plan types (per profile, monthly, 6 months, 12 months, per match). VOW takes no cut.
- **Their clients** join through `/p/<slug>/start` or are added by the partner.
- **The VOW network**: partners browse profiles VOW onboarded, optionally ranked for one of their clients. Looking is free. Opening a profile (photos and full biodata) costs `PROFILE_UNLOCK_INR` (50) from their wallet, once per profile.
- **Wallet**: prepaid. The partner pays you, you record it under **Partner wallets**, and their balance goes up. Set a credit limit there to let a trusted partner pay later. `PARTNER_CREDIT_LIMIT_INR` sets the limit new partners start with.
- **Intros**: a partner asks for one from an opened profile; you ask the member first. Contact details are never part of what a partner buys.
- Sites are `/p/<slug>` today. `<slug>.vowdating.ai` works once a wildcard DNS record points at the app and the wildcard domain is added in Railway.

## Engines

The app runs these by itself, once a day at the India time shown. **Engines** in the dashboard shows the last run of each and has a Run now button.

| Engine | When | What it does |
| --- | --- | --- |
| Daily picks | 09:00 | Five new profiles for every member, plus the WhatsApp link |
| Income pre-check | 10:00 | Claude summarises new income proofs for your review; never approves |
| Photo check | 10:30 | Claude flags photos that are not a clear photo of one adult |
| Partner wallet alerts | 11:00 | Warns partners who cannot afford two more profiles |
| Nudges | 18:30 | At most every three days: add photos, preferences or income proof |
| Freshness sweep | 03:00 | Pauses profiles inactive for 45 days and asks if they are still looking |

By hand: `python -m agents.recommender`, `python -m agents.income_verifier`, `python -m agents.upkeep nudges|freshness|photos|wallets`, `python -m agents.matchmaker`, `python -m agents.outreach --segment no_proof`.

## Growth built into the product

- First picks appear the moment someone finishes the short flow.
- Saying interested puts you at the top of the other person's next picks.
- Other people's photos stay blurred until you add your own.
- Every member has an invite link (`/start?ref=<code>`); who invited whom is stored and shown.
- A shareable card with no name or photo (`/intro/<code>`) that asks viewers to join to request an intro.
- A page per city (`/singles/<city>`) and a sitemap, for search.
- Each partner is a sales channel with their own link.

## WhatsApp

Set these in Railway:

| Provider | Variables | What goes in `WA_TEMPLATE_*` |
| --- | --- | --- |
| Interakt | `WHATSAPP_PROVIDER=interakt`, `INTERAKT_API_KEY` | The template's code name |
| AiSensy | `WHATSAPP_PROVIDER=aisensy`, `AISENSY_API_KEY` | The name of a live API campaign |
| Gupshup | `WHATSAPP_PROVIDER=gupshup`, `GUPSHUP_API_KEY`, `GUPSHUP_SOURCE_NUMBER`, `GUPSHUP_APP_NAME` | The template id |

Create one approved template per event and set its variable. The **WhatsApp** page in the dashboard lists every event, its placeholders and whether it is mapped.

| Event | Variable | Placeholders |
| --- | --- | --- |
| New profile | `WA_TEMPLATE_PROFILE_RECEIVED` | name, profile code, private link |
| Daily picks | `WA_TEMPLATE_DAILY_PICKS` | name, link |
| Mutual interest | `WA_TEMPLATE_MUTUAL_INTEREST` | name |
| Intro requested | `WA_TEMPLATE_INTRO_REQUEST` | name, profile code |
| Income approved | `WA_TEMPLATE_INCOME_VERIFIED` | name |
| Nudge | `WA_TEMPLATE_NUDGE` | name, what is missing, link |
| Still looking? | `WA_TEMPLATE_STILL_LOOKING` | name, link |
| Partner approved | `WA_TEMPLATE_PARTNER_APPROVED` | name, their page link |
| Wallet low | `WA_TEMPLATE_WALLET_LOW` | name, balance |
| Alert to you | `WA_TEMPLATE_OPS_ALERT` (+ `OPS_WHATSAPP`) | what happened |
| Outreach script | `WA_TEMPLATE_OUTREACH` | name |

Until a provider and a template are set, messages are logged as "skipped" and nothing is sent. A member who replies STOP is never messaged again.

Webhook for replies: `https://<your site>/webhooks/whatsapp/<interakt|aisensy|gupshup>?token=<WEBHOOK_TOKEN>`. The sender and text are read on a best-effort basis; look at one real delivery in the log before building on a field.

## Deploying

Railway builds the `Dockerfile` on every push to `main`. The service needs `DATABASE_URL`, `SECRET_KEY`, `SETUP_TOKEN` and a volume for `UPLOAD_DIR` (photos and documents). New columns are added to existing tables automatically at start-up (`app/db.py`); nothing is ever dropped. See `.env.example` for every variable.

## Demo data

`SEED_DEMO=1` adds made-up pins the first time the app starts, each labelled as demo. Remove them with the button on the dashboard overview, then unset the variable.
