"""Runs the same calculation as the Colab script on the downloaded files."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kesco_summary as K

K.run(sys.argv[1], write_base=False, write_sheet=True)   # writes dashboard_data.csv and the pending_*.csv lists
