import pandas as pd
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]

LOG_FILE = (
    PROJECT_DIR
    / "data"
    / "KNMI_data"
    / "download_log.csv"
)

df = pd.read_csv(LOG_FILE)

print("\nOverall results:")
print(df["status"].value_counts())

print("\nResults per year:")
print(
    df.pivot_table(
        index="year",
        columns="status",
        values="station",
        aggfunc="count",
        fill_value=0
    )
)