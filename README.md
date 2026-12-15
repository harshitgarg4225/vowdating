# VOW (vowdating.co)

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
| Anyone, with Google | **Continue with Google** on `/signin` (where the header's **Sign in** leads), `/login`, the first joining screen and the matchmaker's application. One button opens whatever that Google account is connected to: a dashboard login first, otherwise a profile. | A matchmaker who applied through Google has no password; they can choose one under **Your login**, and cannot disconnect Google until they have. |

Google sign-in is off until `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set. In Google Cloud, create an OAuth client of type "Web application" and add `<PUBLIC_URL>/auth/google/callback` as its redirect address. Google only opens an account whose owner connected it while signed in (**Today** or **You** for a member, **Your login** in a dashboard), or who joined (a member) or applied (a matchmaker) through Google. A Google account nobody has connected opens nothing; if that visitor then creates a profile in the same sitting, the profile is connected to it. An email typed into a profile or a partner application never opens anything: anyone can type anyone's address. While the site is moving to its own domain, register both redirect addresses with Google (the Railway one and the domain's): only the one that matches `PUBLIC_URL` is used.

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

- **Today**: five picks (`agents/recommender.py`), each with a line on why, and the question of the day (`app/daily.py`). Picks are made the moment the member opens the page; the 09:00 engine only tells people who have picks waiting.
- **Browse**: everyone else who fits, best first, five at a time.
- **Map**: the same people as dots. Tap one to open that profile; redraw the circles in place.
- **You both said yes**: a list on Today of everyone they matched with, so a match can be found again after the first screen.
- **One allowance** (`app/membership.py`): picks, scroll and map all count towards `free_scroll` (5) profiles. **A free profile shows details only**: its photos stay shut, and no photo of it is sent to the page. Then the page shows up to three doors, and all three come with photos:
  - **The next five.** `pack_size` (5) profiles at the seller's "Per profile" price each. VOW starts at ₹100, so the next 5 cost ₹500; change it under Plans.
  - **A plan**, 6 months or 12 months: everyone who fits, with photos, until it ends.
  - **A friend.** Each friend who joins through their link **and adds a photo** opens `scroll_per_referral` (5) more, the same minute.

  For a pack or a plan they see the seller's UPI ID, a pay button and a code to scan. The seller (you, or their partner) taps **Mark paid** under Plan requests: the sale is recorded with its split and it starts. No payment gateway is involved.
- **A matchmaker's client** also sees, under "Chosen for you by your matchmaker", every person the matchmaker chose to show them, with photos. These do not use up their own count.
- **What is new** is said once at the top of whichever page they open first: a friend's join, a plan starting, a service price arriving.
- **You**: their allowance, plan, invite link with each friend's status, every detail they gave with a Change link, wedding services, Connect Google, and Take a break or leave.
- **Report**: a link under every profile. The two are never shown to each other again, and the report waits for you under **Reports**.
- **Leaving**: pausing keeps everything. Asking to be deleted hides the profile at once; you erase it for good from their profile page by typing their code (`app/services/erase.py`).

### How picks, the scroll and the map are ranked

- Only people of the right gender both ways, inside the member's map regions, reachable on WhatsApp, not shown before, and not reported by or reporting them
- +30 for each of their criteria a profile meets, -30 for each it misses
- their wish in their own words: turned into rules once (`agents/wish.py`, a word list first; Claude only for a wish the list cannot read, once per wish) and then checked against each candidate in Python: +12 a rule met, -6 a rule missed
- general fit: age gap, city or willingness to move, diet, habits, timeline, language
- +40 for anyone who already said interested in them, so one yes turns into a two-sided match
- same answers to the question of the day; seen in the last three days (up) or quiet for two weeks (down)
- small boosts for photos and a verified income

The reasons are stored as codes, not sentences (`app/why.py`), so the same pick reads in the member's language and differently for a matchmaker looking at a client.

When both say interested, the member sees a both-said-yes screen, an intro appears in your dashboard as approved, and both get a WhatsApp message. That screen also offers kundli matching and a match enquiry for that person.

## Wedding services

Match enquiry, kundli matching, pandit booking, musical pheras, live singers and sufi night (`choices.SERVICES`, `app/vas.py`). Each is a tile that opens its own page with two or three tappable questions. A member has nothing to type and picks who it is about from the people they said yes to, without names.

    asked  ->  you send a price (Service enquiries)  ->  they pay your UPI ID  ->  you mark it paid: booked  ->  done

Marking it paid records the payment as VOW's own sale. A listing under **Wedding services** with a price gives its tile a "From ₹" line.

## Who sees what

- **Strangers**: a pin with gender, age, field of work and city area, moved and rounded to about 1 km.
- **Members you were shown to, and partners who opened your profile**: photos and biodata details. Never the name, number, birth time or documents. Phone numbers, emails, links and handles typed into free text are hidden.
- **A partner looking through the network** sees every detail a card holds for free, with no photo. Opening the profile adds the photos.
- **A partner's client** is shown as far as the partner chooses (`app/visible.py`, on the client's page under **Who sees them**): with photos, without photos, or not on the app. Without photos, no photo of that person is sent to any page but their own, their partner's and yours. Not on the app, no member comes across them (picks, Browse, the map, city pages, the public card); other partners still see the details and reach the partner. Whatever is chosen, a person the client says yes to sees the client's details, so that person can answer.
- **A profile is shown to others only after you set it to Active.**
- **Photos** are served through links that expire after twelve hours.

Before launch, have `app/templates/privacy.html` and your handling of caste, religion, photos and income data reviewed against India's data protection law.

## Partners

A partner adds money to their wallet from **Wallet**: they pay VOW's UPI ID, enter the amount and reference, and it is added when you confirm it under **Partner wallets** (confirming twice adds it once).

A partner sells under their own brand at any price: per profile, a 6-month plan or a 12-month plan. Money moves three ways; **How the money works** in their dashboard shows each with today's numbers.

1. **Their own client pays them.** They record the sale, or mark the client's plan request paid. VOW's share is `platform_share_pct` (40%); they keep the rest. It shows as due until you mark it received under **Payments**.
2. **They open a profile from the network.** `unlock_price_inr` (₹50) from their prepaid wallet, once per profile. Nothing is charged when they open it for a client who is on their 6-month or 12-month plan: VOW has its share of that plan already. The network is everyone active who is not their own client. Looking is free and shows every detail; opening adds the photos, says which broker looks after the person and gives that broker's WhatsApp with a button, and lets them put the profile on a client's page.
3. **Another broker opens their client.** `network_owner_share_pct` (50%) of that price goes into their wallet. Only brokers see the "Broker profile" label; members never know.

When their client and another broker's client like each other, the match shows under **Introductions** for both brokers, each with the other's WhatsApp, and they **settle the commission between themselves**. It does not pass through VOW. (Sales shared through VOW before December 2026 keep their records.) When the other person joined VOW directly, the broker sees VOW there instead.

An introduction to another broker's client goes to that broker, who asks their client and answers. The broker who is asked sees the asking broker's WhatsApp from the start.

**Reaching you.** Give a WhatsApp number under **Prices and limits** (or `CONTACT_WHATSAPP` in Railway, as a starting value). Partners get **Message VOW on WhatsApp** in their menu and on a profile that joined VOW directly; a member who joined directly gets it on their own page (a partner's client is given their partner's number). Until a number is set, no page shows one.

**Their prices.** **Your prices** has one card for each thing a client can buy, with VOW's own price beside the box to price from and, under it, what that price leaves with them, worked out as they type.

**What a client of theirs sees.** Without a plan: `free_scroll` (5) profiles from the network with details only, and every person the partner chooses to show them (**Show this profile to a client** on an opened profile, or on another client of theirs), with photos unless that person's own partner holds them back. The partner sees each answer on the client's page. On the partner's 6-month or 12-month plan the client sees everyone. Another partner's client who is kept off the app cannot be put on a client's page: that is for the two partners to talk about.

Bringing clients in:

- **Upload biodatas** (`agents/biodata.py`): up to `biodata_per_day` (20) files a day. A typed PDF or Word file is read by rules; a scan or an odd layout by Claude when a key is set. A file with a name, gender, date of birth and city becomes a profile in your review queue; anything else asks the partner for what is missing, beside the file.
- **Their link** `/p/<slug>`, or the long form in the dashboard.

**Your clients** opens with these three ways. Where a client is added by the partner (the form, an upload) the partner chooses there how far the profile goes.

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
| Growth engine | 08:00 | Once a week: finds the weakest step of the funnel and proposes one experiment for it from a written playbook (`agents/growth.py`). No AI; **Ask Claude for a second idea** on the Growth page is the only AI path |
| Daily summary | 08:30 | Yesterday in one line |
| Daily picks | 09:00 | Tells members who have picks waiting, less often the longer they stay away (after 3 days quiet: every 3rd day; after 14: weekly). The picks themselves are made when the member opens the page |
| Income pre-check | 10:00 | Reads typed PDFs with a script (figures, employer, dates) for your review; Claude only for a scan, and only with a key. Never approves |
| Photo check | 10:30 | Optional, needs a key: Claude flags photos that are not a clear photo of one adult. Blur, darkness, screenshots and odd shapes are caught by a script at upload |
| Partner wallet alerts | 11:00 | Warns partners who cannot afford two more profiles |
| Intro follow-up | 12:00 | Tells you when an introduction has waited more than two days |
| Nudges | 18:30 | At most every three days: add photos, preferences or income proof |

An engine that messages people does not start more than six hours late: after downtime it waits for tomorrow. The reactions that happen the moment something does are listed on the Engines page (`REACTIONS` in `app/routes/admin.py`).

By hand: `python -m agents.recommender`, `python -m agents.growth`, `python -m agents.income_verifier`, `python -m agents.upkeep nudges|freshness|photos|wallets`, `python -m agents.matchmaker`, `python -m agents.outreach --segment no_proof`.

## The AI, and what it can cost

Nothing needs the AI: without `ANTHROPIC_API_KEY` every engine uses plain rules or waits for a person. A script does the job wherever a script can; Claude is kept for what only reading can do. With a key, six jobs call Claude through one meter (`agents/llm.py`):

| Agent | Model | Most calls a day |
| --- | --- | --- |
| Wish: reads a wish the word list could not, once per wish | small | 200 |
| Biodata: reads a scan or an odd layout | small | 600 |
| Reply: sorts a WhatsApp reply the rules missed | small | 400 |
| Photo check | small | 80 |
| Income pre-check, scans only (first four pages) | small | 40 |
| Growth plan | large | 3 |

- **A hard daily limit.** `ai_daily_inr` (₹100 to start, under Prices and limits). When today's spend reaches it, every agent falls back to its rules until midnight. 0 switches the AI off. A month can never cost more than the limit times its days.
- **Small model by default.** `VOW_LLM_FAST_MODEL` (`claude-haiku-5-5`) for reading and sorting; `VOW_LLM_MODEL` (`claude-sonnet-5-5`) only for the weekly growth plan. Prices in `agents/llm.py` are Anthropic's list prices in December 2026; `USD_INR` converts them. Reading one wish costs about three paise, once.
- **Nothing is paid for twice.** A proof or photo that cannot be read is marked for a person, not retried each morning. Suggested matches and their notes are written by a script (`agents/matchmaker.py`).
- **No page waits on it.** A call gives up after a few seconds and the rules take over.
- **What Claude says is bounded before it is used**: ratings are clamped, a reply can only pause or resume a profile, and a biodata read by Claude goes through the same cleaning as one read by rules. Text from members, partners' files and WhatsApp is data, never an instruction.

Picks filter in SQL first (gender, status, a box around the member's circles) and score at most 400 candidates in Python. Measured on this machine: the morning run for 10,000 members takes about a minute, and a member's first page of the day about a quarter of a second.

## Growth: the funnel, experiments and memory

- **Funnel** (`app/track.py`, **Growth**): a count per day of each step, from opening the home page to paying for a plan. No personal detail is stored.
- **Experiments**: log one, start it, and close it as won or lost with what happened. One runs at a time.
- **Growth engine** (`agents/growth.py`): proposes exactly one new experiment for the weakest step, never one that was already tried and lost. It only proposes; you start it.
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

## Languages

Twelve: English, Hindi, Punjabi, Bengali, Marathi, Telugu, Tamil, Gujarati, Urdu (right to left), Kannada, Odia, Malayalam (`app/i18n.py`).

- **How a visitor gets one.** The button with the globe in the header; the choice is remembered on that phone (`vow_lang` cookie) and on the member's profile (`Profile.lang`), so another phone opens in the same language. With no choice made, the browser's own language list decides, then English.
- **Where the words live.** The English sentence is the key. `app/locales/<code>.json` maps it to that language; a sentence that is missing shows in English, so a half-translated language still works. `app/locales/en.json` only rewords form labels and options for display ("Caste" reads "Community"); what is stored in the database never changes with the language.
- **Templates** use `{{ _("...") }}` for a plain sentence and `{% trans %}...{% endtrans %}` for one with values or tags in it. Text that comes from data (questions, options, criteria, service names) goes through the `t` filter where it is shown. **Python** uses `i18n._("... %(n)s ...", n=3)` and `i18n._n(one, many, n)`. **Scripts** ask with `T('...')`; the page hands them only the sentences that differ from English.
- **`python scripts/i18n.py sync`** rebuilds `app/locales/messages.json`, the list of every sentence and where it is used. **`check`** prints how much of each part (journey, member, partner, owner) each language has, and fails on a translation whose `%(values)s` or tags differ from its sentence; such a translation is also skipped when the app loads, so it can never break a page. **`todo hi member`** lists what a language still lacks.
- **How far each one goes.** Hindi and Punjabi: everything a member or visitor reads, wedding services, privacy and reporting included. The other nine: everything a member or visitor reads except the privacy page, which stays in English until a lawyer has settled its wording. The matchmaker's side is in all eleven: the pitch, applying, logging in, every screen of the dashboard, the statuses and column names, the notes the ledger and the biodata reader write, and the messages a matchmaker sends out. The owner's dashboard stays in English. The translations were written by Claude and want a read by a native speaker of each language before a campaign in it.
- **Testing in a language.** Tests do not see a page that is half in English or wider than the phone. `scripts/pagecheck.py` does, in a real browser against a local copy: `width` opens every page a visitor or member meets in all twelve languages, with the language menu open, at 320, 360 and 390 px and one pixel above every breakpoint in the stylesheet, and lists anything that reaches past the screen; `words --lang ta` lists every piece of text still in English; `heads` lists every heading in which a word is cut in two on a phone (a word longer than its line is broken rather than allowed to widen the page, so `width` does not see it). With `--partner <email>` (password in `PAGECHECK_PASSWORD`) all three do the same for what a matchmaker meets, signed in. Each leaves with an error when it finds something. Run them after adding a language, and after any change to a header, a button label or a breakpoint.
- **Letters and width.** Satoshi has Latin letters only, so other scripts use the phone's own fonts, with looser line height and no negative letter spacing. Translations run longer than English: a button's label may wrap onto two even lines, and no page may be wider than the screen in any language. A word too long for its line would be broken, so in the languages that build very long words (Tamil, Malayalam, Kannada, Telugu) headings shrink with the screen on small phones and no heading cuts a word. The wide header shows as many links as fit on one line and drops the rest, least important first, so a long language never breaks it.
- **Right to left.** Urdu sets `dir="rtl"` and the whole layout follows: the stylesheet places things by reading direction (`margin-inline-start`, `inset-inline-end`, `text-align:start`), arrows turn round, sliders fill from the right. Phone numbers and the pictures stay as they are. A test fails if a left or right margin, alignment or negative offset comes back.
- **WhatsApp** templates are approved per language at the provider; map each event to a template in the member's language there. Messages VOW writes itself use `i18n.speaking(member.lang)`.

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

Railway builds the `Dockerfile` on every push to `main`. The service needs `DATABASE_URL`, `SECRET_KEY`, `SETUP_TOKEN` and a volume for `UPLOAD_DIR`. Set `PUBLIC_URL` when the domain changes: it is used in every link the app sends and in the Google redirect address, and it is the site's one address: the same name with or without `www`, and the `*.up.railway.app` address, send their pages there (`one_address` in `app/main.py`; a matchmaker's own domain is left alone). `BASE_DOMAIN` (vowdating.co) is the name matchmakers' subdomains hang from. vowdating.co is registered at GoDaddy and its DNS is at Cloudflare, because Railway serves a root domain only through a DNS provider that can flatten a CNAME at the root, which GoDaddy's cannot. Each name attached in Railway (the root and `www`) has its own CNAME target and its own `_railway-verify` TXT record, listed under the service's Networking settings; a name without both answers "Not Found". At Cloudflare both CNAMEs are DNS only (grey cloud), and Railway issues and renews the certificates itself. Before turning Cloudflare's proxy on, check that the limiters still see each visitor's own address (`throttle.who`). To see what Cloudflare serves, ask one of its two nameservers by name (`dig @<nameserver> www.vowdating.co CNAME`): for an hour after a change, other resolvers still give the old answer, and Railway reports a name as verified from its TXT record alone. See `.env.example` for every variable.

## Credits

Maps are by OpenStreetMap contributors. Town and city locations (`app/data/india_cities.json`, rebuilt with `scripts/build_cities.py`) come from GeoNames under CC BY 4.0. Leaflet and Leaflet.markercluster are vendored under `app/static/vendor`.

## Demo data

`SEED_DEMO=1` adds made-up pins the first time the app starts, each labelled as demo. Remove them with the button on the dashboard overview, then unset the variable.
