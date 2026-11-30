"""The pinned ERAIL export, filtered to the backbone window"""

import pandas

from modules.config import RAW

ERAIL_CSV = RAW / "erail" / "erail_2026-07-13.csv"
MIN_DATE = "2016-01-01"   # first occurrence date in scope


def read_erail_window() -> pandas.DataFrame:
    """Export rows with occurrence date >= MIN_DATE; strings stripped, dates ISO"""
    frame = pandas.read_csv(ERAIL_CSV, dtype=str, keep_default_na=False).apply(lambda column: column.str.strip())

    frame = frame[frame["Date of occurrence"] != ""]  # legacy rows without an occurrence date
    dates = pandas.to_datetime(frame["Date of occurrence"], format="%d/%m/%Y")
    frame = frame.assign(**{"Date of occurrence": dates.dt.strftime("%Y-%m-%d")})
    return frame[dates >= MIN_DATE]
