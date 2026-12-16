# Putting the SAG Mill Control Sandbox online

About 20 minutes, free. You need a GitHub account.

## 1. Test it on your laptop (optional, recommended)
```bash
cd sag-sim
python -m venv .venv
# Windows: .venv\Scripts\activate      Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```
Your browser opens at http://localhost:8501.

## 2. Put the code on GitHub
**Option A: command line**
```bash
cd sag-sim
git init
git add .
git commit -m "SAG mill control sandbox: SABC simulator + Streamlit app"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/sag-mill-sandbox.git
git push -u origin main
```
(First create an empty **public** repository called `sag-mill-sandbox` on github.com.)

**Option B: no command line.** Create the repository on github.com, click **Add file → Upload files**,
and drag in everything from the `sag-sim` folder except `output/`.

`.gitignore` keeps the large generated datasets (`output/`) out of the repo. The app generates data on demand.

## 3. Deploy on Streamlit Community Cloud
1. Go to **share.streamlit.io** and sign in with GitHub.
2. Click **Create app → Deploy a public app from GitHub**.
3. Repository: `YOUR-USERNAME/sag-mill-sandbox`; Branch: `main`; Main file path: `app.py`.
4. App URL: choose something memorable, e.g. `mineralops-sag-sandbox`.
5. Click **Deploy**. The first build takes a few minutes.

Every later `git push` redeploys automatically. Free apps go to sleep after a period without visitors;
the first visitor then clicks a "wake up" button and waits a few seconds.

## 4. Finish the repo
- Paste the live URL into the top of `README.md` (replace `YOUR-APP-NAME`).
- In the GitHub repo settings, add a short description and the website link, and topics such as
  `mineral-processing`, `process-control`, `sag-mill`, `streamlit`, `simulation`.
- Pin the repository on your GitHub profile.

## 5. Record a 60–90 s demo for LinkedIn
Windows: **Win + G** (Xbox Game Bar) or **Win + Shift + S → Record**. Mac: **Cmd + Shift + 5**.
1. Open the app on the default scenario (fixed 190 t vs operator) and pause on the red KPI deltas.
2. Scroll the load trend: point out the cycling on hard ore.
3. Open the **Weight–power envelope** tab and hover past the peak.
4. Switch the controller to **Operator + PID** and then to **Rule-based**, and show the KPIs change.
5. End on **Data & downloads**: "download the dataset and try your own controller."

Upload the video natively to LinkedIn (it gets more reach than a YouTube link) and put the app link in the post or the first comment.
