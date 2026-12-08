"""Runs the same calculation as the Colab script on the downloaded files."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kesco_summary as K

data_dir = (
    sys.argv[1]
    if len(sys.argv) > 1
    else os.environ.get("KESCO_DATA_DIR", "downloads")
)
os.makedirs(data_dir, exist_ok=True)

K.run(data_dir, write_base=False, write_sheet=True)   # writes dashboard_data.csv and the pending_*.csv lists
