"""Runs the same calculation as the Colab script. Stops with an error (so nothing is posted) when the input is incomplete."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kesco_summary as K

data = sys.argv[1]
out, extra = K.run(data, write_base=False, write_sheet=True, strict=True)   # writes dashboard_data.csv and pending_*.csv
if int(out.iloc[-1]['Total MI']) <= 0:
    sys.exit('The summary has no meters, so it was not published.')
print('Summary ready:', extra)
