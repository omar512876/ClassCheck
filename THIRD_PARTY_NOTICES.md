# Third-party notices & sub-processors

ClassCheck (see `LICENSE` — PolyForm Noncommercial License 1.0.0 with a name
and logo clause) uses the third-party components and services below. Keep
this file current whenever a dependency, font, model or service is added or
removed.

## Services that process data (sub-processors)

| Service | Purpose | Data involved |
|---|---|---|
| Supabase (Auth) | Teacher sign-up, login, password reset, account deletion | Teacher name, email, hashed password, consent metadata |
| PostgreSQL hosting (with the deployment) | Application database | Classrooms, student names, assignments, submissions, scores, reports |
| Microsoft Azure (production hosting per project docs) | Runs the app, HTTPS, logs | All app traffic, technical logs |
| Google Fonts | Web fonts (Familjen Grotesk, Kalam, Patrick Hand) | Visitor IP address / browser details on page load; no cookies set via ClassCheck |
| Hugging Face | Model file download at server start | No student data; server requests model files |
| Teacher-configured detector APIs (optional) | Extra AI-text detector chosen by the teacher | Submitted text sent to that endpoint when the teacher runs it |

No advertising, analytics or tracking SDKs are used. Data is not sold.

## Open-source components

| Component | Licence | Notes |
|---|---|---|
| Flask, Flask-WTF, Werkzeug, Jinja2 | BSD-3-Clause | Web framework, CSRF protection, templates |
| PyTorch (`torch`) | BSD-style (PyTorch licence) | Runs the detector models |
| Hugging Face `transformers`, `huggingface-hub` | Apache-2.0 | Model loading |
| GPT-2 model (`gpt2`) | MIT (OpenAI) | Perplexity detector, runs on our server |
| `rasbt/ai-text-detector-distilbert` model | Check model card on Hugging Face before commercial use | DistilBERT classifier detector |
| psycopg2-binary | LGPL-3.0 with exceptions | PostgreSQL driver |
| Pillow | HPND (Pillow licence) | Image handling for photographed work |
| pytesseract + Tesseract OCR | Apache-2.0 | OCR of photographed work |
| cryptography | Apache-2.0 / BSD | Encryption of custom-detector API keys |
| python-dotenv | BSD-3-Clause | Environment configuration |
| gunicorn | MIT | Production server |
| three.js (`static/vendor/three.min.js`) | MIT | Interactive 3D classroom view; licence text alongside the file |
| Familjen Grotesk, Kalam, Patrick Hand fonts | SIL Open Font License 1.1 (via Google Fonts) | Interface typography |
| Logo / mascot artwork (`static/img/`) | Project artwork — not licensed for reuse (see `LICENSE`, "Name and Logo") | Do not reuse the ClassCheck name or logo without permission |

Licence texts are available from each project's repository / package
metadata. This list is a good-faith inventory, not legal advice;
verify model licences in particular before any commercial launch.
