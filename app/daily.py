"""One question a day. A single tap for the member; a reason to open the app every morning;
and one more signal for matching ("you both said ...")."""
from datetime import timedelta

from sqlalchemy import func

from .models import Answer
from .track import today

# key, question, options
QUESTIONS = [
    ("sunday", "A perfect Sunday is", ["Home, chai and nothing planned", "Out with friends", "A long drive", "Family lunch"]),
    ("money", "Money in a marriage should be", ["One shared pot", "Shared bills, separate savings", "Fully separate"]),
    ("parents", "After marriage, living with parents is", ["What I want", "Fine for some years", "Not for me"]),
    ("wedding", "The wedding itself should be", ["Big and loud", "Small and close", "Court marriage and a party"]),
    ("kids", "On children", ["Yes, soon", "Yes, in a few years", "Not sure yet", "No"]),
    ("career", "If our careers pull to different cities", ["I would move", "We take turns", "We find one city for both", "Long distance for a while"]),
    ("cook", "In the kitchen", ["I love cooking", "I can manage", "I order in"]),
    ("fight", "After a fight I", ["Talk it out at once", "Need an hour alone", "Sleep on it"]),
    ("holiday", "My kind of holiday", ["Mountains", "Beach", "A new city", "Home, with my phone off"]),
    ("faith", "Faith in daily life is", ["Central to me", "Part of festivals and family", "Not really my thing"]),
    ("morning", "I am a", ["5 am person", "9 am person", "Night owl"]),
    ("spend", "A sudden bonus goes to", ["Savings", "Travel", "Family", "Something I have wanted for years"]),
    ("friends", "My friends would call me", ["The planner", "The funny one", "The calm one", "The one who is always late"]),
    ("chores", "Housework should be", ["Split evenly", "Whoever has time", "Hired help does it"]),
    ("pets", "Pets at home", ["Yes, dogs", "Yes, cats", "Happy without", "Allergic, sadly"]),
    ("city", "Ten years from now I live in", ["My hometown", "A metro", "Abroad", "Wherever life goes"]),
    ("festival", "My favourite festival", ["Diwali", "Holi", "Lohri or Baisakhi", "Eid", "Christmas", "All of them, for the food"]),
    ("talk", "I would rather", ["Call", "Text", "Voice note", "Meet"]),
    ("risk", "Leaving a job to start something is", ["Brave", "Fine with a plan", "Too risky for me"]),
    ("food", "Dinner tonight", ["Ghar ka khana", "Street food", "Somewhere fancy", "Whatever you pick"]),
    ("inlaws", "With in-laws I hope for", ["A second family", "Warm but with space", "Festivals and phone calls"]),
    ("fitness", "Fitness for me is", ["A daily habit", "On and off", "Walking counts"]),
    ("surprise", "Surprises are", ["The best", "Fine if small", "Please warn me"]),
    ("decide", "Big decisions should be made", ["Together, always", "By whoever knows more", "With both families"]),
    ("screen", "A free evening goes to", ["A film", "A match", "A book", "Friends"]),
    ("gift", "The best gift is", ["Time together", "Something handmade", "Something I mentioned once", "A trip"]),
    ("name", "Changing a surname after marriage is", ["Tradition I like", "A personal choice", "Not for me"]),
    ("save", "I am", ["A saver", "A spender", "Somewhere in between"]),
    ("weekend", "Saturday night is for", ["Going out", "Friends at home", "Family", "An early night"]),
    ("distance", "Before the wedding, we should", ["Meet often", "Talk every day", "Take it slow", "Let the families lead"]),
    ("work", "After marriage, both of us working is", ["A must", "Up to each of us", "Not needed"]),
    ("temple", "A place of worship, I visit", ["Every week", "On festivals", "When life is hard", "Rarely"]),
    ("budget", "A wedding budget should be", ["Whatever it takes", "Planned to the rupee", "Small, and spend on the honeymoon"]),
    ("apology", "I say sorry", ["First, always", "When I am wrong", "With food, not words"]),
    ("phone", "Phones at the dinner table", ["Never", "Sometimes", "I am the problem"]),
    ("advice", "For big life advice I go to", ["My parents", "A sibling", "A friend", "Nobody, I think alone"]),
    ("clean", "My room is", ["Spotless", "Organised chaos", "Do not open that cupboard"]),
    ("travel", "A trip is best", ["Planned hour by hour", "A rough plan", "No plan at all"]),
    ("music", "On a long drive I play", ["Old Hindi songs", "Punjabi", "Whatever is new", "Podcasts"]),
    ("spicy", "My spice level", ["Mild, please", "Medium", "Bring it on"]),
]
BY_KEY = {q[0]: q for q in QUESTIONS}


def question(day=None):
    day = day or today()
    return QUESTIONS[day.toordinal() % len(QUESTIONS)]


def results(db, qkey: str) -> list:
    """[(option, percent, votes)] across everyone who answered."""
    counts = dict(db.query(Answer.choice, func.count(Answer.id)).filter(Answer.qkey == qkey).group_by(Answer.choice).all())
    total = sum(counts.values()) or 1
    return [(opt, round(100 * counts.get(opt, 0) / total), counts.get(opt, 0)) for opt in BY_KEY[qkey][2]]


def votes(db, qkey: str) -> int:
    return db.query(Answer).filter(Answer.qkey == qkey).count()


def mine(profile) -> str:
    """What this member answered to today's question, today; "" if they have not yet."""
    key = question()[0]
    return next((a.choice for a in profile.answers if a.qkey == key and a.day == today()), "")


def answer(db, profile, choice: str) -> bool:
    """One answer a day. When a question comes round again weeks later, the new answer replaces the old."""
    key, _, options = question()
    if choice not in options:
        return False
    old = next((a for a in profile.answers if a.qkey == key), None)
    if old and old.day == today():
        return False
    if old:
        old.choice, old.day = choice, today()
    else:
        profile.answers.append(Answer(qkey=key, choice=choice, day=today()))
    db.commit()
    return True


def streak(profile) -> int:
    """Days in a row, ending today or yesterday, on which they answered."""
    days = {a.day for a in profile.answers}
    d = today() if today() in days else today() - timedelta(days=1)
    n = 0
    while d in days:
        n, d = n + 1, d - timedelta(days=1)
    return n


def shared(a, b) -> list:
    """Questions two people answered the same way: [(question text, choice)]."""
    mine = {x.qkey: x.choice for x in a.answers}
    return [(BY_KEY[y.qkey][1], y.choice) for y in b.answers if y.qkey in BY_KEY and mine.get(y.qkey) == y.choice]
