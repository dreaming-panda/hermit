# The reference: the file as a correct change leaves it (here: parse_date accepting ISO week dates). Write the whole
# file; it replaces the repository's own when the check is calibrated.
import datetime


def parse_date(text: str) -> datetime.date:
    if "-W" in text:
        year, week, day = text.replace("W", "").split("-")
        return datetime.date.fromisocalendar(int(year), int(week), int(day))
    return datetime.date.fromisoformat(text)
