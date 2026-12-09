# VOW (vowdating.ai)

Matchmaking for people who are ready to marry. One small Python app, a scheduler, and a folder of agents.

| Part | Where | What it does |
| --- | --- | --- |
| Public site | `app/routes/public.py` | Landing page with today's question, the map and its region circles, intro requests, partner sign-up, a page per city |
| Joining | `app/routes/onboard.py`, `app/onboarding.py` | One question at a time: six essentials, top three preferences or one wish, map regions, four photos, then every biodata field as a skippable tap |
| Member pages | `app/routes/member.py`, `own.py` (`/me/<token>`) | Today (five picks, question of the day), Scroll, Map, You (allowance, plans, invite, details, services, leaving) |
| Wedding services | `app/vas.py`, `app/routes/services.py` | Six services as tiles: tap to ask, a price back, pay, booked |
| Getting in | `app/routes/auth.py`, `app/services/google.py` | Private links for members, passwords for the team and partners, Google for both once connected |
| Your dashboard | `/admin` | Daily summary, profiles, plan requests, income checks, intros, reports, matches, growth, engines, memory, service enquiries, partners, payments, wallets, prices and limits, WhatsApp log |
| Partner dashboard | `/partner` | Brand, prices, clients, biodata upload, the network, introductions, plan requests, selling kit, wallet, sales |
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

## Where the data lives

Everything is in one Postgres database on Railway: profiles, picks, who said interested in whom, introductions, plan requests, payments, wallets, service requests, reports, WhatsApp logs, engine runs and AI calls. Photos, income proofs and biodata files are on the Railway volume (`UPLOAD_DIR`). New columns and tables are added at start-up (`app/db.py`); nothing is ever dropped.

## First login on the live site

1. In Railway, open the `vowdating` project, then the `web` service, then **Variables**, and copy `SETUP_TOKEN`.
2. Open `https://<your site>/setup`, paste it, and choose your email and password. The page works once.
3. From then on, log in at `/login`. Then, in this order: **VOW's plans** (prices), **Prices and limits** (your UPI ID), and remove the demo data on the overview.

## Getting in

| Who | How | If they are locked out |
| --- | --- | --- |
| A member | No password. Their private link `/me/<token>` is the login, and the phone remembers it for 14 days. | `/signin` sends the link to their WhatsApp number again. Until a provider is connected, the request shows on your overview with a button that opens WhatsApp for you to send it. The page answers the same whether or not the number has a profile. |
| The team and partners | Email and password at `/login` (eight wrong tries from one connection and it waits ten minutes). | You make a partner a one-day password link from **Partners**. You reset your own at `/forgot` with `SETUP_TOKEN`. |
| Anyone, with Google | **Continue with Google** on `/signin`, `/login` and the first joining screen. | |

Google sign-in is off until `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set. In Google Cloud, create an OAuth client of type "Web application" and add `<PUBLIC_URL>/auth/google/callback` as its redirect address. Google only opens an account whose owner connected it while signed in (**You** for a member, **Your login** in a dashboard), or who joined through Google. An email typed into a profile or a partner application never opens anything: anyone can type anyone's address.

Every page carries safe headers. A private page is never cached and never sends its address to another site.

## How someone joins

1. `/start` asks six things, one per screen: I am a, looking for, name, WhatsApp number (with consent), date of birth, city. The profile is saved at that point, so a drop-off is still a lead.
2. **What matters most**: up to three criteria from `app/prefs.py`, each set on its own screen, and/or one wish in their own words.
3. **Where they should live**: up to three circles on the map, each with its own radius. Skippable.
4. **Photos**: up to four, at least `MIN_PHOTO_PX` (1000) on the shorter side. Re-saved, which removes location data.
5. **Map**: yes or no to an anonymous pin. Then they land on their page with their first picks.
6. Everything else in the biodata is offered afterwards as one-tap questions, each with Skip, plus income proof.

Answers are tapped, slid or stepped, not picked from dropdowns (`templates/_fields.html`, `static/js/controls.js`): chips for short lists, a two-thumb slider for age and height ranges, a slider in feet and inches for height, steppers for counts, three boxes for a date, and city boxes that suggest any of 3,600 Indian towns.

## What a member gets

- **Today**: five picks at 09:00 (`agents/recommender.py`), each with a line on why, and the question of the day (`app/daily.py`).
- **Scroll**: everyone else who fits, best first, five at a time.
- **Map**: the same people as pins. Tap one to open that profile; redraw the circles in place.
- **One allowance** (`app/membership.py`): picks, scroll and map all count towards `free_scroll` (20) profiles. At five a day the picks stop after four days. Then the page shows two doors:
  - **A plan.** They pick one on their page and see the seller's UPI ID, a pay button and a code to scan. The seller (you, or their partner) taps **Mark paid** under Plan requests: the sale is recorded with its split and the plan starts. No payment gateway is involved.
  - **A friend.** Each friend who joins through their link **and adds a photo** opens `scroll_per_referral` (20) more, the same minute.
- **What is new** is said once at the top of whichever page they open first: a friend's join, a plan starting, a service price arriving.
- **You**: their allowance, plan, invite link with each friend's status, every detail they gave with a Change link, wedding services, Connect Google, and Take a break or leave.
- **Report**: a link under every profile. The two are never shown to each other again, and the report waits for you under **Reports**.
- **Leaving**: pausing keeps everything. Asking to be deleted hides the profile at once; you erase it for good from their profile page by typing their code (`app/services/erase.py`).

### How picks, the scroll and the map are ranked

- Only people of the right gender both ways, inside the member's map regions, reachable on WhatsApp, not shown before, and not reported by or reporting them
- +30 for each of their criteria a profile meets, -30 for each it misses
- their wish in their own words: rated 0 to 10 by Claude when a key is set, otherwise matched on words
- general fit: age gap, city or willingness to move, diet, habits, timeline, language
- +40 for anyone who already said interested in them, so one yes turns into a two-sided match
- same answers to the question of the day; seen in the last three days (up) or quiet for two weeks (down)
- small boosts for photos and a verified income

When both say interested, the member sees a both-said-yes screen, an intro appears in your dashboard as approved, and both get a WhatsApp message. That screen also offers kundli matching and a match enquiry for that person.

## Wedding services

Match enquiry, kundli matching, pandit booking, musical pheras, live singers and sufi night (`choices.SERVICES`, `app/vas.py`). Each is a tile that opens its own page with two or three tappable questions. A member has nothing to type and picks who it is about from the people they said yes to, without names.

    asked  ->  you send a price (Service enquiries)  ->  they pay your UPI ID  ->  you mark it paid: booked  ->  done

Marking it paid records the payment as VOW's own sale. A listing under **Wedding services** with a price gives its tile a "From ₹" line.

## Who sees what

- **Strangers**: a pin with gender, age, field of work and city area, moved and rounded to about 1 km.
- **Members you were shown to, and partners who opened your profile**: photos and biodata details. Never the name, number, birth time or documents. Phone numbers, emails, links and handles typed into free text are hidden.
- **A profile is shown to others only after you set it to Active.**
- **Photos** are served through links that expire after twelve hours.

Before launch, have `app/templates/privacy.html` and your handling of caste, religion, photos and income data reviewed against India's data protection law.

## Partners

A partner sells under their own brand at any price. Money moves four ways; **How the money works** in their dashboard shows each with today's numbers.

1. **Their own client pays them.** They record the sale, or mark the client's plan request paid. VOW's share is `platform_share_pct` (40%); they keep the rest. It shows as due until you mark it received under **Payments**.
2. **They open a profile from the network.** `unlock_price_inr` (₹50) from their prepaid wallet, once per profile. The network is everyone active who is not their own client.
3. **Another broker opens their client.** `network_owner_share_pct` (50%) of that price goes into their wallet. Only brokers see the "Broker profile" label; members never know.
4. **Their client matches another broker's client.** The seller records the sale as shared, with the other client's code. `broker_split_pct` (50%) of the seller's share goes to the other broker through VOW: the seller pays you both parts, and marking the sale received credits the other broker's wallet.

An introduction to another broker's client goes to that broker, who asks their client and answers.

Bringing clients in:

- **Upload biodatas** (`agents/biodata.py`): up to `biodata_per_day` (20) files a day. A typed PDF or Word file is read by rules; a scan or an odd layout by Claude when a key is set. A file with a name, gender, date of birth and city becomes a profile in your review queue; anything else asks the partner for what is missing, beside the file.
- **Their link** `/p/<slug>`, or the long form in the dashboard.

Selling (**Sell your plans**): their link, a code to scan as a picture or a printable counter card, four messages ready to send on WhatsApp, and their price list with what they keep on each plan.

You set every number under **Prices and limits**. Recorded sales keep the split they were recorded with.

## Daily summary, and Google Sheets

**Daily summary** shows one India day: who joined and how, which pairs both said yes (by code), what the matchmaker suggested, money recorded, and what is waiting for you now.

The same page gives four formulas to paste into a Google Sheet, one per tab:

    =IMPORTDATA("https://<your site>/feeds/<key>/daily.csv")       one row a day, 90 days
    =IMPORTDATA("https://<your site>/feeds/<key>/profiles.csv")    one row per profile
    =IMPORTDATA("https://<your site>/feeds/<key>/matches.csv")     one row per pair who both said yes
    =IMPORTDATA("https://<your site>/feeds/<key>/payments.csv")    one row per payment

Google refreshes them about hourly. The key is made by the app and kept in the database; **Make a new key** cuts off every old address. Feeds carry profile codes, never names or numbers.

Every morning at 08:30 the **Daily summary** engine writes yesterday in one line: kept on the Engines page, printed to the server log starting `VOW-DAILY`, and sent to `OPS_WHATSAPP` once sending is on.

## Engines

**Engines** in the dashboard shows the tables below, the last run of each, a Run now button, what the AI used, and any page that failed.

On a clock (India time, once a day):

| Engine | When | What it does |
| --- | --- | --- |
| Freshness sweep | 03:00 | Pauses profiles that have not opened their picks in 45 days and asks if they are still looking |
| Growth agent | 08:00 | Once a week: reads the funnel, every past experiment and the Growth notes, and proposes one new experiment |
| Daily summary | 08:30 | Yesterday in one line |
| Daily picks | 09:00 | Five new profiles for every member within their allowance, plus the WhatsApp link |
| Income pre-check | 10:00 | Claude summarises new income proofs for your review; never approves |
| Photo check | 10:30 | Claude flags photos that are not a clear photo of one adult |
| Partner wallet alerts | 11:00 | Warns partners who cannot afford two more profiles |
| Intro follow-up | 12:00 | Tells you when an introduction has waited more than two days |
| Nudges | 18:30 | At most every three days: add photos, preferences or income proof |

An engine that messages people does not start more than six hours late: after downtime it waits for tomorrow. The reactions that happen the moment something does are listed on the Engines page (`REACTIONS` in `app/routes/admin.py`).

By hand: `python -m agents.recommender`, `python -m agents.growth`, `python -m agents.income_verifier`, `python -m agents.upkeep nudges|freshness|photos|wallets`, `python -m agents.matchmaker`, `python -m agents.outreach --segment no_proof`.

## The AI, and what it can cost

Nothing needs the AI: without `ANTHROPIC_API_KEY` every agent uses plain rules or waits for a person. With it, seven agents call Claude through one meter (`agents/llm.py`):

| Agent | Model | Most calls a day |
| --- | --- | --- |
| Wish: rates candidates against a member's own words | small | 3,000 |
| Biodata: reads a scan or an odd layout | small | 600 |
| Reply: sorts a WhatsApp reply the rules missed | small | 400 |
| Photo check | small | 80 |
| Matchmaker's note (best 15 suggestions per run) | small | 60 |
| Income pre-check (first four pages) | small | 40 |
| Growth plan | large | 3 |

- **A hard daily limit.** `ai_daily_inr` (₹100 to start, under Prices and limits). When today's spend reaches it, every agent falls back to its rules until midnight. 0 switches the AI off. A month can never cost more than the limit times its days.
- **Small model by default.** `VOW_LLM_FAST_MODEL` (`claude-haiku-5-5`) for reading and sorting; `VOW_LLM_MODEL` (`claude-sonnet-5-5`) only for the weekly growth plan. Prices in `agents/llm.py` are Anthropic's list prices in December 2026; `USD_INR` converts them. A typical wish rating costs about three paise.
- **Nothing is paid for twice.** A proof or photo that cannot be read is marked for a person, not retried each morning. The morning run asks Claude only about members seen in the last seven days.
- **No page waits on it.** A call gives up after a few seconds and the rules take over.
- **What Claude says is bounded before it is used**: ratings are clamped, a reply can only pause or resume a profile, and a biodata read by Claude goes through the same cleaning as one read by rules. Text from members, partners' files and WhatsApp is data, never an instruction.

The daily picks and the matchmaker compare every member with every candidate in Python. That is fine for a few thousand active profiles; past that, filter in SQL first.

## Growth: the funnel, experiments and memory

- **Funnel** (`app/track.py`, **Growth**): a count per day of each step, from opening the home page to paying for a plan. No personal detail is stored.
- **Experiments**: log one, start it, and close it as won or lost with what happened. One runs at a time.
- **Growth agent** (`agents/growth.py`): proposes exactly one new experiment that does not repeat a lost one. It only proposes; you start it.
- **Memory** (`app/memory.py`, **Memory**): short notes filed by department. Each agent is given its own department's notes before it acts.

## WhatsApp

Set these in Railway:

| Provider | Variables | What goes in `WA_TEMPLATE_*` |
| --- | --- | --- |
| Interakt | `WHATSAPP_PROVIDER=interakt`, `INTERAKT_API_KEY` | The template's code name |
| AiSensy | `WHATSAPP_PROVIDER=aisensy`, `AISENSY_API_KEY` | The name of a live API campaign |
| Gupshup | `WHATSAPP_PROVIDER=gupshup`, `GUPSHUP_API_KEY`, `GUPSHUP_SOURCE_NUMBER`, `GUPSHUP_APP_NAME` | The template id |

Create one approved template per event and set `WA_TEMPLATE_<EVENT>`. The **WhatsApp** page in the dashboard lists every event (`EVENTS` in `app/services/whatsapp.py`), its placeholders and whether it is mapped. Until a provider and a template are set, messages are logged as "skipped" and nothing is sent. A member who replies STOP is never messaged again.

Webhook for replies: `https://<your site>/webhooks/whatsapp/<interakt|aisensy|gupshup>?token=<WEBHOOK_TOKEN>`.

**Not yet checked against a real provider.** The three providers shape their webhook deliveries differently, and this code has only been run against a made-up Interakt-style delivery. Once your provider is connected, send yourself "pause" and "still looking", look at the two rows in the WhatsApp log, and confirm the number, text and status read correctly before relying on replies.

## Design

`app/static/css/vow.css`. The page is the off-white VOW has always had, with white cards and large rounded corners. On top of it are the colours of the owner's "Beach Bliss" card: deep-sea type and pill buttons, and three colours with one job each.

| | |
| --- | --- |
| Deep sea `#142F34` | `--ink`: type, pill buttons, the tab bar, the dashboard menu. The only colour that takes white text |
| Coral `#E8997B` | `--signal`: only what you tap, what you chose and what is new. Wash `--signal-soft` for a card that needs you |
| Turquoise `#70A1A6` | `--primary`: solid on small shapes (icon discs); as a wash, `--primary-soft`, on the main card and the first tile |
| Sea green `#9BBBA7` | `--accent`: says yes (verified, saved, open); as a wash, `--accent-soft`, on calm cards and the second tile |
| Sand beige `#F1E3C3` | `--beige`: a quiet fourth fill (the third empty photo slot). Never the page |
| Off-white `#F0EFE9`, white | `--sand` is the page and `--sand-deep` `#E3E1D8` its tracks and dividers, both unchanged from the earlier look at the owner's request; `--paper` is cards and anything you type into |

Three rules keep it readable. **Type is always deep sea:** none of the three colours can carry white text (white on coral is 2.3 to 1), so text on a solid colour uses its `--on-*` partner and text on a wash is `--ink`. **Two strengths:** solid for anything the size of a button or smaller, the wash for anything bigger. **Coral is rationed:** one coral thing on a screen asks for a tap; beyond that it marks only "new" and "yours".

- **Type** is Satoshi (Indian Type Foundry), loaded from Fontshare. Its licence is not an open one, so the files are not copied into this repository.
- **The wordmark** (`templates/_logo.html`) is drawn from plain shapes. The O is a ring seen from the side, with a coral stone set on top; the same mark is the favicon and the home-screen icon.
- **Pictures are drawn in code** (`scripts/art/`): the beach picture on the home page, the app icons and the picture a shared link shows. `python scripts/art/make.py` redraws them in the stylesheet's colours; it needs Playwright, so it is a desk job, not part of running the site.
- **Partner sites** carry the partner's two colours (`tenancy.look`). Their main colour becomes `--primary` and also `--signal`, so it is what people tap and, as a wash, what sits behind the big cards; their second colour becomes `--accent`. A partner who keeps VOW's pair keeps VOW's coral. The washes are mixed on the server (`tenancy.tint`), and text on a solid colour is white or deep sea, whichever reads (`tenancy.readable_on`).

## Deploying

Railway builds the `Dockerfile` on every push to `main`. The service needs `DATABASE_URL`, `SECRET_KEY`, `SETUP_TOKEN` and a volume for `UPLOAD_DIR`. Set `PUBLIC_URL` when the domain changes: it is used in every link the app sends and in the Google redirect address. See `.env.example` for every variable.

## Credits

Maps are by OpenStreetMap contributors. Town and city locations (`app/data/india_cities.json`, rebuilt with `scripts/build_cities.py`) come from GeoNames under CC BY 4.0. Leaflet and Leaflet.markercluster are vendored under `app/static/vendor`.

## Demo data

`SEED_DEMO=1` adds made-up pins the first time the app starts, each labelled as demo. Remove them with the button on the dashboard overview, then unset the variable.
