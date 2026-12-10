# Missed-call WhatsApp AI booking assistant

An AI receptionist for small clinics. When a patient's call goes unanswered, they get a link to WhatsApp, and an AI agent answers questions, triages urgency, checks the clinic's Google Calendar and books the appointment. Built for a demo dental clinic ("Bayfront Dental") on a **$0/month** stack.

## Demo

| WhatsApp chat | Booking in Google Calendar |
|---|---|
| ![chat](docs/screenshots/1-whatsapp-chat.png) | ![calendar](docs/screenshots/2-google-calendar.png) |

Owner alert by email:

![gmail](docs/screenshots/3-gmail-alert.png)

## How it works

```
Patient calls the clinic, nobody answers
  └─ Missed-call SMS with a wa.me link (MacroDroid on the clinic's Android phone)
Patient taps the link and sends "Hi, I just called"
  └─ Meta WhatsApp Cloud API webhook
       └─ n8n (self-hosted, Docker + Caddy HTTPS, Oracle Cloud free tier)
            ├─ AI agent (Gemini) with chat memory per phone number
            ├─ Tool: get_booked_times  → Google Calendar
            ├─ Tool: book_appointment  → Google Calendar
            ├─ Tool: escalate          → Gmail alert to the clinic owner
            └─ Reply back on WhatsApp
Daily 10:00: reminder workflow sends tomorrow's patients a WhatsApp template
```

## What the agent does
- Answers first, then asks one question at a time (no interrogation, no "Hi there").
- Routes the patient: cleaning, pain, cosmetic, or a question.
- Urgency triage: facial swelling gets the earliest slot plus an owner alert; danger signs (trouble breathing, fever, heavy bleeding) go straight to emergency advice.
- Only offers slots that are really free in the calendar, never invents times, and confirms only after the booking succeeds.
- Knows business hours ("We're closed on Saturdays, Friday or Monday?").
- Replies in the patient's language, is honest if asked whether it is a bot, and honours "stop".

## Repo
| Path | What |
|---|---|
| `system_prompt.md` | The agent's prompt, with `{{fields}}` filled per client at runtime |
| `n8n/build.py` | Generates the n8n workflows for any client from one JSON config |
| `n8n/client.free.example.json` | Example config for the free stack |
| `n8n/client.example.json` | Example config for the paid stack (Claude + Twilio missed-call) |
| `n8n/SETUP-FREE.md` | Step-by-step setup on the free stack |
| `n8n/SETUP.md` | Server and paid-stack setup |
| `n8n/REMINDER.md` | Appointment reminder add-on |
| `n8n/site/privacy.html` | Privacy policy template (Meta requires one) |

## Build a bot for a new clinic
```bash
cp n8n/client.free.example.json n8n/clients/my-clinic.json   # fill in name, hours, services, ids
python3 n8n/build.py n8n/clients/my-clinic.json system_prompt.md n8n/out-free
```
Import the generated JSON into n8n, attach credentials (WhatsApp token, Gemini key, Google Calendar, Gmail) and publish. `n8n/clients/` and `n8n/out*/` are git-ignored because they hold secrets.

## Stack
| Area | Technology |
|---|---|
| Automation engine | n8n (self-hosted), n8n AI Agent node, Code nodes (JavaScript) |
| Messaging | Meta WhatsApp Cloud API (Graph API v21), webhooks, message templates |
| AI | Google Gemini (free tier), per-phone chat memory, tool calling |
| Calendar and email | Google Calendar API, Gmail API (OAuth2) |
| Hosting | Oracle Cloud Always Free VM (Ubuntu 24.04), Docker Compose, Caddy (automatic HTTPS), sslip.io |
| Code | Python (workflow generator `build.py`), JSON configs, prompt engineering (`system_prompt.md`) |
| Missed call | MacroDroid (Android) SMS with a wa.me link |
| Security | Meta System User token, secrets kept out of git, privacy policy page |

## Built with Claude Code
I built this project together with [Claude Code](https://claude.com/claude-code), Anthropic's AI coding agent. It helped me design the flow, write the Python workflow generator and the agent prompt, set up the Oracle server with Docker and Caddy, connect Meta and Google, and debug the live bot from its execution logs. I made the product decisions, tested every flow on my phone and kept my keys and passwords in my own hands.

## Limits
- The missed-call SMS needs an Android phone at the clinic (iPhones can't auto-text). Landlines need call forwarding to a voice number (paid).
- The demo uses Meta's test number, so the profile name and photo can't be changed.
- Gemini free tier is for demos; use a paid key for real patient data.
