<p align="center"><img src="static/img/logo.svg" width="320" alt="ClassCheck"></p>

# ClassCheck

A friendly web app that helps teachers spot AI-written student work — and talk about it fairly.

Create a class, add students and assignments, then type in or photograph each student's work. ClassCheck checks it and shows simple scores, so you can see a whole class at a glance and compare each student with their own earlier work.

**Live app:** <https://www.classcheck.me>

> Scores are estimates, not proof. Never decide about a student from a score alone.

## What you can do

- 📚 Create classrooms and add students
- 📝 Add assignments and scan student work (photo or typed text)
- 🔍 **Quick check** — paste any text for a fast check, nothing saved
- 📊 **Reports** — see each class at a glance, tap a student or assignment for details
- 🏫 **3D room** — walk around your class in 3D, tap a desk to see that student's work
- 🌍 English, French and Arabic
- 🔌 Add your own checker if you have one you trust

## Screenshots

- [Login](docs/images/login.png)
- [Quick check](docs/images/quick-check.png)

## Quick start

```bash
python -m venv .venv
pip install -r requirements.txt
cp .env.example .env   # fill in your keys — see docs/TECHNICAL.md
flask --app app run
```

First run downloads the two checker models (a few minutes, internet needed). After that it works from cache.

Deploying? See [DEPLOY.md](DEPLOY.md). Deep technical detail (detectors, auth, migrations, privacy of student data) lives in [docs/TECHNICAL.md](docs/TECHNICAL.md).

## Built with

Python · Flask · PyTorch · Hugging Face Transformers · Supabase · Azure

## Privacy, in short

Student names and confirmed work text are stored in your database. Photos are read and then discarded — never saved. Nothing is sent to outside checkers unless you choose one yourself. Full details: [docs/TECHNICAL.md](docs/TECHNICAL.md) and the in-app Privacy Policy.

## License

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for model and library licences.
