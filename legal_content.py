"""Legal / policy page content for ClassCheck.

One place for the policy text so the version, date and wording stay
consistent everywhere (footer pages, registration consent, exports).
The text describes what the code actually does. When a data practice
changes, update the text here, bump POLICY_VERSION, and update the date.

Operator details are read from the environment so Omar can fill them in
without a code change:
    LEGAL_OPERATOR_NAME   e.g. "Omar Mouaddeb"
    LEGAL_CONTACT_EMAIL   e.g. "privacy@example.com"
    LEGAL_OPERATOR_ADDRESS (optional)
Until they are set, the pages show a clearly marked placeholder.
"""

import os

POLICY_VERSION = "1.0"
POLICY_UPDATED = "17 December 2026"


def operator_name():
    return os.environ.get("LEGAL_OPERATOR_NAME", "").strip() or "[OPERATOR NAME — TO BE FILLED IN]"


def contact_email():
    return os.environ.get("LEGAL_CONTACT_EMAIL", "").strip() or "[CONTACT EMAIL — TO BE FILLED IN]"


def operator_address():
    return os.environ.get("LEGAL_OPERATOR_ADDRESS", "").strip()


def _operator_line():
    line = f"ClassCheck is operated by {operator_name()}."
    address = operator_address()
    if address:
        line += f" Address: {address}."
    line += f" Contact for privacy, legal, copyright and security questions: {contact_email()}."
    return line


TEMPLATE_NOTE = (
    "This page is a plain-language template prepared for ClassCheck. "
    "It is not legal advice and should be reviewed by a qualified lawyer "
    "before any commercial launch."
)

LANGUAGE_NOTE = (
    "This policy is currently published in English. The interface is "
    "available in English, French and Arabic; a translated policy will "
    "follow. If you need this text explained in French or Arabic, "
    "contact us and we will help."
)


def privacy_sections():
    return [
        ("Who we are", [_operator_line(), LANGUAGE_NOTE]),
        ("What ClassCheck does", [
            "ClassCheck helps a teacher review student work. The teacher "
            "enters student names, assignments and submitted work (typed, "
            "pasted, or photographed and read with OCR). ClassCheck scores "
            "the work with AI-text detectors and shows the teacher a "
            "report. A score is an estimate, not proof of anything. "
            "ClassCheck never decides about a student by itself.",
        ]),
        ("Data we collect, and why", [
            "Teacher account: name and email address, to create and secure "
            "the account. Passwords are handled by Supabase Auth and are "
            "never stored by ClassCheck in plain text.",
            "Classroom data the teacher enters: classroom names, student "
            "names, assignments, submitted student work, detector scores "
            "and reports — only so the teacher can use the service.",
            "Detector settings: if a teacher configures a custom detector "
            "API, its URL and encrypted API key are stored so ClassCheck "
            "can call it. Submitted text is sent to that teacher-chosen "
            "endpoint when the teacher runs a check with it.",
            "Appearance and language preferences, stored in cookies (see "
            "the Cookie Policy).",
            "Technical logs kept by our hosting provider (for example IP "
            "address and request time) for security and debugging.",
            "We do not collect data we do not need. We do not sell data, "
            "we do not run advertising or analytics trackers, and we do "
            "not train AI models on submitted student work.",
        ]),
        ("Student and children's data", [
            "Students do not have ClassCheck accounts and we do not market "
            "to children. Student names and work are entered by the "
            "teacher. By registering, the teacher confirms they have the "
            "authority of their school (and, where required, of parents "
            "or guardians) to enter that data. Teachers should enter the "
            "minimum needed — for example a first name or class code "
            "instead of a full identity where that is enough.",
        ]),
        ("Where data lives and who processes it", [
            "Account authentication: Supabase (Supabase Auth).",
            "Application database: PostgreSQL hosted with the deployment "
            "(see the sub-processor list in THIRD_PARTY_NOTICES in the "
            "project repository).",
            "Hosting: the cloud host the operator deploys to (the "
            "production deployment described in the project docs uses "
            "Microsoft Azure).",
            "Fonts: Google Fonts. Loading a page requests font files "
            "from Google, which sees the visitor's IP address.",
            "AI models: the built-in GPT-2 and DistilBERT detectors run "
            "on our own server; student text is not sent to OpenAI or "
            "Hugging Face for scoring. Model files are downloaded from "
            "Hugging Face when the server starts.",
            "Custom detectors: only endpoints the teacher configures.",
        ]),
        ("How long we keep data", [
            "Account and classroom data: until the teacher deletes the "
            "classroom, student, assignment or account, or asks us to.",
            "Frozen report share links: expire after 30 days.",
            "Session cookie: up to 12 hours. Preference cookies: up to "
            "one year. See the Cookie Policy.",
            "Backups, if the hosting provider keeps them, are overwritten "
            "on the provider's normal cycle after deletion.",
        ]),
        ("Your rights", [
            "You can access and export your data from your account "
            "(Profile → Export my data), correct it in the app, and "
            "delete your account and its classrooms, students and "
            "submissions from Profile → Delete account. Deletion is "
            "permanent.",
            f"For any other request — access, correction, deletion, or a "
            f"question about a student's data — contact {contact_email()}. "
            "We aim to answer within 30 days.",
        ]),
        ("Security", [
            "Passwords are managed by Supabase Auth. Traffic is served "
            "over HTTPS in production, session cookies are HttpOnly and "
            "time-limited, forms are CSRF-protected, and each teacher can "
            "only access their own classrooms. No system is perfectly "
            "secure; if we learn of a breach affecting your data, we "
            "will notify affected teachers by email without undue delay "
            "and explain what happened and what we are doing.",
            "Found a security problem? Please report it responsibly to "
            f"{contact_email()} (see /.well-known/security.txt).",
        ]),
        ("Changes", [
            "If we change this policy, we will update the version and "
            "date at the top of this page and, for important changes, "
            "notify teachers in the app or by email before the change "
            "takes effect.",
        ]),
        ("Template note", [TEMPLATE_NOTE]),
    ]


def terms_sections():
    return [
        ("The service", [
            _operator_line(),
            "ClassCheck is a tool that helps teachers review student work. "
            "Its AI-text scores are estimates with known false positives, "
            "especially on short text and on writing by non-native "
            "English speakers. A score is not proof of cheating or "
            "plagiarism, and ClassCheck must not be used as the sole "
            "basis for grading, discipline or any decision about a "
            "student. The teacher always decides.",
            LANGUAGE_NOTE,
        ]),
        ("Accounts", [
            "Accounts are for teachers and other authorised education "
            "staff. You must be at least 18 years old (or the age of "
            "majority where you live) to register. One account per "
            "person; keep your password secret and tell us if you think "
            "someone else is using your account.",
            "By registering you accept these Terms and the Privacy "
            "Policy, and you confirm you have your school's authority "
            "(and, where required, parent/guardian consent) to enter "
            "student names and work.",
        ]),
        ("Acceptable use", [
            "Only upload work you have the right to process. Do not use "
            "ClassCheck to harass, shame or publicly accuse a student. "
            "Do not try to break security, access another teacher's "
            "data, scrape the service, or overload it. Do not use the "
            "service for anything unlawful.",
        ]),
        ("Your content", [
            "Teachers and students keep their rights in submitted work. "
            "You give ClassCheck only the permission needed to store, "
            "score and display it back to you (and to anyone you share "
            "a report link with — links expire after 30 days, so share "
            "carefully).",
        ]),
        ("Price and refunds", [
            "ClassCheck is currently provided free of charge. There are "
            "no fees, subscriptions or hidden charges, so there is "
            "nothing to refund. If paid plans are ever introduced, "
            "prices and refund terms will be published here before "
            "anyone is charged.",
        ]),
        ("Availability and liability", [
            "The service is provided \"as is\", without guarantees of "
            "accuracy or availability. It may change or stop; keep your "
            "own copies of important records (Profile → Export my data). "
            "To the extent the law allows, the operator is not liable "
            "for decisions a teacher makes using a score, or for loss "
            "of data. Nothing in these Terms limits liability that "
            "cannot be limited by law.",
        ]),
        ("Ending your account", [
            "You can delete your account at any time from your profile; "
            "your classrooms, students and submissions are deleted with "
            "it. We may suspend or close accounts that break these "
            "Terms, with notice where practical.",
        ]),
        ("Copyright complaints", [
            f"If you believe content in ClassCheck infringes your "
            f"copyright, contact {contact_email()} with details and we "
            "will review and remove infringing material where "
            "appropriate.",
        ]),
        ("Governing law and disputes", [
            "These Terms are governed by the law of Tunisia. Please "
            f"contact {contact_email()} first so we can try to resolve "
            "any dispute informally.",
        ]),
        ("Changes", [
            "We may update these Terms; the version and date at the top "
            "will change, and important changes will be announced in "
            "the app or by email.",
        ]),
        ("Template note", [TEMPLATE_NOTE]),
    ]


def cookie_sections():
    return [
        ("The short version", [
            "ClassCheck uses only cookies it needs to work and to "
            "remember your choices. There are no advertising, analytics "
            "or tracking cookies, and we do not sell data. Because "
            "there are no non-essential cookies, there is nothing to "
            "consent to — the banner simply informs you, and dismissing "
            "it is remembered.",
            LANGUAGE_NOTE,
        ]),
        ("Cookies we set", [
            "session — keeps you signed in. HttpOnly, expires within "
            "12 hours. Essential.",
            "lang — remembers your language (English/French/Arabic). "
            "Up to one year. Preference.",
            "classcheck_palette and classcheck_font — remember your "
            "appearance choices. Up to one year. Preference.",
            "classcheck_cookie_notice — remembers that you dismissed "
            "the cookie notice. Up to one year. Preference.",
        ]),
        ("Third-party requests", [
            "Pages load fonts from Google Fonts, so Google receives "
            "your IP address and browser details when a page loads. "
            "Google Fonts does not set cookies through ClassCheck. "
            "Supabase is contacted by our server for authentication, "
            "not by tracking code in your browser.",
        ]),
        ("Controlling cookies", [
            "You can delete or block cookies in your browser settings. "
            "Blocking the session cookie will prevent sign-in; blocking "
            "preference cookies only means your language and appearance "
            "choices are forgotten. We respect Do Not Track by not "
            "tracking you in the first place.",
        ]),
        ("Contact", [_operator_line(), TEMPLATE_NOTE]),
    ]


def accessibility_sections():
    return [
        ("Our commitment", [
            "ClassCheck should be usable by every teacher, including "
            "with a keyboard, a screen reader, or low vision. The "
            "interface works in English, French and Arabic (including "
            "right-to-left layout).",
            LANGUAGE_NOTE,
        ]),
        ("What we do", [
            "Visible keyboard focus outlines and a skip-to-content "
            "link. Form fields have labels. Decorative artwork is "
            "hidden from screen readers; meaningful images have text "
            "alternatives. Colour is never the only way a score band "
            "is shown — bands also carry text labels. Text colours are "
            "checked against WCAG AA contrast ratios.",
        ]),
        ("Known limits", [
            "Some report charts are visual; the same numbers are also "
            "shown as text in the report. Handwriting OCR results may "
            "need correction. If something is not accessible to you, "
            "that is a bug we want to fix.",
        ]),
        ("Feedback", [
            f"Tell us about any accessibility problem at "
            f"{contact_email()} and we will do our best to fix it "
            "promptly.",
        ]),
        ("Template note", [TEMPLATE_NOTE]),
    ]


PAGES = {
    "privacy": ("Privacy Policy", privacy_sections),
    "terms": ("Terms of Service", terms_sections),
    "cookies": ("Cookie Policy", cookie_sections),
    "accessibility": ("Accessibility Statement", accessibility_sections),
}
