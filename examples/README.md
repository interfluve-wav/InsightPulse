# Example Data

This directory contains lightweight example lead CSVs for testing InsightPulse offline.

---

## Kaggle Lead Scoring Sample

**File:** `kaggle_leads_sample.csv` — 20 rows

Source: [sinhasangram/Lead-Scoring](https://raw.githubusercontent.com/sinhasangram/Lead-Scoring/master/Leads.csv) (9,240 leads, 38.5% baseline conversion)

**Columns:** Prospect ID, Lead Number, Lead Origin, Lead Source, Do Not Email, Do Not Call, **Converted**, TotalVisits, Total Time Spent on Website, Page Views Per Visit, Last Activity, Country, Specialization, How did you hear about X Education, What is your current occupation, What matters most to you in choosing a course, Search, Magazine, Newspaper Article, X Education Forums, Newspaper, Digital Advertisement, Through Recommendations, Receive More Updates About Our Courses, Tags, **Lead Quality**, Update me on Supply Chain Content, Get updates on DM Content, Lead Profile, City, Asymmetrique Activity Index, Asymmetrique Profile Index, Asymmetrique Activity Score, Asymmetrique Profile Score, I agree to pay the amount through cheque, A free copy of Mastering The Interview, Last Notable Activity

**Test command:**
```bash
PYTHONPATH=. python3 insightpulse/run.py --score-leads examples/kaggle_leads_sample.csv
```

**Expected output:** ~13 converted / 7 unconverted, enterprise tier leads scoring 50+

---

## Yhat Demo Lead Scoring Sample

The yhat dataset is 26 MB (100k rows) — too large to store here.

**To generate your own 20-row sample:**
```bash
# Download the full dataset (one-time)
curl -L -o /tmp/leads_and_customers.csv \
  "https://raw.githubusercontent.com/yhat/demo-lead-scoring/master/data/leads-and-customers.csv"

# Extract 20 diverse rows using pandas
python3 - <<'EOF'
import pandas as pd
df = pd.read_csv("/tmp/leads_and_customers.csv", low_memory=False)
converted = df[df["converted"]==1]
unconverted = df[df["converted"]==0]
# High ICP: attended webinar + paid leads + mid-large company
high = converted[(converted["attended_webinar"]==1) & (converted["acquisition_channel"]=="Paid Leads")].head(5)
# Mid ICP: registered for webinar + organic
mid = converted[converted["registered_for_webinar"]==1].head(5)
# SMB unconverted
smb = unconverted[unconverted["company_size"].isin(["1-10","11-50"])].head(10)
pd.concat([high, mid, smb]).to_csv("examples/yhat_leads_sample.csv", index=False)
print(f"Saved {len(high)+len(mid)+len(smb)} rows")
EOF
```

**Yhat dataset columns:** name, mail, company_size, acquisition_channel, industry, visited_pricing, completed_form, registered_for_webinar, attended_webinar, **converted**

**Expected output:** enterprise tier at 60+ ICP score (webinar + paid channel + 251+ employees)

---

## Adding Your Own Dataset

InsightPulse auto-detects the format from column names:

| Dataset | Key ICP Signals | Enterprise Threshold |
|---|---|---|
| `kaggle` (Lead Scoring) | Working Professional, Lead Quality, Lead Add Form, Reference/Welingak, SMS/Phone | ≥50 |
| `yhat` (demo-lead-scoring) | attended_webinar, registered_for_webinar, paid_leads, 251+ employees | ≥60 |

Drop any CSV with these columns into `--score-leads` and the scorer adapts automatically.
