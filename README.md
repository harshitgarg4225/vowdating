# VOW (vowdating.ai)

Matchmaking for people who are ready to marry. One small Python app, a scheduler, and a folder of agents.

| Part | Where | What it does |
| --- | --- | --- |
| Public site | `app/routes/public.py` | Landing page with today's question, the map and its region circles, intro requests, wedding-service enquiries, partner sign-up, a page per city |
| Joining | `app/routes/onboard.py`, `app/onboarding.py` | One question at a time: six essentials, top three preferences or one wish, map regions, four photos, then every biodata field as a skippable tap |
| Member pages | `app/routes/member.py` (`/me/<token>`) | Five picks a day, the question of the day, the free scroll, interested or pass, invite link |
| Your dashboard | `/admin` | Profiles, income checks, intros, matches, growth funnel and experiments, engines, memory, partners, payments, wallets, prices and limits, WhatsApp log |
| Partner dashboard | `/partner` | A partner's brand, prices, clients, the VOW network, wallet and sales |
| White-label sites | `/p/<slug>` | The same site and joining flow under a partner's name and colours |
| WhatsApp | `app/services/whatsapp.py`, `/webhooks/whatsapp/<provider>` | Sends templates through Interakt, AiSensy or Gupshup; reads replies; honours STOP |
| Engines | `app/jobs.py`, `agents/` | The scheduled jobs and the reactions listed under Engines below |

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
3. **Where they should live**: up to three circles on the map, each with its own radius (5 to 300 km), by tapping the map or typing a city. Skippable; "anywhere" is the default.
4. **Photos**: up to four. Each must be at least `MIN_PHOTO_PX` (1000) on its shorter side; smaller files are refused with a plain message. Photos are re-saved, which removes location data.
5. **Map**: yes or no to an anonymous pin. Then they land on their page with their first picks.
6. Everything else in the biodata is offered afterwards as one-tap questions, each with Skip, plus income proof. A completeness meter on their page nudges them on.

Their page, `/me/<token>`, is their login: a long random link sent on WhatsApp. There are no member passwords.

A visitor who taps an answer to today's question on the home page, or draws circles on its map, is taken into joining, and both are saved to the profile the moment it exists.

## What a member gets every day

- **Five picks** at 09:00 (`agents/recommender.py`), each with a line on why it is there.
- **The question of the day** (`app/daily.py`): one tap, then they see how everyone answered. People who answered the same way rank higher for each other and the card says "you both said". Answering on consecutive days builds a streak.
- **The scroll** (`/me/<token>/explore`): everyone else who fits, best first, five at a time. The first `free_scroll` (20) are free. Each friend who joins through the member's link **and adds a photo** opens `scroll_per_referral` (20) more. When the free ones run out and more people are waiting, the page shows how many and asks for the invite.
- **How many people are interested in them**, shown as a count; those people are at the front of their next picks.

### How picks and the scroll are ranked

- Only people of the right gender both ways, **inside the member's map regions**, reachable on WhatsApp, and not shown before
- +30 for each of their criteria a profile meets, -30 for each it misses
- their wish in their own words: rated by Claude when `ANTHROPIC_API_KEY` is set, otherwise matched on words
- general fit: age gap, city or willingness to move, diet, habits, timeline, language
- +40 for anyone who already said interested in them, so one yes turns into a two-sided match
- same answers to the question of the day; seen in the last three days (up) or quiet for two weeks (down)
- small boosts for photos and a verified income

Members see photos and details, never a name or number. If they have no photos of their own, other people's photos are blurred on the server. When both say interested, the member sees a both-said-yes screen with anything the two answered alike, an intro appears in your dashboard as approved, and both get a WhatsApp message.

## Who sees what

- **Strangers**: a pin with gender, age, field of work and city area, moved and rounded to about 1 km. The map cannot zoom to street level.
- **Members you were shown to, and partners who opened your profile**: photos and biodata details. Never the name, number, birth time or documents.
- **A profile is shown to others only after you set it to Active.**
- **Photos** are served through links that expire after twelve hours.

Before launch, have `app/templates/privacy.html` and your handling of caste, religion, photos and income data reviewed against India's data protection law.

## Partners: the split, and profiles on top

A partner sells under their own brand at any price. Two things go to VOW:

1. **A share of every sale.** The partner records each payment a client makes (**Your sales**). VOW's share is `platform_share_pct` (40%) and the partner keeps the rest (60%). The split is fixed when the sale is recorded and shows as due until you mark it received under **Payments**.
2. **A price per VOW profile, on top.** Looking at the network is free. Opening a profile VOW onboarded (photos and full biodata) costs `unlock_price_inr` (₹50) from the partner's prepaid wallet, once per profile.

You set both numbers under **Prices and limits** in the dashboard, along with the two scroll limits. Changes apply to new sales and new opens; recorded sales keep the split they were recorded with. The environment variables (`PLATFORM_SHARE_PCT`, `PROFILE_UNLOCK_INR`, `FREE_SCROLL`, `SCROLL_PER_REFERRAL`) are only the starting values.

- A partner applies at `/partners`, gets a dashboard at once, and goes live when you approve them.
- **Their prices**: five plan types (per profile, monthly, 6 months, 12 months, per match).
- **Their clients** join through `/p/<slug>/start` or are added by the partner.
- **Wallet**: the partner pays you, you record it under **Partner wallets**, and their balance goes up. Set a credit limit there to let a trusted partner pay later. `PARTNER_CREDIT_LIMIT_INR` sets the limit new partners start with.
- **Intros**: a partner asks for one from an opened profile; you ask the member first. Contact details are never part of what a partner buys.
- Sites are `/p/<slug>` today. `<slug>.vowdating.ai` works once a wildcard DNS record points at the app and the wildcard domain is added in Railway.

## Engines

**Engines** in the dashboard shows both tables below, the last run of each scheduled engine, and a Run now button.

On a clock (India time, once a day):

| Engine | When | What it does |
| --- | --- | --- |
| Freshness sweep | 03:00 | Pauses profiles that have not opened their picks in 45 days and asks if they are still looking |
| Growth agent | 08:00 | Once a week: reads the funnel, every past experiment and the Growth notes, and proposes one new experiment |
| Daily picks | 09:00 | Five new profiles for every member, plus the WhatsApp link |
| Income pre-check | 10:00 | Claude summarises new income proofs for your review; never approves |
| Photo check | 10:30 | Claude flags photos that are not a clear photo of one adult |
| Partner wallet alerts | 11:00 | Warns partners who cannot afford two more profiles |
| Intro follow-up | 12:00 | Tells you when an introduction has waited more than two days |
| Nudges | 18:30 | At most every three days: add photos, preferences or income proof |

The moment something happens:

| When | The product does |
| --- | --- |
| Two people both say interested | Creates the introduction, messages both, alerts you |
| Someone says interested in a member | Moves them to the front of that member's next picks |
| A member replies on WhatsApp in plain words | "Pause", "still looking" or "we got engaged" updates the profile (`agents/replies.py`); anything else is sent to you; STOP ends all messages |
| Three WhatsApp messages in a row fail | Stops messaging the number, hides the profile from picks, and shows the member a box to fix it |
| A message arrives from a number, or one is delivered | Clears the failure count |
| A member goes quiet for two weeks | They drop down everyone's picks; at 45 days the freshness sweep pauses them |
| A friend joins through a member's link and adds a photo | Opens more of that member's scroll |
| A member answers the question of the day | Same answers lift a match and show on the card |
| A partner records a sale | VOW's share is fixed and shown as due |
| An experiment is closed as won or lost | The result is filed under Growth in Memory |

By hand: `python -m agents.recommender`, `python -m agents.growth`, `python -m agents.income_verifier`, `python -m agents.upkeep nudges|freshness|photos|wallets`, `python -m agents.matchmaker`, `python -m agents.outreach --segment no_proof`.

## Growth: the funnel, experiments and memory

- **Funnel** (`app/track.py`, **Growth** in the dashboard): a count per day of each step: opened the home page, started joining, finished the six questions, said what they want, added a photo, opened their picks, answered the question, said interested, mutual interest, hit the end of the free scroll, joined through a friend's link. No personal detail is stored.
- **Experiments**: log one, start it, and close it as won or lost with what happened. One runs at a time.
- **Growth agent** (`agents/growth.py`): reads the funnel, every experiment with its result, and the Growth notes, then proposes exactly one new experiment that does not repeat a lost one. It only proposes; you start it.
- **Memory** (`app/memory.py`, **Memory** in the dashboard): short notes filed by department (Growth, Operations, Trust and safety, Product, Money), each a rule, lesson, mistake or decision. Each agent is given its own department's notes before it acts.

### What makes the product grow by itself

- First picks appear the moment someone finishes the short flow.
- Today's question on the home page takes a visitor into joining with their answer saved.
- Circles drawn on the home map count the people inside and carry into joining.
- The scroll ends with the number of people still waiting and an invite; each friend who joins with a photo opens 20 more.
- Saying interested puts you at the top of the other person's next picks.
- Other people's photos stay blurred until you add your own.
- A shareable card with no name or photo (`/intro/<code>`).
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

Webhook for replies: `https://<your site>/webhooks/whatsapp/<interakt|aisensy|gupshup>?token=<WEBHOOK_TOKEN>`.

**Not yet checked against a real provider.** The three providers shape their webhook deliveries differently, and this code has only been run against a made-up Interakt-style delivery. The sender and text are found on a best-effort basis, and a delivery whose type contains "sent", "delivered", "read", "failed" or "event" is treated as a report, not a reply. Once your provider is connected, send yourself "pause" and "still looking", look at the two rows in the WhatsApp log, and confirm the number, text and status read correctly before relying on replies.

## Design

`app/static/css/vow.css`. The look comes from the owner's references: a sand background, white cards with large rounded corners, ink-black type and pill buttons, and two pops.

| | |
| --- | --- |
| Lime `#EBFF57` | `--primary`, the pop: the one thing to tap, the chosen answer, highlights |
| Mint `#9EF8E8` | `--accent`, the second pop |
| Sand `#F0EFE9` | the page |
| Gray `#808080` | secondary detail (text uses a darker gray, `--muted`, so it stays readable) |
| Ink `#111111`, white | type, buttons, cards |

- **Type** is Satoshi (Indian Type Foundry), loaded from Fontshare with the link in `templates/_fonts.html`. Its licence is the foundry's own, not an open one, so the files are not copied into this repository; system fonts stand in until it arrives.
- **Partner sites** swap `--primary` and `--accent` for the partner's two colours. Text on them uses `--on-primary` / `--on-accent`, worked out in `app/tenancy.py`.
- **Sections** are either open on the sand or a rounded slab: `band paper` (white), `band navy` (ink), `band primary` (the pop colour).
- **Artwork**: the two hero pictures and the share preview are made from VOW's own illustrations in the same four colours (`static/img`). The wordmark is drawn from plain shapes in `templates/_logo.html`.
- **Member screens**: profile cards with an inset photo and a large label, the question of the day as coloured tiles, and a both-said-yes screen (`templates/match.html`).

## Deploying

Railway builds the `Dockerfile` on every push to `main`. The service needs `DATABASE_URL`, `SECRET_KEY`, `SETUP_TOKEN` and a volume for `UPLOAD_DIR` (photos and documents). New columns and tables are added automatically at start-up (`app/db.py`); nothing is ever dropped. See `.env.example` for every variable.

## Demo data

`SEED_DEMO=1` adds made-up pins the first time the app starts, each labelled as demo. Remove them with the button on the dashboard overview, then unset the variable.
