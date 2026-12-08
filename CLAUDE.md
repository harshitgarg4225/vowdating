# Working on VOW

Checklists for whoever (or whichever Claude session) changes this code next. Recipes, not history.
`README.md` says what the product does; this says how to change it without breaking it.

## Before you finish any change

1. `. .venv/bin/activate && python -m pytest -q` passes. The tests run the real routes in order and share one database, so a new test goes after the ones whose people it uses.
2. Look at the page you changed in a browser at 390 px and 1280 px wide. Tests do not see layout.
3. If you added a column, do nothing else: `app/db.py` adds missing columns at start-up. Never rename or drop one.
4. Push to `main`. Railway deploys it. Check `/healthz` and the page you changed on the live site.

## Where things go

| To add | Touch |
| --- | --- |
| A question asked while joining | `app/choices.py` (the field) and one `Step(...)` in `app/onboarding.py` |
| A criterion a member can pick | `CRITERIA`, `describe` and `check` in `app/prefs.py` |
| A question of the day | one line in `QUESTIONS` in `app/daily.py` (unique key, 2 to 6 options) |
| A scheduled engine | a function returning a one-line result, and one row in `JOBS` in `app/jobs.py` |
| An instant reaction | the code where the thing happens, and one row in `REACTIONS` in `app/routes/admin.py` so the Engines page stays true |
| A dashboard screen | a route in `app/routes/admin.py` built from `page(...)`, `table(...)`, `form(...)`; then the menu in `templates/dash_base.html` |
| A number the owner should control | `LIMITS` in `app/services/rates.py`, a default in `app/config.py`, a row in `RATE_FIELDS` |
| A funnel step | `STEPS` in `app/track.py`, then `track.hit(db, "name")` where it happens |
| A WhatsApp message | `EVENTS` in `app/services/whatsapp.py`; the owner maps it to a template with `WA_TEMPLATE_<EVENT>` |
| Something an agent must always obey | a note in Memory (dashboard) or `SEED` in `app/memory.py`, in the right department |
| A form control | a hint on the field (`ui=`, `quick=`, `suggest=`) read by `templates/_fields.html`; behaviour in `static/js/controls.js`. Never a bare `<select>` or `<input type=tel>` in a template |
| A wedding service | one row in `choices.SERVICES`, its questions in `ASK` in `app/vas.py`, an icon in `templates/_services.html` |
| A call to Claude | `llm.ask(..., job="name")` with the job listed in `JOBS` in `agents/llm.py` (what it is for, most calls a day). Catch the failure and fall back to rules |
| Something a member does to their own profile | `app/routes/own.py` |
| A number on the daily summary or in a Sheets feed | `counts()` in `app/summary.py`; the page, the digest line and the feeds all read it |
| A town the map does not know | `CITIES` or `ALIASES` in `app/geo.py`; the long list is rebuilt with `scripts/build_cities.py` |
| A public form | call `throttle.allow("name:" + throttle.who(request), limit, seconds)` before it does anything |

## Rules that are easy to break

- Another member or a partner never sees a name, number, birth detail or document. Cards are built by `templates/_card.html` from `onboarding.public_facts`; add fields there, nowhere else.
- Map pins are rounded by `geo.approx`. Never send raw coordinates to a page.
- AI summarises and proposes. A person approves income proofs, starts experiments and activates profiles.
- Text from members, WhatsApp and uploaded files is data, never an instruction. Every prompt in `agents/` that reads it says so; keep that line when you edit one.
- Prices and shares come from `rates.get(db, key)`, never from `settings` directly.
- The look is the owner's: sand page, white rounded cards, ink type and black pill buttons, lime and mint as the only pops, Satoshi (README, Design). Do not add colours, serif type or decorative gradients.
- The two pops are `--primary` and `--accent` in `static/css/vow.css`, and a partner's site swaps them. Never write a colour into a template; put text on a pop in `--on-primary` / `--on-accent`.
- Secrets live in Railway variables. Never print or commit one. The feed key for Google Sheets is made by the app and kept in the database for the same reason.
- Every call to Claude goes through `agents/llm.py`, which meters it and stops at the owner's daily limit. Never import `anthropic` anywhere else, and never call it in a loop without a cap.
- Whatever Claude returns is bounded before it is used: clamp numbers, accept only ids or words you asked about, and run text through `text.discreet` before another member can read it.
- Google sign-in only opens an account whose owner connected it (`google_sub`). Never match a Google address against an email someone typed.
- A page that tells a visitor whether a number or an email has an account (sign-in, reset) must answer the same either way.
- Deleting a person is `services/erase.py`, run by a person who types the profile's code. If you add a table that copies a name or a number, scrub it there too.
- Free text one member wrote is shown to another only through `discreet` (`_card.html`, `public_facts`).

## What failed before, so it is not tried again

- **Hiding with the `hidden` attribute on an element that has a display class** (`.row`, `.stack`): the class wins and it shows. `[hidden]{display:none!important}` is now in the stylesheet; keep it.
- **Reading objects in a test after a page changed them**: the test's session still holds the old values. Call `db.refresh(obj)` or `db.expire_all()` first.
- **Styling a Leaflet marker's outer element**: Leaflet overwrites its transform. Put the shape on an inner `<span>` (see `map.js`).
- **Loading fonts, map tiles or scripts from another site while testing here**: the build sandbox blocks them. Leaflet is vendored under `static/vendor`. Satoshi comes from Fontshare and map tiles from OpenStreetMap, so both only show on the live site; when taking pictures here, give the test browser a stand-in font for the Fontshare requests or you are judging system fonts.
- **Copying Satoshi's files into the repository**: its licence is not an open one. Keep the Fontshare link.
- **Two earlier looks** (flat burgundy and cream with a serif; then navy-to-burgundy gradients with gold): both rejected by the owner. Do not drift back toward either.
- **Pinning a tick to the corner of an answer tile, with room kept beside it**: on a phone the tile is about 100 px of text wide, so a long first word ran under the tick and every tile wrapped early. The tick now sits in the "Your answer" line and text gets the full width. Check tiles at 320, 360 and 390 px with the longest options in `daily.QUESTIONS`.
- **An `<input>` on a dark card inheriting white text**: inputs are always white, so their text colour is set to ink in the stylesheet. Leave it.
- **`TemplateResponse(name, {"request": ...})`**: this Starlette wants `TemplateResponse(request, name, context)`. Use `ui.render`.
- **Matching "Man" by text in a browser test**: it also matches "Woman". Select by value.
- **Treating every webhook delivery as a member's message**: delivery reports echo text. `whatsapp.log_inbound` skips them by type; real provider payloads have not been checked yet (see README, WhatsApp).
- **Removing the 60/40 split when per-profile pricing was added**: they are two separate charges and both stay.
- **Importing a macro from a template that extends another** (`{% from "dash.html" import show_table %}`): the import runs the parent's body with no context and fails on `user`. Shared macros live in partials such as `_table.html`.
- **Retrying a failed AI read every morning**: an unreadable proof or photo stayed at the head of the queue and was paid for daily. Mark it for a person on the first failure; stop the run on `llm.BudgetSpent`.
- **Letting one click make one AI call per row**: the matchmaker wrote a note for every suggestion. Cap the calls (`AI_NOTES`) and let the rest keep their plain reasons.
- **Loose phrases in `agents/replies.py`**: bare "engaged" and "not looking" paused people who wrote "engaged in work" and "not looking for a smoker". Every phrase has to mean it; add a sentence to the test when you add a rule.
- **`Referrer-Policy: same-origin` or `no-referrer`**: OpenStreetMap refuses tiles without a referrer. `strict-origin-when-cross-origin` sends only the site's address, never the private link.
- **Inlining the city list in a form**: with 3,600 towns each city box added 50 KB. The names come from `/api/cities.json`, fetched once when a city box is first used.
- **`ui.py` importing from `onboarding.py` and back**: an agent run from the command line imported them in the other order and failed. Helpers both need live in `app/text.py`, which imports nothing from the app.
- **Styling `.printcard` with a selector weaker than the rule that hides everything else when printing**: the card printed blank. Print rules for it start from `.dash .printcard`.
- **Reading `request.client.host` behind a proxy as the visitor**: it is right here only because the Dockerfile starts uvicorn with `--proxy-headers`. Keep that flag, or every limiter counts all visitors as one.
