"""Option lists and the profile form, in one place so the public form,
the partner form and the admin view all stay in step."""

GENDER = ["Woman", "Man"]
LOOKING_FOR = ["A man", "A woman"]
RELIGION = ["Hindu", "Sikh", "Muslim", "Christian", "Jain", "Buddhist", "Parsi", "Other", "Prefer not to say"]
TIME_TO_SETTLE = ["< 4 months", "4-8 months", "8-12 months", "1-2 years", "Not sure yet"]
DIET = ["Vegetarian", "Eggetarian", "Non-vegetarian", "Vegan", "Jain"]
HABIT = ["No", "Occasionally", "Yes"]
STAYING = ["With family", "Independently", "Open to either"]
RELOCATION = ["Open to relocate", "Not open to relocate", "Within India only", "Open to moving abroad"]
MARITAL = ["Never married", "Divorced", "Widowed", "Awaiting divorce"]
OPEN_TO_MEET = ["Immediately", "In 2-4 weeks", "After a few calls"]
WORK_FIELD = ["Tech", "Finance", "Healthcare", "Law", "Business owner", "Government", "Education",
              "Creative", "Engineering", "Sales and marketing", "Other"]
EDUCATION = ["Diploma", "Bachelors", "Masters", "Doctorate", "Professional (CA, CS, MBBS, LLB)", "Other"]
FAMILY_TYPE = ["Nuclear", "Joint"]
YESNO = ["Yes", "No"]
MANGLIK = ["No", "Yes", "Anshik", "Don't know"]
# offered as chips to tap before anyone has typed a letter
TOP_CITIES = ["Delhi", "Mumbai", "Bengaluru", "Hyderabad", "Pune", "Chandigarh", "Jaipur", "Kolkata"]
LANGUAGES = ["Hindi", "English", "Punjabi", "Marathi", "Gujarati", "Bengali", "Tamil", "Telugu", "Kannada", "Malayalam",
             "Urdu", "Odia", "Assamese", "Konkani", "Sindhi", "Haryanvi", "Rajasthani", "Bhojpuri", "Kashmiri", "Dogri"]

PLAN_KINDS = [("per_profile", "Per profile"), ("half_yearly", "6 months"), ("yearly", "12 months")]     # what is sold today
PLAN_KINDS_BEFORE = [("monthly", "Monthly"), ("per_match", "Per match")]     # sold until December 2026: an old sale still reads right
PLAN_LABEL = dict(PLAN_KINDS + PLAN_KINDS_BEFORE)
SALE_LABEL = dict(PLAN_LABEL, service="Wedding service")     # everything a payment can be for
PAY_METHODS = ["UPI", "Cash", "Bank transfer", "Card", "Other"]

DOC_KINDS = [("offer_letter", "Offer letter"), ("salary_slip", "Salary slip"), ("itr", "ITR")]
DOC_LABEL = dict(DOC_KINDS, other="Other proof")

VENDOR_CATEGORIES = [("pandit", "Pandit"), ("musical_pheras", "Musical pheras"), ("live_singer", "Live singer"),
                     ("sufi", "Sufi performers"), ("kundli", "Kundli matching")]
VENDOR_LABEL = dict(VENDOR_CATEGORIES)

# key, title, one line, longer line
SERVICES = [
    ("match_enquiry", "Match enquiry",
     "Check what a potential match has told you.",
     "Before families meet, we confirm work, education and family details, with the other person's consent."),
    ("kundli_matching", "Kundli matching",
     "Guna milan from birth date, time and place.",
     "A practising astrologer prepares the match report and walks both families through it."),
    ("pandit_booking", "Pandit booking",
     "A pandit for roka, sagai, wedding or griha pravesh.",
     "Tell us the ceremony, date and language; we suggest pandits near you."),
    ("musical_pheras", "Musical pheras",
     "Live vocals and instruments through the pheras.",
     "Each phera sung and explained, so guests follow the vows."),
    ("live_singers", "Live singers",
     "Singers for sangeet, cocktail and reception.",
     "Solo acts to full bands, by city and budget."),
    ("sufi", "Sufi night",
     "Qawwali and sufi sets for the big evening.",
     "Sufi groups for mehfil, sangeet or the after-party."),
]
SERVICE_LABEL = {k: t for k, t, _, _ in SERVICES}


def F(name, label, type="text", **kw):
    """One field. Besides the usual (required, min, max, options, help), a field may carry hints for how it is drawn:
    ui (cards, stepper, slider, amount, phone, city, tags), quick (values to tap), suggest, top, show_when, long.
    templates/_fields.html reads them."""
    return dict(name=name, label=label, type=type, **kw)


PROFILE_SECTIONS = [
    ("About you", [
        F("full_name", "Full name", required=True, maxlength=120),
        F("gender", "I am a", "select", options=GENDER, required=True),
        F("looking_for", "Looking for", "select", options=LOOKING_FOR, required=True),
        F("whatsapp", "WhatsApp number", "tel", required=True, ui="phone"),
        F("email", "Email", "email"),
        F("dob", "Date of birth", "date", required=True),
    ]),
    ("Primary details", [
        F("current_city", "Current city", required=True, placeholder="Type your city", ui="city", suggest="cities", top=TOP_CITIES),
        F("religion", "Religion", "select", options=RELIGION),
        F("caste", "Caste"),
        F("height_cm", "Height", "number", min=137, max=203, ui="slider", format="height", start=165,
          lo_label="4 ft 6 in", hi_label="6 ft 8 in"),
        F("time_to_settle", "Time to settle", "select", options=TIME_TO_SETTLE),
        F("diet", "Diet", "select", options=DIET),
        F("smoke", "Smoke", "select", options=HABIT),
        F("drink", "Drink", "select", options=HABIT),
        F("staying_after_marriage", "Staying after marriage?", "select", options=STAYING),
        F("relocation", "Relocation", "select", options=RELOCATION),
        F("marital_status", "Marital status", "select", options=MARITAL),
        F("annual_income_lpa", "Annual income (LPA)", "number", min=0, max=5000, step="0.1", ui="amount", unit="lakh a year",
          quick=[6, 10, 15, 20, 30, 50]),
        F("hometown", "Hometown", ui="city", suggest="cities"),
        F("birth_place", "Birth place", ui="city", suggest="cities"),
        F("birth_time", "Birth time", "time"),
        F("open_to_meet", "Open to meet", "select", options=OPEN_TO_MEET),
    ]),
    ("Professional details", [
        F("work_field", "Field of work", "select", options=WORK_FIELD,
          help="Shown on the map instead of your job title."),
        F("designation", "Designation"),
        F("company", "Company"),
        F("education_degree", "Education degree", "select", options=EDUCATION),
        F("college", "College name"),
        F("own_home", "Own home?", "select", options=YESNO),
        F("own_car", "Own car?", "select", options=YESNO),
    ]),
    ("Family details", [
        F("father_occupation", "Father's occupation"),
        F("mother_occupation", "Mother's occupation"),
        F("brothers", "Brothers", "number", min=0, max=15, ui="stepper"),
        F("sisters", "Sisters", "number", min=0, max=15, ui="stepper"),
        F("language", "Language", ui="tags", suggest=LANGUAGES, top=LANGUAGES[:6], placeholder="Type a language", maxlength=60),
        F("family_home_city", "Family home city", ui="city", suggest="cities"),
        F("living_with_parents", "Living with parents?", "select", options=YESNO),
        F("family_type", "Family type", "select", options=FAMILY_TYPE),
        F("kundli_matters", "Kundli matters?", "select", options=YESNO),
        F("manglik", "Manglik?", "select", options=MANGLIK),
    ]),
    ("More about me / my family", [
        F("about", "In your own words", "textarea", maxlength=1500,
          placeholder="What your days look like, what your family is like, what you want next."),
    ]),
]
PROFILE_FIELDS = [f for _, fields in PROFILE_SECTIONS for f in fields]
